
from sqlalchemy import text
from backend.app.database.session import engine

with engine.connect() as conn:
    result = conn.execute(
        text("""
            SELECT COLUMN_NAME, DATA_TYPE
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'evidence'
            AND COLUMN_NAME = 'extracted_text'
        """)
    )

    print(result.fetchall())
