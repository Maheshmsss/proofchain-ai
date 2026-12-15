
import urllib.parse
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from backend.app.core.config import (
    DATABASE_DRIVER,
    DATABASE_MAX_OVERFLOW,
    DATABASE_NAME,
    DATABASE_PASSWORD,
    DATABASE_POOL_RECYCLE,
    DATABASE_POOL_SIZE,
    DATABASE_POOL_TIMEOUT,
    DATABASE_SERVER,
    DATABASE_TRUSTED_CONNECTION,
    DATABASE_USERNAME,
    get_db_encrypt,
    get_db_host_name_in_cert,
    get_db_trust_server_certificate,
    is_production,
)

# Do not create the pyodbc engine at import time. This keeps the API's OpenAPI,
# health, and documentation routes importable when the optional SQL Server
# driver is not installed, while still failing clearly when a DB-backed route
# is actually used.
engine = None
SessionLocal = None

# Base class for database models
Base = declarative_base()


def build_sqlserver_connection_string() -> str:
    """Build and validate the SQL Server ODBC connection string."""
    encrypt = get_db_encrypt()
    trust_cert = get_db_trust_server_certificate()
    if is_production():
        if not encrypt:
            raise RuntimeError("PROOFCHAIN_DB_ENCRYPT=false is not permitted in production.")
        if trust_cert:
            raise RuntimeError(
                "PROOFCHAIN_DB_TRUST_SERVER_CERTIFICATE=true is not permitted in production."
            )

    connection_parts = [
        f"DRIVER={{{DATABASE_DRIVER}}};",
        f"SERVER={DATABASE_SERVER};",
        f"DATABASE={DATABASE_NAME};",
        f"Encrypt={'yes' if encrypt else 'no'};",
        f"TrustServerCertificate={'yes' if trust_cert else 'no'};",
    ]
    host_in_cert = get_db_host_name_in_cert()
    if host_in_cert:
        connection_parts.append(f"HostNameInCertificate={host_in_cert};")

    if DATABASE_TRUSTED_CONNECTION:
        connection_parts.append("Trusted_Connection=yes;")
    else:
        if not DATABASE_USERNAME or not DATABASE_PASSWORD:
            raise RuntimeError(
                "SQL Server credentials are not configured. Set "
                "PROOFCHAIN_DB_USERNAME and PROOFCHAIN_DB_PASSWORD."
            )
        connection_parts.extend(
            [f"UID={DATABASE_USERNAME};", f"PWD={DATABASE_PASSWORD};"]
        )
    return "".join(connection_parts)


def get_engine():
    global engine, SessionLocal
    if engine is not None:
        return engine

    connection_string = build_sqlserver_connection_string()
    connection_url = (
        "mssql+pyodbc:///?odbc_connect="
        + urllib.parse.quote_plus(connection_string)
    )
    try:
        engine = create_engine(
            connection_url,
            pool_pre_ping=True,
            pool_size=DATABASE_POOL_SIZE,
            max_overflow=DATABASE_MAX_OVERFLOW,
            pool_recycle=DATABASE_POOL_RECYCLE,
            pool_timeout=DATABASE_POOL_TIMEOUT,
        )
    except ModuleNotFoundError as error:
        if error.name == "pyodbc":
            raise RuntimeError(
                "SQL Server support requires pyodbc and ODBC Driver 18."
            ) from error
        raise
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine


# Provide database session to FastAPI endpoints
def get_db() -> Generator:
    get_engine()
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
