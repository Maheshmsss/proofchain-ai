"""Create missing ProofChain tables in an explicitly named SQL Server test DB.

This script never drops or alters existing tables. It refuses to target the
configured application database and requires a database name containing
"test" or "integration".
"""

import os
import urllib.parse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, inspect, text

from backend.app.core import config
from backend.app.database.base import Base


def main() -> int:
    database = os.getenv("PROOFCHAIN_TEST_DB_NAME", "").strip()
    server = os.getenv("PROOFCHAIN_TEST_DB_SERVER", "").strip()
    if not database or not server:
        print("Set PROOFCHAIN_TEST_DB_NAME and PROOFCHAIN_TEST_DB_SERVER first.")
        return 2
    if database.casefold() == config.DATABASE_NAME.casefold():
        print("Refusing: test database name matches PROOFCHAIN_DB_NAME.")
        return 2
    if "test" not in database.casefold() and "integration" not in database.casefold():
        print("Refusing: test database name must contain 'test' or 'integration'.")
        return 2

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
    elif not username or not password:
        print("SQL authentication requires PROOFCHAIN_TEST_DB_USERNAME and PROOFCHAIN_TEST_DB_PASSWORD.")
        return 2
    else:
        parts.extend([f"UID={username};", f"PWD={password};"])

    engine = create_engine(
        "mssql+pyodbc:///?odbc_connect=" + urllib.parse.quote_plus("".join(parts)),
        pool_pre_ping=True,
    )
    try:
        with engine.begin() as connection:
            actual = connection.execute(text("SELECT DB_NAME()")).scalar_one()
            if str(actual).casefold() != database.casefold():
                print("Refusing: connected database does not match configured test database.")
                return 2
            before = set(inspect(connection).get_table_names())
            Base.metadata.create_all(bind=connection, checkfirst=True)
            after = set(inspect(connection).get_table_names())
        print(f"test_database={database}")
        print("created_missing_tables=" + ",".join(sorted(after - before) or ["none"]))
        print("Existing tables were not dropped or altered.")
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
