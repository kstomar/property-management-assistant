import hashlib
import secrets
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_session
from app.models import Owner
from app.services.common import DomainError, utc_now

COOKIE_NAME = "owner_session"
DEVICE_COOKIE_NAME = "known_device"
DEVICE_DAYS = 180
hasher = PasswordHasher()


def password_matches(password_hash: str, password: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except VerificationError:
        return False


def ensure_owner(session: Session) -> None:
    """Create the single owner from the environment, or apply a changed email or password."""
    settings = get_settings()
    if len(settings.owner_password) < 10:
        raise RuntimeError("OWNER_PASSWORD must have at least 10 characters")
    if len(settings.session_secret) < 32:
        raise RuntimeError("SESSION_SECRET must have at least 32 characters")
    owner = session.get(Owner, 1)
    if owner is None:
        owner = Owner(id=1, email=settings.owner_email, password_hash=hasher.hash(settings.owner_password))
        session.add(owner)
    elif not password_matches(owner.password_hash, settings.owner_password):
        owner.password_hash = hasher.hash(settings.owner_password)
    owner.email = settings.owner_email.strip().lower()
    session.commit()


def _fingerprint(owner: Owner) -> str:
    """Changes with the password, so a new password ends every open session."""
    return hashlib.sha256(owner.password_hash.encode()).hexdigest()[:16]


def create_session_token(owner: Owner) -> str:
    settings = get_settings()
    expires = utc_now() + timedelta(hours=settings.session_hours)
    claims = {"sub": "owner", "version": _fingerprint(owner), "exp": expires}
    return jwt.encode(claims, settings.session_secret, algorithm="HS256")


def create_device_token(owner: Owner, device: str | None) -> str:
    """Mark a browser that knew the password. It gives no access, only a login limit of its own."""
    claims = {
        "sub": "device",
        "device": device or secrets.token_hex(16),
        "version": _fingerprint(owner),
        "exp": utc_now() + timedelta(days=DEVICE_DAYS),
    }
    return jwt.encode(claims, get_settings().session_secret, algorithm="HS256")


def known_device(request: Request, owner: Owner | None) -> str | None:
    try:
        claims = jwt.decode(
            request.cookies.get(DEVICE_COOKIE_NAME, ""),
            get_settings().session_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "device"]},
        )
    except jwt.InvalidTokenError:
        return None
    is_valid = owner and claims["sub"] == "device" and claims.get("version") == _fingerprint(owner)
    return claims["device"] if is_valid else None


def require_owner(request: Request, session: Session = Depends(get_session)) -> Owner:
    try:
        claims = jwt.decode(
            request.cookies.get(COOKIE_NAME, ""),
            get_settings().session_secret,
            algorithms=["HS256"],
            options={"require": ["exp"]},
        )
    except jwt.InvalidTokenError as error:
        raise DomainError("Sign in to continue", 401) from error
    owner = session.get(Owner, 1)
    if owner is None or claims.get("sub") != "owner" or claims.get("version") != _fingerprint(owner):
        raise DomainError("Sign in to continue", 401)
    # Browsers do not let another site add this header, which backs up the SameSite cookie.
    if request.method not in ("GET", "HEAD") and request.headers.get("x-requested-with") != "dashboard":
        raise DomainError("The request did not come from the dashboard", 403)
    return owner
