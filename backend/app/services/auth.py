"""Password hashing, JWT issue/verify, and initial admin seeding service."""

from datetime import UTC, datetime, timedelta
from typing import Any, cast

import bcrypt
import jwt
from sqlalchemy.orm import Session

from app import crud
from app.config import Settings
from app.models import User, UserRole


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt with a random per-user salt."""
    digest = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt())
    return digest.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Constant-time bcrypt password verification."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user: User, settings: Settings) -> str:
    """Issue a signed JWT bearer token encoding user ID, email, role, and expiry."""
    expire_at = datetime.now(UTC) + timedelta(minutes=settings.jwt_expire_minutes)
    payload: dict[str, Any] = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "exp": expire_at,
    }
    return cast(str, jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm))


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate a JWT bearer token; raises PyJWTError if invalid/expired."""
    decoded = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )
    return cast(dict[str, Any], decoded)


def authenticate_user(session: Session, email: str, password: str) -> User | None:
    """Return active user when credentials match, otherwise None."""
    user = crud.get_user_by_email(session, email)
    if user is None or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def ensure_seed_admin_user(session: Session, settings: Settings) -> User | None:
    """Create the initial Admin account from env settings if no users exist yet."""
    if crud.count_users(session) > 0:
        return None
    user = crud.create_user(
        session,
        {
            "email": settings.admin_email.strip().lower(),
            "full_name": "System Administrator",
            "password_hash": hash_password(settings.admin_password),
            "role": UserRole.ADMIN.value,
            "is_active": True,
        },
    )
    session.commit()
    session.refresh(user)
    return user
