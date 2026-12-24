import base64
import hashlib
import hmac
import json
import os
import secrets
import time

def hash_secret(value):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", value.encode(), salt.encode(), 310000).hex()
    return salt + ":" + digest

def verify_secret(value, stored):
    try:
        salt, expected = stored.split(":")
        actual = hashlib.pbkdf2_hmac("sha256", value.encode(), salt.encode(), 310000).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

# Precomputed dummy hash to keep timing uniform when an account or camp does not exist.
DUMMY_HASH = hash_secret("dummy-timing-guard")

# Local sessions expire when the process restarts unless SESSION_SECRET is configured.
_ephemeral_secret = secrets.token_urlsafe(48)

def _get_secret():
    return os.getenv("SESSION_SECRET") or _ephemeral_secret

def issue_token(user_id, auth_version=0):
    payload = base64.urlsafe_b64encode(json.dumps({"uid": user_id, "ver": auth_version, "exp": int(time.time()) + 3600}, separators=(",", ":")).encode()).decode().rstrip("=")
    signature = hmac.new(_get_secret().encode(), payload.encode(), hashlib.sha256).hexdigest()
    return payload + "." + signature

def read_token(token, expected_version=None):
    if not isinstance(token, str) or "." not in token:
        return None
    try:
        payload, signature = token.split(".")
        expected = hmac.new(_get_secret().encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        uid = data.get("uid")
        version = data.get("ver", 0)
        exp = data.get("exp")
        if isinstance(uid, bool) or not isinstance(uid, int):
            return None
        if isinstance(exp, bool) or not isinstance(exp, (int, float)):
            return None
        if isinstance(version, bool) or not isinstance(version, int):
            return None
        if expected_version is not None and version != expected_version:
            return None
        return uid if exp > time.time() else None
    except (ValueError, KeyError, TypeError, UnicodeError):
        return None

