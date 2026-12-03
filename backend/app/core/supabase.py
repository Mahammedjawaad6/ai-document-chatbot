from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx
from fastapi import HTTPException

from app.core.config import get_settings


class SupabaseError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def supabase_http_exception(error: SupabaseError) -> HTTPException:
    if error.status_code >= 500:
        return HTTPException(status_code=503, detail="Supabase service is unavailable")
    return HTTPException(status_code=error.status_code, detail=error.detail)


class SupabaseClient:
    def __init__(self) -> None:
        settings = get_settings()
        self.url = settings.supabase_url.rstrip("/")
        self.publishable_key = settings.supabase_publishable_key
        self.storage_bucket = settings.supabase_storage_bucket

    def ensure_configured(self) -> None:
        if not self.url or not self.publishable_key:
            raise SupabaseError(503, "Supabase is not configured")

    async def request(
        self,
        method: str,
        path: str,
        *,
        access_token: str | None = None,
        params: dict[str, str] | None = None,
        payload: Any = None,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        self.ensure_configured()
        request_headers = {"apikey": self.publishable_key}
        if access_token:
            request_headers["Authorization"] = f"Bearer {access_token}"
        if payload is not None:
            request_headers["Content-Type"] = "application/json"
        request_headers.update(headers or {})
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.request(
                    method,
                    f"{self.url}{path}",
                    params=params,
                    json=payload,
                    content=content,
                    headers=request_headers,
                )
        except httpx.RequestError as exc:
            raise SupabaseError(503, "Supabase service is unavailable") from exc

        if not response.is_success:
            try:
                error = response.json()
            except ValueError:
                error = {}
            if not isinstance(error, dict):
                error = {}
            detail = (
                error.get("msg")
                or error.get("message")
                or error.get("error_description")
                or "Supabase request failed"
            )
            raise SupabaseError(response.status_code, str(detail))
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise SupabaseError(502, "Supabase returned an invalid response") from exc

    async def auth(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        result = await self.request("POST", path, payload=payload)
        if not isinstance(result, dict):
            raise SupabaseError(502, "Supabase returned an invalid authentication response")
        return result

    async def select(
        self,
        table: str,
        access_token: str,
        params: dict[str, str],
    ) -> list[dict[str, Any]]:
        result = await self.request(
            "GET",
            f"/rest/v1/{table}",
            access_token=access_token,
            params=params,
        )
        if not isinstance(result, list):
            raise SupabaseError(502, "Supabase returned an invalid data response")
        return result

    async def insert(
        self,
        table: str,
        access_token: str,
        payload: dict[str, Any] | list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        result = await self.request(
            "POST",
            f"/rest/v1/{table}",
            access_token=access_token,
            payload=payload,
            headers={"Prefer": "return=representation"},
        )
        if not isinstance(result, list):
            raise SupabaseError(502, "Supabase returned an invalid insert response")
        return result

    async def update(
        self,
        table: str,
        access_token: str,
        filters: dict[str, str],
        payload: dict[str, Any],
    ) -> list[dict[str, Any]]:
        result = await self.request(
            "PATCH",
            f"/rest/v1/{table}",
            access_token=access_token,
            params=filters,
            payload=payload,
            headers={"Prefer": "return=representation"},
        )
        if not isinstance(result, list):
            raise SupabaseError(502, "Supabase returned an invalid update response")
        return result

    async def delete(
        self,
        table: str,
        access_token: str,
        filters: dict[str, str],
    ) -> None:
        await self.request(
            "DELETE",
            f"/rest/v1/{table}",
            access_token=access_token,
            params=filters,
            headers={"Prefer": "return=minimal"},
        )

    async def upload_object(
        self,
        access_token: str,
        object_key: str,
        content: bytes,
        content_type: str,
    ) -> None:
        bucket = quote(self.storage_bucket, safe="")
        key = quote(object_key, safe="/")
        await self.request(
            "POST",
            f"/storage/v1/object/{bucket}/{key}",
            access_token=access_token,
            content=content,
            headers={"Content-Type": content_type, "x-upsert": "false"},
        )

    async def delete_object(self, access_token: str, object_key: str) -> None:
        bucket = quote(self.storage_bucket, safe="")
        await self.request(
            "DELETE",
            f"/storage/v1/object/{bucket}",
            access_token=access_token,
            payload={"prefixes": [object_key]},
        )


supabase = SupabaseClient()
