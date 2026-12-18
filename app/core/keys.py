import hashlib
import secrets

PREFIX_LEN = 11  # "gw_" + 8 characters, safe to show in lists


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def new_key() -> tuple[str, str, str]:
    """Return (full key, display prefix, hash). Only the prefix and hash are stored."""
    key = "gw_" + secrets.token_urlsafe(32)
    return key, key[:PREFIX_LEN], hash_key(key)
