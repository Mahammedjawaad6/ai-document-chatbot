import time
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwk, jwt
import httpx

from app.core.config import get_settings

settings = get_settings()
bearer_scheme = HTTPBearer(auto_error=False)
_jwks_cache: dict[str, Any] | None = None
_jwks_cache_time = 0.0


@dataclass(frozen=True)
class AuthenticatedUser:
    id: UUID
    email: str
    full_name: str
    role: str
    access_token: str = field(repr=False)


async def _get_jwks(force_refresh: bool = False) -> dict[str, Any]:
    global _jwks_cache, _jwks_cache_time
    if _jwks_cache is not None and not force_refresh and time.monotonic() - _jwks_cache_time < 300:
        return _jwks_cache
    if not settings.supabase_jwks_url:
        raise HTTPException(status_code=503, detail="Supabase JWKS URL is not configured")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(settings.supabase_jwks_url)
            response.raise_for_status()
            result = response.json()
    except (httpx.RequestError, httpx.HTTPStatusError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Unable to validate Supabase access token") from exc
    if not isinstance(result, dict) or not isinstance(result.get("keys"), list):
        raise HTTPException(status_code=503, detail="Supabase returned an invalid JWKS response")
    _jwks_cache = result
    _jwks_cache_time = time.monotonic()
    return result


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    token = credentials.credentials
    try:
        header = jwt.get_unverified_header(token)
        key_id = header.get("kid")
        algorithm = header.get("alg")
        if not isinstance(key_id, str) or algorithm not in {"ES256", "RS256"}:
            raise JWTError()
        jwks = await _get_jwks()
        signing_key = next(
            (key for key in jwks["keys"] if key.get("kid") == key_id),
            None,
        )
        if signing_key is None:
            jwks = await _get_jwks(force_refresh=True)
            signing_key = next(
                (key for key in jwks["keys"] if key.get("kid") == key_id),
                None,
            )
        if signing_key is None:
            raise JWTError()
        issuer = f"{settings.supabase_url.rstrip('/')}/auth/v1"
        payload = jwt.decode(
            token,
            jwk.construct(signing_key, algorithm),
            algorithms=[algorithm],
            audience="authenticated",
            issuer=issuer,
        )
        if payload.get("role") != "authenticated":
            raise JWTError()
        user_id = UUID(payload["sub"])
    except (JWTError, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired access token")

    metadata = payload.get("user_metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    return AuthenticatedUser(
        id=user_id,
        email=str(payload.get("email") or ""),
        full_name=str(metadata.get("full_name") or metadata.get("name") or ""),
        role="user",
        access_token=token,
    )
