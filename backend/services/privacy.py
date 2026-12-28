"""Protect citizen identity: encryption for storage, keyed fingerprints for counting."""
import hashlib
import hmac
import re

from cryptography.fernet import Fernet, InvalidToken

from ..config import PII_ENCRYPTION_KEY, REPORTER_HASH_KEY


def encrypt(value: str) -> str:
    return Fernet(PII_ENCRYPTION_KEY.encode()).encrypt(value.encode()).decode()


def decrypt(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return Fernet(PII_ENCRYPTION_KEY.encode()).decrypt(value.encode()).decode()
    except InvalidToken:        # encrypted with an older key
        return None


def fingerprint(value: str) -> str:
    """HMAC-SHA256: equal inputs match, but nobody can guess the input without the key."""
    return hmac.new(REPORTER_HASH_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


def hide_numbers(text: str) -> str:
    """Remove phone-like or ID-like numbers that a citizen typed inside free text."""
    return re.sub(r"(?:DEMO-ID-)?\+?[\d٠-٩](?:[ -]?[\d٠-٩]){6,}", "[رقم محذوف]", text)
