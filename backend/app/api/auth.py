from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.security import AuthenticatedUser, get_current_user
from app.core.supabase import SupabaseError, supabase
from app.schemas.auth import LoginRequest, RefreshRequest, RegisterRequest, TokenResponse, UserResponse

router = APIRouter(prefix="/api/auth", tags=["authentication"])


def _session_response(data: dict[str, Any]) -> TokenResponse:
    user = data.get("user")
    access_token = data.get("access_token")
    refresh_token = data.get("refresh_token")
    if (
        not isinstance(user, dict)
        or not isinstance(user.get("id"), str)
        or not isinstance(access_token, str)
        or not isinstance(refresh_token, str)
    ):
        raise HTTPException(status_code=502, detail="Supabase returned an invalid authentication response")
    metadata = user.get("user_metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserResponse(
            id=str(user["id"]),
            email=str(user.get("email") or ""),
            full_name=str(metadata.get("full_name") or metadata.get("name") or ""),
            role="user",
        ),
    )


def user_response(user: AuthenticatedUser) -> UserResponse:
    return UserResponse(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        role=user.role,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest):
    try:
        data = await supabase.auth(
            "/auth/v1/signup",
            {
                "email": payload.email.lower(),
                "password": payload.password,
                "data": {"full_name": payload.full_name},
            },
        )
    except SupabaseError as exc:
        detail = exc.detail.lower()
        if "already registered" in detail or "already exists" in detail:
            raise HTTPException(status_code=409, detail="An account with this email already exists") from exc
        if exc.status_code == 503:
            raise HTTPException(status_code=503, detail=exc.detail) from exc
        raise HTTPException(status_code=400, detail="Registration failed") from exc

    if not data.get("access_token") or not data.get("refresh_token"):
        raise HTTPException(
            status_code=202,
            detail="Your account was created. Confirm your email, then sign in.",
        )
    return _session_response(data)


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest):
    try:
        data = await supabase.auth(
            "/auth/v1/token?grant_type=password",
            {"email": payload.email.lower(), "password": payload.password},
        )
    except SupabaseError as exc:
        if exc.status_code == 503:
            raise HTTPException(status_code=503, detail=exc.detail) from exc
        raise HTTPException(status_code=401, detail="Invalid email or password") from exc
    return _session_response(data)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(payload: RefreshRequest):
    try:
        data = await supabase.auth(
            "/auth/v1/token?grant_type=refresh_token",
            {"refresh_token": payload.refresh_token},
        )
    except SupabaseError as exc:
        if exc.status_code == 503:
            raise HTTPException(status_code=503, detail=exc.detail) from exc
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token") from exc
    return _session_response(data)


@router.post("/logout")
async def logout(user: AuthenticatedUser = Depends(get_current_user)):
    await supabase.request(
        "POST",
        "/auth/v1/logout",
        access_token=user.access_token,
    )
    return {"status": "signed_out"}


@router.get("/me", response_model=UserResponse)
async def me(user: AuthenticatedUser = Depends(get_current_user)):
    return user_response(user)
