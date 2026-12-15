
from backend.app.database.session import SessionLocal
from backend.app.database import base
from backend.app.models.evidence import Evidence


def create_test_evidence():
    db = SessionLocal()

    try:
        test_documents = [
            Evidence(
                document_name="graph_test_document_A.pdf",
                document_type="PDF",
                document_category="test_document",
                file_path="TEST_ONLY/document_A.pdf",
                description="Temporary Evidence Graph duplicate test record A"
            ),
            Evidence(
                document_name="graph_test_document_B.pdf",
                document_type="PDF",
                document_category="test_document",
                file_path="TEST_ONLY/document_B.pdf",
                description="Temporary Evidence Graph duplicate test record B"
            )
        ]

        db.add_all(test_documents)
        db.commit()

        for document in test_documents:
            db.refresh(document)
            print(
                f"Created test evidence: "
                f"ID={document.id}, "
                f"Name={document.document_name}"
            )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    create_test_evidence()
