
from typing import Literal

from pydantic import BaseModel


class EvidenceRelationshipVerificationRequest(BaseModel):
    verification_status: Literal[
        "pending",
        "verified",
        "rejected"
    ]
