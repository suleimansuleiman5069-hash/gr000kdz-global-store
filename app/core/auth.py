from dataclasses import dataclass
from typing import Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError

from app.core.config import settings

_bearer = HTTPBearer(auto_error=False)
_ALLOWED_ROLES = {"customer", "supplier", "operator", "auditor", "admin"}
_DEVELOPMENT_KEY = "development-only-key-change-before-deployment"


@dataclass(frozen=True)
class Principal:
    subject: str
    role: str


def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if settings.jwt_signing_key == _DEVELOPMENT_KEY or len(settings.jwt_signing_key) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured with a deployment secret",
        )
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.jwt_signing_key,
            algorithms=["HS256"],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": ["exp", "sub", "role", "iss", "aud"]},
        )
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    subject = claims.get("sub")
    role = claims.get("role")
    if not isinstance(subject, str) or not subject or not isinstance(role, str) or role not in _ALLOWED_ROLES:
        raise HTTPException(status_code=401, detail="Invalid access-token claims")
    return Principal(subject=subject, role=role)


def require_roles(*allowed: str) -> Callable:
    if not allowed or not set(allowed).issubset(_ALLOWED_ROLES):
        raise ValueError("require_roles must use supported roles")

    def dependency(principal: Principal = Depends(get_current_principal)) -> Principal:
        if principal.role not in allowed:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return principal

    return dependency
