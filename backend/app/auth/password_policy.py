"""Password policy shared by registration, password change and reset.

The policy follows the current NIST guidance: length over composition, no
forced rotation, and rejection of common or context-derived passwords. Error
messages never include the submitted password.
"""

import re

MIN_LENGTH = 12
MAX_LENGTH = 256

# Small, auditable baseline list. The check is intentionally case-insensitive;
# deployments can extend the list without changing application code.
COMMON_PASSWORDS = {
    "123456789012",
    "1234567890123",
    "12345678901234",
    "password1234",
    "password12345",
    "passwordpassword",
    "qwertyuiop12",
    "qwertyuiop123",
    "letmein12345",
    "welcome12345",
    "admin1234567",
    "iloveyou1234",
    "monkey123456",
    "dragon123456",
    "football1234",
    "baseball1234",
    "sunshine1234",
    "princess1234",
    "trustno1trustno1",
    "changeme1234",
    "proofchain123",
    "proofchain2026",
}

_SEQUENTIAL_PATTERNS = (
    "0123456789",
    "1234567890",
    "9876543210",
    "abcdefghijklmnopqrstuvwxyz",
    "qwertyuiop",
    "asdfghjkl",
)

_ERROR_MESSAGE = "Password does not meet the security policy"


def _compact(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def _contains_context(password: str, value: str | None) -> bool:
    if not value:
        return False
    compact_value = _compact(value)
    if len(compact_value) < 4:
        return False
    return compact_value in _compact(password)


def validate_password(
    password: str,
    *,
    email: str | None = None,
    organization_name: str | None = None,
    full_name: str | None = None,
) -> None:
    """Raise ``ValueError`` when the password is unacceptable.

    The caller is responsible for converting the error into a field-level 422
    response. The message is deliberately generic and stable.
    """
    if not isinstance(password, str) or not password:
        raise ValueError(_ERROR_MESSAGE)
    if len(password) < MIN_LENGTH or len(password) > MAX_LENGTH:
        raise ValueError(_ERROR_MESSAGE)
    if not password.strip():
        raise ValueError(_ERROR_MESSAGE)

    normalized = password.casefold()
    if normalized in COMMON_PASSWORDS:
        raise ValueError(_ERROR_MESSAGE)

    # Reject trivially repeated or sequential secrets such as aaaaaaaaaaaa or
    # 12345678901234567890.
    if re.fullmatch(r"(.)\1{%d,}" % (MIN_LENGTH - 1), password):
        raise ValueError(_ERROR_MESSAGE)
    compact = _compact(password)
    for pattern in _SEQUENTIAL_PATTERNS:
        if len(pattern) >= MIN_LENGTH and pattern in compact:
            raise ValueError(_ERROR_MESSAGE)

    if email:
        local_part = email.split("@", 1)[0]
        if _contains_context(password, local_part) or _contains_context(password, email):
            raise ValueError(_ERROR_MESSAGE)
    if _contains_context(password, organization_name):
        raise ValueError(_ERROR_MESSAGE)
    if _contains_context(password, full_name):
        raise ValueError(_ERROR_MESSAGE)
