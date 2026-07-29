"""
Lightweight auth helpers — no extra third-party packages required.

- Passwords are hashed with PBKDF2-HMAC-SHA256 (stdlib `hashlib`).
- Sessions are a signed cookie (HMAC-SHA256, stdlib `hmac`) storing a small
  JSON payload: {"role": "admin"} or {"role": "customer", "project_id": 3}.
  Nothing sensitive is stored server-side; the signature just proves the
  cookie wasn't tampered with.

IMPORTANT: change SECRET_KEY before deploying this for real — anyone who
knows it can forge a valid session cookie (e.g. log in as any customer).
Best practice is to load it from an environment variable instead.
"""
import base64
import hashlib
import hmac
import json
import os

SECRET_KEY = os.environ.get("PNC_SECRET_KEY", "please-change-this-secret-key")
SESSION_COOKIE_NAME = "pnc_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 7  # 7 days

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "PNC123Solar123"  # change here if the admin password needs to change


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

def hash_password(password: str, salt: bytes | None = None) -> str:
    if salt is None:
        salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return f"{base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_b64, hash_b64 = stored_hash.split("$")
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
    except (ValueError, TypeError):
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return hmac.compare_digest(candidate, expected)


# Precompute so admin login is checked the same way as customer logins.
ADMIN_PASSWORD_HASH = hash_password(ADMIN_PASSWORD)


# ---------------------------------------------------------------------------
# Signed session cookie
# ---------------------------------------------------------------------------

def sign_session(data: dict) -> str:
    payload = base64.urlsafe_b64encode(json.dumps(data).encode("utf-8")).decode("utf-8")
    sig = hmac.new(SECRET_KEY.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session(cookie_value: str) -> dict | None:
    try:
        payload, sig = cookie_value.split(".", 1)
        expected_sig = hmac.new(SECRET_KEY.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        return json.loads(base64.urlsafe_b64decode(payload.encode("utf-8")).decode("utf-8"))
    except Exception:
        return None