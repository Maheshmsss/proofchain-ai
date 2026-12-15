
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.document_processing.invoice_pipeline import (
    process_invoice_text
)

# OCR text from your invoice.jpeg
ocr_text = """
Invoice

Billed to: Invoice No. 12345

Estelle Darcy 30 July 2025

Subtotal 870
Tax (10%) $87

Total $957
"""

# Run the complete pipeline
result = process_invoice_text(ocr_text)

print("PROOFCHAIN AI - INVOICE PROCESSING")
print("----------------------------------")

print("\nEXTRACTED INVOICE DATA")
print(result["invoice_data"])

print("\nVALIDATION RESULT")
print(result["validation"])
