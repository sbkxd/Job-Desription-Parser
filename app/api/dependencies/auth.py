"""Authentication dependency for Landr orchestration endpoints."""

from dataclasses import dataclass, field
from typing import Optional, Set

from fastapi import Header, HTTPException, status


@dataclass(frozen=True)
class AuthenticatedUser:
    """Represents the authenticated caller and granted permissions."""

    user_id: str
    permissions: Set[str] = field(default_factory=set)


async def get_current_user(
    x_user_id: Optional[str] = Header(default=None, alias="X-User-Id"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> AuthenticatedUser:
    """Resolve authenticated user identity from request headers.

    Supports Bearer tokens (subject extracted after prefix) or X-User-Id header.
    Rejects unauthenticated requests with HTTP 401.
    """
    user_id: Optional[str] = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token:
            user_id = token
    elif x_user_id and x_user_id.strip():
        user_id = x_user_id.strip()

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide X-User-Id or Bearer token.",
        )

    return AuthenticatedUser(
        user_id=user_id,
        permissions={"orchestration:run", "approvals:respond"},
    )
