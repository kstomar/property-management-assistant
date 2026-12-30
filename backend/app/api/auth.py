from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_session
from app.models import Owner
from app.redis_client import enforce_rate_limit
from app.schemas import LoginInput
from app.security import (
    COOKIE_NAME,
    DEVICE_COOKIE_NAME,
    DEVICE_DAYS,
    create_device_token,
    create_session_token,
    known_device,
    password_matches,
    require_owner,
)
from app.services.common import DomainError, audit

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
def login(data: LoginInput, request: Request, response: Response, session: Session = Depends(get_session)):
    # A browser that has signed in before has its own limit, so strangers cannot use up the owner's attempts.
    # Everyone else shares one limit, because proxies hide the caller's address.
    owner = session.get(Owner, 1)
    device = known_device(request, owner)
    enforce_rate_limit(f"login:{device}" if device else "login", limit=10, window_seconds=300)
    password_ok = owner is not None and password_matches(owner.password_hash, data.password)
    if not password_ok or data.email.strip().lower() != owner.email:
        audit(session, "anonymous", "login.failed")
        session.commit()
        raise DomainError("The email or password is wrong", 401)
    audit(session, "owner", "login.succeeded")
    session.commit()
    settings = get_settings()
    response.set_cookie(
        COOKIE_NAME,
        create_session_token(owner),
        max_age=settings.session_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        DEVICE_COOKIE_NAME,
        create_device_token(owner, device),
        max_age=DEVICE_DAYS * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/api/auth",
    )
    return {"email": owner.email}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"signed_out": True}


@router.get("/me")
def me(owner: Owner = Depends(require_owner)):
    return {"email": owner.email}
