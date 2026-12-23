"""비밀번호 해시와 로그인 처리 (표준 라이브러리만 사용)."""
from __future__ import annotations

import hashlib
import hmac
import secrets

from . import db

_ITER = 200_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), _ITER).hex()
    return f"pbkdf2${_ITER}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, digest = stored.split("$")
    except ValueError:
        return False
    calc = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters)).hex()
    return hmac.compare_digest(calc, digest)


def authenticate(username: str, password: str):
    """성공하면 사용자 dict, 실패하면 None."""
    row = db.get_user_by_username(username.strip())
    if not row or not row["active"]:
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    return {"id": row["id"], "username": row["username"], "name": row["display_name"], "role": row["role"]}
