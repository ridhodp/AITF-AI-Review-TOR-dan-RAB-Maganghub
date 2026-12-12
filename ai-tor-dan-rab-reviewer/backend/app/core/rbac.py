"""JWT authentication and role-based access control dependencies."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import TokenData, decode_token
from app.models.user import User, UserRole

_VALID_ROLE_VALUES = frozenset(role.value for role in UserRole)

_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Session = Depends(get_db),
) -> User:
    """Resolve an active user from a signed access token."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Autentikasi diperlukan",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized

    try:
        token_data: TokenData = decode_token(credentials.credentials, expected_type="access")
    except JWTError as exc:
        raise unauthorized from exc

    user = db.query(User).filter(User.id == token_data.user_id).first()
    if user is None or not user.is_active:
        raise unauthorized
    return user


def require_role(*roles: str) -> Callable:
    """Return a dependency allowing only the supplied user role values.

    Raises ValueError at definition time for unknown role names, so a typo such
    as ``require_role("rocn")`` fails at startup instead of denying everyone.
    """
    if not roles:
        raise ValueError("require_role membutuhkan minimal satu peran")
    unknown = set(roles) - _VALID_ROLE_VALUES
    if unknown:
        raise ValueError(f"Peran tidak dikenal di require_role: {sorted(unknown)}")
    allowed = frozenset(roles)

    def role_guard(user: User = Depends(get_current_user)) -> User:
        # A non-enum role means corrupt data or a code bug, not a permission
        # problem: fail loudly (500, logged) instead of masking it as a 403.
        if not isinstance(user.role, UserRole):
            raise TypeError(
                f"user.role bertipe {type(user.role).__name__}, seharusnya UserRole"
            )
        if user.role.value not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Akses ditolak: peran tidak memiliki izin",
            )
        return user

    return role_guard
