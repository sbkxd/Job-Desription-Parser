"""Authentication dependencies package."""

from app.api.dependencies.auth import AuthenticatedUser, get_current_user

__all__ = ["AuthenticatedUser", "get_current_user"]
