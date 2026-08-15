import hmac
import os
import re
import secrets

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app, session
from werkzeug.security import check_password_hash, generate_password_hash

PASSWORD_MIN_LENGTH = 8

_SPECIAL_CHARS_RE = r"""[!@#$%^&*()_+\-=\[\]{};':"\\|,.<>\/?]"""


def password_strength_errors(password: str):
    """Return a list of human-readable reasons the password is not strong enough.

    Policy: min 8 characters, at least one uppercase, one lowercase, one digit,
    and one special character. Empty list means the password passes.
    """
    password = password or ""
    errors = []
    if len(password) < PASSWORD_MIN_LENGTH:
        errors.append(f"at least {PASSWORD_MIN_LENGTH} characters")
    if not re.search(r"[A-Z]", password):
        errors.append("one uppercase letter (A-Z)")
    if not re.search(r"[a-z]", password):
        errors.append("one lowercase letter (a-z)")
    if not re.search(r"[0-9]", password):
        errors.append("one number (0-9)")
    if not re.search(_SPECIAL_CHARS_RE, password):
        errors.append("one special character (!@#$%^&* etc.)")
    return errors


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    if not password_hash or not password:
        return False
    return check_password_hash(password_hash, password)


# ---------------------------------------------------------------------------
# Fernet-based encryption for API keys stored in the database.
# The key itself lives in instance/secret.key (outside version control) and
# is generated automatically on first run.
# ---------------------------------------------------------------------------

_fernet_cache = None


def _load_or_create_key() -> bytes:
    key_path = current_app.config["FERNET_KEY_FILE"]
    os.makedirs(os.path.dirname(key_path), exist_ok=True)
    if os.path.exists(key_path):
        with open(key_path, "rb") as fh:
            return fh.read().strip()
    key = Fernet.generate_key()
    with open(key_path, "wb") as fh:
        fh.write(key)
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return key


def get_fernet() -> Fernet:
    global _fernet_cache
    if _fernet_cache is None:
        _fernet_cache = Fernet(_load_or_create_key())
    return _fernet_cache


def encrypt_text(plain: str):
    if not plain:
        return None
    return get_fernet().encrypt(plain.encode("utf-8")).decode("utf-8")


def decrypt_text(token: str):
    if not token:
        return None
    try:
        return get_fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        return None


# ---------------------------------------------------------------------------
# Lightweight CSRF protection (no external dependency).
# ---------------------------------------------------------------------------

def get_csrf_token() -> str:
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    return session["csrf_token"]


def validate_csrf(token) -> bool:
    real = session.get("csrf_token")
    if not real or not token:
        return False
    return hmac.compare_digest(real, token)
