
from backend.app.database.session import SessionLocal

from backend.app.reconciliation.evidence_graph_service import (
    create_evidence_relationship
)


def test_self_relationship():
    db = SessionLocal()
    try:
        result = create_evidence_relationship(
            db=db,
            source_evidence_id=11,
            target_evidence_id=11,
            relationship_type="supports_delivery_for"
        )

        print("\nSELF RELATIONSHIP TEST")
        print(result)

        assert result["status"] == "error"
        assert result["message"] == (
            "A document cannot be related to itself."
        )
        print("Test passed!")
    finally:
        db.close()


def test_invalid_confidence_score():
    db = SessionLocal()
    try:
        result = create_evidence_relationship(
            db=db,
            source_evidence_id=11,
            target_evidence_id=12,
            relationship_type="supports_delivery_for",
            confidence_score=1.5
        )

        print("\nINVALID CONFIDENCE TEST")
        print(result)

        assert result["status"] == "error"
        assert result["message"] == (
            "Confidence score must be between 0 and 1."
        )
        print("Test passed!")
    finally:
        db.close()


def test_nonexistent_source_evidence():
    db = SessionLocal()
    try:
        result = create_evidence_relationship(
            db=db,
            source_evidence_id=99999,
            target_evidence_id=12,
            relationship_type="supports_delivery_for",
            confidence_score=0.95
        )

        print("\nNONEXISTENT SOURCE TEST")
        print(result)

        assert result["status"] == "error"
        assert result["message"] == (
            "Source evidence was not found."
        )
        print("Test passed!")
    finally:
        db.close()


def test_nonexistent_target_evidence():
    db = SessionLocal()
    try:
        result = create_evidence_relationship(
            db=db,
            source_evidence_id=11,
            target_evidence_id=99999,
            relationship_type="supports_delivery_for",
            confidence_score=0.95
        )

        print("\nNONEXISTENT TARGET TEST")
        print(result)

        assert result["status"] == "error"
        assert result["message"] == (
            "Target evidence was not found."
        )
        print("Test passed!")
    finally:
        db.close()




def test_duplicate_relationship():

    db = SessionLocal()

    try:
        # First attempt: create the relationship
        first_result = create_evidence_relationship(
            db=db,
            source_evidence_id=13,
            target_evidence_id=14,
            relationship_type="test_relationship",
            confidence_score=0.95,
            explanation="Temporary duplicate prevention test"
        )

        print("\nFIRST RELATIONSHIP TEST")
        print(first_result)

        assert first_result["status"] == "success"

        # Second attempt: try creating exactly the same relationship
        second_result = create_evidence_relationship(
            db=db,
            source_evidence_id=13,
            target_evidence_id=14,
            relationship_type="test_relationship",
            confidence_score=0.95,
            explanation="Temporary duplicate prevention test"
        )

        print("\nDUPLICATE RELATIONSHIP TEST")
        print(second_result)

        assert second_result["status"] == "error"
        assert second_result["message"] == (
            "This relationship already exists."
        )

        print("\nDuplicate test passed!")

    finally:
        db.close()



if __name__ == "__main__":
    test_self_relationship()
    test_invalid_confidence_score()
    test_nonexistent_source_evidence()
    test_nonexistent_target_evidence()
    test_duplicate_relationship()
