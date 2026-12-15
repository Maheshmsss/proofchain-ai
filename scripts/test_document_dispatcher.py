
import sys
from pathlib import Path

# Add the project root to Python's import path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.document_processing.document_dispatcher import (
    process_document
)

test_files = [
    "scripts/test_invoice.png",
    "scripts/test_payments.csv",
    "scripts/test_payments.xlsx"
]

for file_path in test_files:

    print("\n" + "=" * 50)
    print("FILE:", file_path)
    print("=" * 50)

    result = process_document(str(PROJECT_ROOT / file_path))

    if isinstance(result, str):
        print(result[:500])
    else:
        print("Records extracted:", len(result))
        print(result[:2])
