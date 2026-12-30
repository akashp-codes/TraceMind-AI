
import os

import jwt
from datetime import datetime, timedelta, timezone
from jwt.exceptions import InvalidTokenError
from passlib.context import CryptContext
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.user import User


pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"
)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def authenticate_user(
    db: Session,
    email: str,
    password: str
):
    if not email or not password:
        return None

    normalized_email = email.strip().lower()
    if not normalized_email:
        return None

    user = (
        db.query(User)
        .filter(func.lower(User.email) == normalized_email)
        .first()
    )

    if not user:
        return None

    if not verify_password(password, user.hashed_password):
        return None

    return user


def create_access_token(user_id: int) -> tuple[str, int]:
    secret_key = os.getenv("JWT_SECRET_KEY")
    algorithm = os.getenv("JWT_ALGORITHM", "HS256")
    raw_minutes = os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30")
    try:
        expires_minutes = max(1, int(raw_minutes))
    except (ValueError, TypeError):
        expires_minutes = 30

    if not secret_key:
        raise RuntimeError("JWT_SECRET_KEY is not configured.")

    expires_in = expires_minutes * 60

    expire = datetime.now(timezone.utc) + timedelta(
        seconds=expires_in
    )

    payload = {
        "sub": str(user_id),
        "exp": expire
    }

    token = jwt.encode(
        payload,
        secret_key,
        algorithm=algorithm
    )

    return token, expires_in


def decode_access_token(token: str) -> int | None:
    """Decode and validate a JWT access token, returning the user ID or None."""
    secret_key = os.getenv("JWT_SECRET_KEY")
    algorithm = os.getenv("JWT_ALGORITHM", "HS256")

    if not secret_key:
        raise RuntimeError("JWT_SECRET_KEY is not configured.")

    if not token or not token.strip():
        return None

    try:
        payload = jwt.decode(
            token.strip(),
            secret_key,
            algorithms=[algorithm]
        )
        user_id = payload.get("sub")
        if user_id is None:
            return None
        return int(user_id)
    except (InvalidTokenError, ValueError, TypeError):
        return None
