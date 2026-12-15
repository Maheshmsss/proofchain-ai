"""Read-only SQL Server diagnostic for Phase 4.

The script never creates tables or writes application data. It reports only
non-secret connection metadata and whether a small schema query succeeds.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pyodbc
from sqlalchemy import text

from backend.app.core import config
from backend.app.database.session import get_engine


def safe_error(error: Exception) -> str:
    detail = str(error)
    for secret in (config.DATABASE_PASSWORD, config.DATABASE_USERNAME):
        if secret:
            detail = detail.replace(secret, "[redacted]")
    detail = re.sub(r"(?i)(PWD|PASSWORD|UID)\s*=\s*[^;\s]+", r"\1=[redacted]", detail)
    return f"{type(error).__name__}: {detail[:900]}"


def main() -> int:
    print(f"python={sys.version.split()[0]}")
    print(f"pyodbc={pyodbc.version}")
    print(f"odbc_drivers={', '.join(pyodbc.drivers())}")
    print(f"server={config.DATABASE_SERVER}")
    print(f"database={config.DATABASE_NAME}")
    print(f"driver={config.DATABASE_DRIVER}")
    print(f"authentication={'windows_integrated' if config.DATABASE_TRUSTED_CONNECTION else 'sql_credentials'}")
    print(f"encrypt=yes; trust_server_certificate=yes")

    engine = None
    try:
        engine = get_engine()
        with engine.connect() as connection:
            print("connectivity=PASS")
            identity = connection.execute(
                text(
                    "SELECT DB_NAME() AS database_name, @@VERSION AS server_version, "
                    "CONNECTIONPROPERTY('net_transport') AS transport"
                )
            ).one()
            print(f"connected_database={identity.database_name}")
            print(f"transport={identity.transport}")
            print(f"server_version={str(identity.server_version).splitlines()[0][:180]}")
            # Metadata only: no table or row mutation.
            count = connection.execute(
                text("SELECT COUNT(*) FROM sys.tables WHERE is_ms_shipped = 0")
            ).scalar_one()
            print(f"schema_inspection=PASS; user_tables={count}")
        return 0
    except Exception as error:
        print(f"connectivity=FAIL; {safe_error(error)}")
        print("schema_inspection=NOT_EXECUTED")
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
