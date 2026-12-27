import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from .config import get_config

_ph = PasswordHasher()


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, ValueError):
        return False


def create_access_token(subject: str, role: str = "admin") -> str:
    cfg = get_config()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=cfg.jwt_expire_minutes)).timestamp()),
        "type": "access",
    }
    return jwt.encode(payload, cfg.jwt_secret, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    cfg = get_config()
    payload = jwt.decode(token, cfg.jwt_secret, algorithms=["HS256"])
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("wrong token type")
    return payload


def create_oauth_state(user_id: str) -> str:
    cfg = get_config()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "nonce": secrets.token_urlsafe(24),
        "type": "tiktok_oauth",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=10)).timestamp()),
    }
    return jwt.encode(payload, cfg.jwt_secret, algorithm="HS256")


def decode_oauth_state(state: str) -> dict[str, Any]:
    cfg = get_config()
    payload = jwt.decode(state, cfg.jwt_secret, algorithms=["HS256"])
    if payload.get("type") != "tiktok_oauth":
        raise jwt.InvalidTokenError("wrong state type")
    return payload


def _fernet() -> Fernet:
    cfg = get_config()
    if not cfg.token_encryption_key:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY is not configured")
    try:
        return Fernet(cfg.token_encryption_key.encode())
    except Exception as exc:  # invalid key format
        raise RuntimeError("TOKEN_ENCRYPTION_KEY is not a valid Fernet key") from exc


def encrypt_token(token: str) -> str:
    return _fernet().encrypt(token.encode()).decode()


def decrypt_token(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("Could not decrypt stored OAuth token") from exc


def sign_payload(data: str, secret: str) -> str:
    return hmac.new(secret.encode(), data.encode(), hashlib.sha256).hexdigest()
