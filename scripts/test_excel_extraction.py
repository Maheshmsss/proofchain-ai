
from backend.app.document_processing.excel_extractor import (
    extract_data_from_excel
)

excel_path = "scripts/test_payments.xlsx"

result = extract_data_from_excel(excel_path)

print("\n========== EXTRACTED EXCEL DATA ==========\n")

for record in result:
    print(record)

print("\n========== EXTRACTION COMPLETED ==========")
