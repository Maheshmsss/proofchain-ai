
from backend.app.document_processing.pdf_extractor import (
    extract_text_from_pdf
)

# Path of our uploaded PDF
pdf_path = (
    r"backend\app\uploads"
    r"\901591ed177646da9226696f5917e33e.pdf"
)

# Extract text
text = extract_text_from_pdf(pdf_path)

# Display extracted text
print("\n========== EXTRACTED PDF TEXT ==========\n")

print(text)

print("\n========== EXTRACTION COMPLETED ==========")
