"""All settings come from environment variables. Production refuses to start if any are unsafe."""
import os

from cryptography.fernet import Fernet


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


APP_ENV = env("APP_ENV", "development").lower()
PRODUCTION = APP_ENV == "production"
DATABASE_URL = env("DATABASE_URL")
SESSION_SECRET = env("SESSION_SECRET")          # signs login tokens
PII_ENCRYPTION_KEY = env("PII_ENCRYPTION_KEY")  # Fernet key: encrypts name, ID and phone
REPORTER_HASH_KEY = env("REPORTER_HASH_KEY")    # HMAC key: recognises a repeat reporter
DEV_FERNET_KEY = "ZGV2LW9ubHkta2V5LW5vdC1mb3ItcHJvZHVjdGlvbiE="     # published in compose.yaml; local use only
TRUST_PROXY_HEADERS = env("TRUST_PROXY_HEADERS") == "1"


def check_settings() -> None:
    """Stop at startup with a clear message instead of failing on the first request."""
    problems = []
    if not DATABASE_URL:
        problems.append("DATABASE_URL is required")
    for name, value in (("SESSION_SECRET", SESSION_SECRET), ("REPORTER_HASH_KEY", REPORTER_HASH_KEY)):
        if len(value) < 32:
            problems.append(f"{name} must be at least 32 characters")
    try:
        Fernet(PII_ENCRYPTION_KEY.encode())
    except ValueError:
        problems.append("PII_ENCRYPTION_KEY must be a valid Fernet key")
    if len({SESSION_SECRET, REPORTER_HASH_KEY, PII_ENCRYPTION_KEY}) < 3:
        problems.append("the three secrets must be different from each other")
    if PRODUCTION and ("dev-only" in SESSION_SECRET + REPORTER_HASH_KEY or PII_ENCRYPTION_KEY == DEV_FERNET_KEY):
        problems.append("development secrets must not be used in production")
    if PRODUCTION and not any(f"sslmode={mode}" in DATABASE_URL for mode in ("require", "verify-ca", "verify-full")):
        problems.append("production DATABASE_URL must use sslmode=require")
    if problems:
        raise RuntimeError("Configuration error: " + "; ".join(problems))
