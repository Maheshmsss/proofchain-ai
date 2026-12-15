import os
import urllib.parse
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.dependencies import get_db
from backend.app.auth.security import clear_revoked_tokens
from backend.app.database.base import Base  # noqa: F401 - registers all ORM models
from backend.app.core import config
from backend.app.database.session import Base as ModelBase, get_engine
from backend.main import app


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ModelBase.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        with TestingSession() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    clear_revoked_tokens()
    try:
        with TestClient(app) as test_client:
            # Existing CRUD tests now exercise the same authenticated route
            # boundary as production. The synthetic tenant is isolated to this
            # in-memory database and is discarded at teardown.
            os.environ["PROOFCHAIN_JWT_SECRET"] = "test-secret-" + "x" * 32
            registration = test_client.post(
                "/auth/register",
                json={
                    "organization_name": "Synthetic Test Organization",
                    "email": "fixture-owner@example.invalid",
                    "full_name": "Fixture Owner",
                    "password": "strong-password-123",
                },
            )
            assert registration.status_code == 201
            test_client.headers.update(
                {"Authorization": f"Bearer {registration.json()['access_token']}"}
            )
            yield test_client
    finally:
        clear_revoked_tokens()
        app.dependency_overrides.clear()
        ModelBase.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def sqlserver_db():
    """Use a dedicated test DB or an explicitly opted-in rollback-only DB run.

    Each test runs inside an outer transaction. Route-level Session.commit()
    calls use savepoints, and the outer transaction is rolled back at teardown.
    The fixture never creates or drops tables.
    """
    database = os.getenv("PROOFCHAIN_TEST_DB_NAME", "").strip()
    use_application_db_rollback = (
        not database
        and os.getenv("PROOFCHAIN_RUN_SQLSERVER_ROLLBACK_TESTS", "").strip().lower()
        in {"1", "true", "yes"}
    )
    if not database and not use_application_db_rollback:
        pytest.skip(
            "Set PROOFCHAIN_TEST_DB_NAME, or explicitly set "
            "PROOFCHAIN_RUN_SQLSERVER_ROLLBACK_TESTS=yes for synthetic CRUD "
            "inside a rolled-back transaction on the configured DB."
        )
    if use_application_db_rollback:
        database = config.DATABASE_NAME
        engine = get_engine()
    else:
        if database.casefold() == config.DATABASE_NAME.casefold():
            pytest.fail("Dedicated SQL Server integration tests refuse the application database.")
        if "test" not in database.casefold() and "integration" not in database.casefold():
            pytest.fail("Test database name must contain 'test' or 'integration'.")

        server = os.getenv("PROOFCHAIN_TEST_DB_SERVER", "").strip()
        if not server:
            pytest.fail("Set PROOFCHAIN_TEST_DB_SERVER for SQL Server integration tests.")
        driver = os.getenv("PROOFCHAIN_TEST_DB_DRIVER", config.DATABASE_DRIVER).strip()
        trusted = os.getenv("PROOFCHAIN_TEST_DB_TRUSTED_CONNECTION", "yes").strip().lower() in {
            "1", "true", "yes"
        }
        username = os.getenv("PROOFCHAIN_TEST_DB_USERNAME")
        password = os.getenv("PROOFCHAIN_TEST_DB_PASSWORD")
        parts = [
            f"DRIVER={{{driver}}};", f"SERVER={server};", f"DATABASE={database};",
            "Encrypt=yes;", "TrustServerCertificate=yes;",
        ]
        if trusted:
            parts.append("Trusted_Connection=yes;")
        else:
            if not username or not password:
                pytest.fail("SQL authentication requires PROOFCHAIN_TEST_DB_USERNAME and PROOFCHAIN_TEST_DB_PASSWORD.")
            parts.extend([f"UID={username};", f"PWD={password};"])

        url = "mssql+pyodbc:///?odbc_connect=" + urllib.parse.quote_plus("".join(parts))
        engine = create_engine(url, pool_pre_ping=True)
    connection = engine.connect()
    try:
        actual_database = connection.execute(text("SELECT DB_NAME()")).scalar_one()
        if str(actual_database).casefold() != database.casefold():
            pytest.fail("Connected database name does not match the explicitly selected SQL Server database.")
        expected_tables = {
            "audit_logs", "customers", "deliveries", "evidence",
            "evidence_relationships", "invoices", "organization_memberships",
            "organizations", "payments", "purchase_orders", "users",
        }
        missing_tables = expected_tables - set(inspect(connection).get_table_names())
        if missing_tables:
            pytest.fail(
                "Dedicated SQL Server test database is missing required tables: "
                + ", ".join(sorted(missing_tables))
                + ". Apply the reviewed test schema before running integration tests; tests do not create/drop tables."
            )

        # SELECT/metadata inspection may trigger SQLAlchemy autobegin. End that
        # read-only transaction before establishing the rollback boundary.
        connection.rollback()
        outer_transaction = connection.begin()
        test_session = Session(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        try:
            yield test_session
        finally:
            test_session.close()
            if outer_transaction.is_active:
                outer_transaction.rollback()
    finally:
        connection.close()
        if not use_application_db_rollback:
            engine.dispose()


@pytest.fixture
def sqlserver_client(sqlserver_db, monkeypatch):
    """Provide an authenticated TestClient backed by the rollback-safe SQL Server session."""
    if len(os.getenv("PROOFCHAIN_JWT_SECRET", "").strip()) < 32:
        monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", "test-secret-" + "x" * 32)
    clear_revoked_tokens()

    def override_get_db():
        yield sqlserver_db

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            suffix = uuid4().hex[:12]
            registration = test_client.post(
                "/auth/register",
                json={
                    "organization_name": f"SQL Server Integration Org {suffix}",
                    "email": f"sqlserver-owner-{suffix}@example.invalid",
                    "full_name": "SQL Server Integration Owner",
                    "password": "strong-password-123",
                },
            )
            assert registration.status_code == 201, registration.text
            body = registration.json()
            test_client.headers.update(
                {"Authorization": f"Bearer {body['access_token']}"}
            )
            test_client.auth_user = body["user"]  # type: ignore[attr-defined]
            yield test_client
    finally:
        clear_revoked_tokens()
        app.dependency_overrides.clear()
