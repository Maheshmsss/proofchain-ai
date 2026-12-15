"""Read-only preflight inspection for Phase 4.1 Tasks 2 & 3 database migration.

Connects to the configured SQL Server database in read-only mode (SELECT / sys.*
only) and reports:
1. Presence of organizations, users, organization_memberships tables.
2. Presence and nullability of organization_id columns on business/audit tables.
3. Counts of NULL organization_id rows and invalid organization_id references.
4. Existing single-column unique constraints on business document numbers.
5. Potential duplicate document numbers (globally and within organizations).

Never modifies schema or data.
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import inspect, text

from backend.app.core import config
from backend.app.database.session import get_engine


BUSINESS_TABLES = (
    "customers",
    "purchase_orders",
    "invoices",
    "deliveries",
    "payments",
    "evidence",
    "evidence_relationships",
    "audit_logs",
)

UNIQUE_NUMBER_TARGETS = (
    ("invoices", "invoice_number"),
    ("purchase_orders", "po_number"),
    ("deliveries", "delivery_number"),
    ("payments", "payment_reference"),
)


def main() -> int:
    engine = get_engine()
    try:
        with engine.connect() as conn:
            db_name = conn.execute(text("SELECT DB_NAME()")).scalar_one()
            print(f"Database: {db_name} (server={config.DATABASE_SERVER})")

            inspector = inspect(conn)
            existing_tables = set(inspector.get_table_names())
            auth_tables = ("organizations", "users", "organization_memberships")
            print("\n[1] Auth tables:")
            for table in auth_tables:
                print(f"  - {table}: {'present' if table in existing_tables else 'MISSING'}")

            has_orgs_table = "organizations" in existing_tables

            print("\n[2] Business/audit table ownership status:")
            for table in BUSINESS_TABLES:
                if table not in existing_tables:
                    print(f"  - {table}: MISSING")
                    continue
                total = conn.execute(text(f"SELECT COUNT(*) FROM [{table}]")).scalar_one()
                columns = {col["name"]: col for col in inspector.get_columns(table)}
                org_col = columns.get("organization_id")
                if org_col is None:
                    print(
                        f"  - {table}: rows={total}, organization_id=MISSING "
                        f"(all {total} rows lack tenant ownership)"
                    )
                    continue

                null_count = conn.execute(
                    text(f"SELECT COUNT(*) FROM [{table}] WHERE organization_id IS NULL")
                ).scalar_one()
                invalid_count = 0
                if has_orgs_table:
                    invalid_count = conn.execute(
                        text(
                            f"SELECT COUNT(*) FROM [{table}] t "
                            "LEFT JOIN organizations o ON o.id = t.organization_id "
                            "WHERE t.organization_id IS NOT NULL AND o.id IS NULL"
                        )
                    ).scalar_one()
                print(
                    f"  - {table}: rows={total}, nullable={org_col['nullable']}, "
                    f"null_org_rows={null_count}, invalid_org_refs={invalid_count}"
                )

            print("\n[3] Unique constraints on target document number columns:")
            rows = conn.execute(
                text(
                    "SELECT t.name AS table_name, i.name AS index_name, c.name AS col_name "
                    "FROM sys.indexes i "
                    "JOIN sys.tables t ON i.object_id = t.object_id "
                    "JOIN sys.index_columns ic ON i.object_id = ic.object_id AND i.index_id = ic.index_id "
                    "JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id "
                    "WHERE i.is_unique = 1 AND i.is_primary_key = 0 "
                    "ORDER BY t.name, i.name, ic.key_ordinal"
                )
            ).fetchall()
            for table_name, index_name, col_name in rows:
                print(f"  - {table_name}.{col_name}: {index_name}")

            print("\n[4] Duplicate checks on target document number columns:")
            for table, column in UNIQUE_NUMBER_TARGETS:
                if table not in existing_tables:
                    continue
                columns = {col["name"] for col in inspector.get_columns(table)}
                if "organization_id" in columns:
                    dups = conn.execute(
                        text(
                            f"SELECT organization_id, [{column}], COUNT(*) AS cnt "
                            f"FROM [{table}] GROUP BY organization_id, [{column}] HAVING COUNT(*) > 1"
                        )
                    ).fetchall()
                    print(f"  - {table}.(organization_id, {column}) duplicates: {len(dups)}")
                else:
                    dups = conn.execute(
                        text(
                            f"SELECT [{column}], COUNT(*) AS cnt "
                            f"FROM [{table}] GROUP BY [{column}] HAVING COUNT(*) > 1"
                        )
                    ).fetchall()
                    print(f"  - {table}.{column} global duplicates: {len(dups)}")
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
