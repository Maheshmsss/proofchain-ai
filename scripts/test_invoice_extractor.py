
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.document_processing.invoice_extractor import (
    extract_invoice_fields
)

# Sample text obtained from your invoice.jpeg OCR extraction
ocr_text = """
Invoice

Billed to: Invoice No. 12345

Estelle Darcy 30 July 2025

Subtotal 870
Tax (10%) $87

Total $957
"""

# Extract structured invoice fields
invoice_data = extract_invoice_fields(ocr_text)

print("STRUCTURED INVOICE DATA")
print("-----------------------")

for field, value in invoice_data.items():
    print(f"{field}: {value}")
