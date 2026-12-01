import pytest
from uuid import uuid4
from io import BytesIO
from httpx import ASGITransport, AsyncClient
from app.main import app


@pytest.mark.asyncio
async def test_health():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_registration_requires_valid_credentials():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/auth/register", json={
            "email": "invalid",
            "password": "short",
            "full_name": "",
        })
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_register_login_me_and_malformed_document_id():
    email = f"route-check-{uuid4()}@example.com"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        registered = await client.post("/api/auth/register", json={
            "email": email,
            "password": "Password123!",
            "full_name": "Route Check",
        })
        assert registered.status_code == 201
        token = registered.json()["access_token"]
        login = await client.post("/api/auth/login", json={
            "email": email,
            "password": "Password123!",
        })
        assert login.status_code == 200
        me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        malformed = await client.get(
            "/api/documents/not-a-uuid",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert malformed.status_code == 404


@pytest.mark.asyncio
async def test_upload_status_chat_and_delete():
    email = f"document-check-{uuid4()}@example.com"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        registered = await client.post("/api/auth/register", json={
            "email": email,
            "password": "Password123!",
            "full_name": "Document Check",
        })
        assert registered.status_code == 201
        token = registered.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        upload = await client.post(
            "/api/documents/upload",
            headers=headers,
            files={"file": ("smoke.txt", BytesIO(b"The revenue target is $1.2 million."), "text/plain")},
        )
        assert upload.status_code == 202
        document_id = upload.json()["document"]["id"]
        status_response = await client.get(f"/api/documents/{document_id}/status", headers=headers)
        assert status_response.status_code == 200
        assert status_response.json()["status"] in {"uploaded", "processing", "ready", "failed"}
        chat = await client.post(
            "/api/chat",
            headers=headers,
            json={"message": "What is the revenue target?", "document_ids": [document_id]},
        )
        assert chat.status_code == 200
        assert chat.json()["conversation_id"]
        deleted = await client.delete(f"/api/documents/{document_id}", headers=headers)
        assert deleted.status_code == 204
