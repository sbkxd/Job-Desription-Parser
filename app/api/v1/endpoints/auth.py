"""Authentication endpoints using signed JWTs in HttpOnly cookies."""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from app.api.dependencies.auth import AuthenticatedUser, get_current_user
from app.config.settings import AppEnv, get_settings

router = APIRouter(prefix="/auth", tags=["Authentication"])

SESSION_COOKIE_NAME = "landr_session"

# Default local/demo account (PBKDF2-HMAC-SHA256)
_DEMO_SALT = b"landr-auth-salt-v1"
_DEMO_USERS: dict[str, bytes] = {
    "admin@landr.local": hashlib.pbkdf2_hmac(
        "sha256", b"Landr@2026!", _DEMO_SALT, 100_000
    ),
}


class LoginRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=256)
    password: str = Field(..., min_length=1, max_length=256)


class AuthStatusResponse(BaseModel):
    authenticated: bool
    user_id: str


@router.post("/login", response_model=AuthStatusResponse)
async def login(payload: LoginRequest, response: Response) -> AuthStatusResponse:
    """Verify credentials, issue a signed JWT, and set an HttpOnly session cookie."""
    uid = payload.user_id.strip()
    expected_hash = _DEMO_USERS.get(uid)
    actual_hash = hashlib.pbkdf2_hmac(
        "sha256", payload.password.encode("utf-8"), _DEMO_SALT, 100_000
    )
    if expected_hash is None or not hmac.compare_digest(expected_hash, actual_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user ID or password.",
        )

    settings = get_settings()
    now = datetime.now(timezone.utc)
    claims: dict[str, object] = {
        "sub": payload.user_id.strip(),
        "iat": now,
        "exp": now + timedelta(hours=24),
    }
    if settings.JWT_ISSUER:
        claims["iss"] = settings.JWT_ISSUER
    if settings.JWT_AUDIENCE:
        claims["aud"] = settings.JWT_AUDIENCE

    token = jwt.encode(
        claims,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    is_prod = settings.APP_ENV != AppEnv.LOCAL
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="none" if is_prod else "lax",
        secure=is_prod,
        max_age=24 * 3600,
        path="/",
    )
    return AuthStatusResponse(authenticated=True, user_id=payload.user_id.strip())


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    """Clear the HttpOnly session cookie."""
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"authenticated": False}


@router.get("/me", response_model=AuthStatusResponse)
async def me(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AuthStatusResponse:
    """Return the currently authenticated user from cookie or Bearer JWT."""
    return AuthStatusResponse(authenticated=True, user_id=current_user.user_id)
