"""Run non-destructive SQL Server/SQLAlchemy connectivity checks.

Commit and rollback are exercised only against a connection-scoped SQL Server
temporary table. No permanent application table or record is written.
"""

import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.core import config
from backend.app.database.session import get_engine
from backend.main import app


def safe_error(error: Exception) -> str:
    detail = str(error)
    for secret in (config.DATABASE_PASSWORD, config.DATABASE_USERNAME):
        if secret:
            detail = detail.replace(secret, "[redacted]")
    detail = re.sub(
        r"(?i)(PWD|PASSWORD|UID)\s*=\s*[^;\s]+",
        r"\1=[redacted]",
        detail,
    )
    return f"{type(error).__name__}: {detail[:900]}"


def main() -> int:
    engine = get_engine()
    try:
        with engine.connect() as connection:
            print("engine_connection=PASS")
            print(f"engine_select_1={connection.execute(text('SELECT 1')).scalar_one()}")
            identity = connection.execute(
                text(
                    "SELECT DB_NAME() AS database_name, "
                    "CONNECTIONPROPERTY('net_transport') AS transport"
                )
            ).one()
            print(f"connected_database={identity.database_name}")
            print(f"connection_transport={identity.transport}")

            # A local temporary table is scoped to this SQL Server connection.
            table_name = f"#ProofChainProbe_{uuid.uuid4().hex}"
            connection.execute(
                text(
                    f"CREATE TABLE {table_name} "
                    "(id INT NOT NULL PRIMARY KEY, label NVARCHAR(30) NOT NULL)"
                )
            )
            connection.commit()
            connection.execute(
                text(f"INSERT INTO {table_name} (id,label) VALUES (1,'committed')")
            )
            connection.commit()
            print("temporary_table_commit=PASS")
            connection.execute(
                text(f"INSERT INTO {table_name} (id,label) VALUES (2,'rolled-back')")
            )
            connection.rollback()
            count = connection.execute(
                text(f"SELECT COUNT(*) FROM {table_name}")
            ).scalar_one()
            if count != 1:
                raise AssertionError("Rollback did not preserve only the committed row.")
            print("temporary_table_rollback=PASS")
            connection.execute(text(f"DROP TABLE {table_name}"))
            connection.commit()

        with Session(engine) as session:
            result = session.execute(text("SELECT 1")).scalar_one()
            print(f"sqlalchemy_session_select_1={result}")

        with TestClient(app) as client:
            response = client.get("/ready")
            print(f"ready_status={response.status_code}")
            print(f"ready_body={response.json()}")
            if response.status_code != 200:
                return 1
        return 0
    except Exception as error:
        print(f"database_check=FAIL {safe_error(error)}")
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
