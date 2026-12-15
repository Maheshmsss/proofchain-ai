
import openpyxl

workbook = openpyxl.Workbook()

sheet = workbook.active
sheet.title = "Payments"

# Column headings
sheet.append([
    "Invoice No",
    "Customer",
    "Invoice Amount",
    "Paid Amount"
])

# Sample payment records
sheet.append(["INV-001", "XYZ Company", 200000, 100000])
sheet.append(["INV-002", "ABC Traders", 150000, 50000])
sheet.append(["INV-003", "PQR Ltd", 75000, 75000])

# Save Excel file
workbook.save("scripts/test_payments.xlsx")

print("Test Excel file created successfully!")
