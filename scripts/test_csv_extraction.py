
from backend.app.document_processing.csv_extractor import (
    extract_data_from_csv
)

csv_path = "scripts/test_payments.csv"

result = extract_data_from_csv(csv_path)

print("\n========== EXTRACTED CSV DATA ==========\n")

for record in result:
    print(record)

print("\n========== EXTRACTION COMPLETED ==========")
