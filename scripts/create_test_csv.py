
import csv

csv_path = "scripts/test_payments.csv"

headers = [
    "Invoice No",
    "Customer",
    "Invoice Amount",
    "Paid Amount"
]

records = [
    ["INV-001", "XYZ Company", 200000, 100000],
    ["INV-002", "ABC Traders", 150000, 50000],
    ["INV-003", "PQR Ltd", 75000, 75000]
]

with open(csv_path, mode="w", newline="", encoding="utf-8") as file:

    writer = csv.writer(file)

    writer.writerow(headers)
    writer.writerows(records)

print("Test CSV file created successfully!")
