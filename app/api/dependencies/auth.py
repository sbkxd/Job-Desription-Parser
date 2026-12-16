"""Cryptographic JWT authentication dependency for Landr."""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Set

import jwt
from fastapi import Cookie, Header, HTTPException, status

from app.config.environment import AppEnv
from app.config.settings import get_settings


@dataclass(frozen=True)
class AuthenticatedUser:
    """Represents the verified authenticated caller and granted permissions."""

    user_id: str
    permissions: Set[str] = field(default_factory=set)


def _decode_jwt(token: str) -> str:
    settings = get_settings()
    if not settings.JWT_SECRET_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="JWT authentication is not configured (JWT_SECRET_KEY missing).",
        )

    options: Dict[str, Any] = {"require": ["exp", "sub"]}
    decode_kwargs: Dict[str, Any] = {
        "algorithms": [settings.JWT_ALGORITHM],
        "options": options,
    }
    if settings.JWT_ISSUER:
        decode_kwargs["issuer"] = settings.JWT_ISSUER
    if settings.JWT_AUDIENCE:
        decode_kwargs["audience"] = settings.JWT_AUDIENCE

    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, **decode_kwargs)
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid authentication token: {exc}",
        ) from exc

    sub = payload.get("sub")
    if not sub or not isinstance(sub, str) or not sub.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing valid 'sub' claim.",
        )
    return sub.strip()


async def get_current_user(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    x_user_id: Optional[str] = Header(default=None, alias="X-User-Id"),
    landr_session: Optional[str] = Cookie(default=None),
) -> AuthenticatedUser:
    """Verify caller identity via cryptographic JWT Bearer token.

    Client-supplied X-User-Id is NEVER trusted unless BOTH:
      1. APP_ENV == AppEnv.LOCAL
      2. ALLOW_DEV_AUTH_BYPASS is explicitly True
    """
    settings = get_settings()
    user_id: Optional[str] = None

    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Empty Bearer token.",
            )
        user_id = _decode_jwt(token)
    elif landr_session:
        user_id = _decode_jwt(landr_session)
    elif (
        x_user_id
        and x_user_id.strip()
        and settings.ALLOW_DEV_AUTH_BYPASS
        and settings.APP_ENV == AppEnv.LOCAL
    ):
        user_id = x_user_id.strip()

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid Bearer JWT.",
        )

    return AuthenticatedUser(
        user_id=user_id,
        permissions={
            "orchestration:run",
            "approvals:respond",
            "applications:read",
            "applications:write",
            "applications:export",
        },
    )
