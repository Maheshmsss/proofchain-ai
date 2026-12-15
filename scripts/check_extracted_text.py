
from backend.app.database.session import SessionLocal
from backend.app.models.evidence import Evidence

db = SessionLocal()

try:
    document = db.query(Evidence).filter(
        Evidence.id == 4
    ).first()

    if document and document.extracted_text:
        print("SUCCESS: OCR text saved in SQL Server.")
        print("Document:", document.document_name)
        print("Extracted text length:", len(document.extracted_text))
        print("\nExtracted text:")
        print(document.extracted_text[:1000])
    else:
        print("Extracted text not found.")

finally:
    db.close()
