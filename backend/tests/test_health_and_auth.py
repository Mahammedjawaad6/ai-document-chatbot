from copy import deepcopy
from datetime import datetime, timezone
from io import BytesIO
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from jose import jwt

from app.api import chat as chat_api
from app.core import security
from app.core.config import get_settings
from app.core.security import AuthenticatedUser, get_current_user
from app.core.supabase import supabase
from app.main import app
from app.rag.engine import RagEngine, bm25_scores


class FakeSupabase:
    def __init__(self):
        self.tables = {
            "documents": [],
            "document_chunks": [],
            "conversations": [],
            "messages": [],
            "citations": [],
            "feedback": [],
        }
        self.storage = {}

    async def auth(self, path, payload):
        user = {
            "id": str(uuid4()),
            "email": payload.get("email", "test@example.com"),
            "user_metadata": {"full_name": payload.get("data", {}).get("full_name", "Test User")},
        }
        return {
            "access_token": "access-token",
            "refresh_token": "refresh-token",
            "user": user,
        }

    async def select(self, table, access_token, params):
        rows = [deepcopy(row) for row in self.tables[table]]
        for key, expression in params.items():
            if key in {"select", "order", "limit"}:
                continue
            if expression.startswith("eq."):
                expected = expression[3:]
                rows = [row for row in rows if str(row.get(key)) == expected]
            elif expression.startswith("in.("):
                expected = expression[4:-1].split(",")
                rows = [row for row in rows if str(row.get(key)) in expected]
        if "limit" in params:
            rows = rows[:int(params["limit"])]
        return rows

    async def insert(self, table, access_token, payload):
        values = payload if isinstance(payload, list) else [payload]
        inserted = []
        for value in values:
            row = deepcopy(value)
            row.setdefault("id", str(uuid4()))
            row.setdefault("created_at", datetime.now(timezone.utc).isoformat())
            if table == "documents":
                row.setdefault("page_count", 0)
                row.setdefault("error_message", None)
            if table == "conversations":
                row.setdefault("title", "New conversation")
                row.setdefault("updated_at", row["created_at"])
            self.tables[table].append(row)
            inserted.append(deepcopy(row))
        return inserted

    async def update(self, table, access_token, filters, payload):
        updated = []
        for row in self.tables[table]:
            if all(str(row.get(key)) == expression[3:] for key, expression in filters.items()):
                row.update(deepcopy(payload))
                updated.append(deepcopy(row))
        return updated

    async def delete(self, table, access_token, filters):
        self.tables[table] = [
            row for row in self.tables[table]
            if not all(str(row.get(key)) == expression[3:] for key, expression in filters.items())
        ]

    async def upload_object(self, access_token, object_key, content, content_type):
        self.storage[object_key] = content

    async def delete_object(self, access_token, object_key):
        self.storage.pop(object_key, None)


def test_rag_engine_uses_configured_llm_api_key(monkeypatch):
    monkeypatch.setattr("app.rag.engine.settings.llm_api_key", "test-provider-key")

    engine = RagEngine()

    assert engine.client.api_key == "test-provider-key"


@pytest.fixture
def fake_supabase(monkeypatch):
    fake = FakeSupabase()
    monkeypatch.setattr(supabase, "auth", fake.auth)
    monkeypatch.setattr(supabase, "select", fake.select)
    monkeypatch.setattr(supabase, "insert", fake.insert)
    monkeypatch.setattr(supabase, "update", fake.update)
    monkeypatch.setattr(supabase, "delete", fake.delete)
    monkeypatch.setattr(supabase, "upload_object", fake.upload_object)
    monkeypatch.setattr(supabase, "delete_object", fake.delete_object)
    user = AuthenticatedUser(
        id=uuid4(),
        email="test@example.com",
        full_name="Test User",
        role="user",
        access_token="test-access-token",
    )
    app.dependency_overrides[get_current_user] = lambda: user
    yield fake, user
    app.dependency_overrides.clear()


def _base64url_integer(value: int) -> str:
    import base64

    raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


@pytest.mark.asyncio
async def test_supabase_access_token_is_verified_with_jwks(monkeypatch):
    private_key = ec.generate_private_key(ec.SECP256R1())
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_numbers = private_key.public_key().public_numbers()
    monkeypatch.setattr(
        security,
        "_jwks_cache",
        {
            "keys": [{
                "kty": "EC",
                "crv": "P-256",
                "kid": "test-key",
                "alg": "ES256",
                "use": "sig",
                "x": _base64url_integer(public_numbers.x),
                "y": _base64url_integer(public_numbers.y),
            }],
        },
    )
    monkeypatch.setattr(security, "_jwks_cache_time", time.monotonic())
    user_id = uuid4()
    settings = get_settings()
    token = jwt.encode(
        {
            "sub": str(user_id),
            "aud": "authenticated",
            "role": "authenticated",
            "iss": f"{settings.supabase_url.rstrip('/')}/auth/v1",
            "exp": int(time.time()) + 60,
            "email": "jwt@example.com",
            "user_metadata": {"full_name": "JWT User"},
        },
        private_pem,
        algorithm="ES256",
        headers={"kid": "test-key"},
    )

    user = await security.get_current_user(
        security.HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    )
    assert user.id == user_id
    assert user.email == "jwt@example.com"
    assert user.full_name == "JWT User"
    assert user.access_token == token

    invalid_token = jwt.encode(
        {
            "sub": str(user_id),
            "aud": "authenticated",
            "role": "anon",
            "iss": f"{settings.supabase_url.rstrip('/')}/auth/v1",
            "exp": int(time.time()) + 60,
        },
        private_pem,
        algorithm="ES256",
        headers={"kid": "test-key"},
    )
    with pytest.raises(HTTPException) as error:
        await security.get_current_user(
            security.HTTPAuthorizationCredentials(
                scheme="Bearer",
                credentials=invalid_token,
            )
        )
    assert error.value.status_code == 401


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
async def test_register_login_me_and_malformed_document_id(fake_supabase):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        registered = await client.post("/api/auth/register", json={
            "email": "test@example.com",
            "password": "Password123!",
            "full_name": "Test User",
        })
        assert registered.status_code == 201
        assert registered.json()["access_token"] == "access-token"

        login = await client.post("/api/auth/login", json={
            "email": "test@example.com",
            "password": "Password123!",
        })
        assert login.status_code == 200

        me = await client.get(
            "/api/auth/me",
            headers={"Authorization": "Bearer test-access-token"},
        )
        assert me.status_code == 200
        assert me.json()["email"] == "test@example.com"

        malformed = await client.get(
            "/api/documents/not-a-uuid",
            headers={"Authorization": "Bearer test-access-token"},
        )
        assert malformed.status_code == 404


@pytest.mark.asyncio
async def test_upload_status_chat_and_delete(fake_supabase, monkeypatch):
    fake, _ = fake_supabase

    async def answer(user, query, document_ids=None):
        return "The revenue target is $1.2 million.", []

    monkeypatch.setattr(chat_api.rag_engine, "answer", answer)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        headers = {"Authorization": "Bearer test-access-token"}
        upload = await client.post(
            "/api/documents/upload",
            headers=headers,
            files={"file": ("smoke.txt", BytesIO(b"The revenue target is $1.2 million."), "text/plain")},
        )
        assert upload.status_code == 202
        document_id = upload.json()["document"]["id"]
        assert len(fake.storage) == 1

        status_response = await client.get(
            f"/api/documents/{document_id}/status",
            headers=headers,
        )
        assert status_response.status_code == 200
        assert status_response.json()["status"] == "ready"
        assert len(fake.tables["document_chunks"]) == 1
        assert "embedding_json" not in fake.tables["document_chunks"][0]

        chat = await client.post(
            "/api/chat",
            headers=headers,
            json={"message": "What is the revenue target?", "document_ids": [document_id]},
        )
        assert chat.status_code == 200
        assert chat.json()["answer"] == "The revenue target is $1.2 million."

        deleted = await client.delete(f"/api/documents/{document_id}", headers=headers)
        assert deleted.status_code == 204
        assert fake.storage == {}


@pytest.mark.asyncio
async def test_rag_engine_streams_ollama_deltas(monkeypatch, fake_supabase):
    _, user = fake_supabase
    engine = RagEngine()
    document_id = str(uuid4())
    chunk_id = str(uuid4())

    async def retrieve(user, query, document_ids=None):
        return [
            (
                {
                    "id": chunk_id,
                    "document_id": document_id,
                    "content": "Revenue target is $1.2 million.",
                    "page_number": 1,
                },
                {"id": document_id, "name": "report.pdf"},
                0.8,
            )
        ]

    async def fake_openai_stream():
        yield SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content="The revenue "))]
        )
        yield SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content="target is $1.2 million."))]
        )

    class FakeCompletions:
        async def create(self, **kwargs):
            assert kwargs["model"] == get_settings().ollama_chat_model
            assert kwargs["stream"] is True
            return fake_openai_stream()

    monkeypatch.setattr(engine, "retrieve", retrieve)
    engine.client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))

    citations, tokens = await engine.stream_answer(user, "What is the revenue target?")
    streamed_answer = "".join([token async for token in tokens])

    assert streamed_answer == "The revenue target is $1.2 million."
    assert citations[0]["document_name"] == "report.pdf"


def test_bm25_prefers_rare_relevant_terms_and_ignores_stop_words():
    documents = [
        "The quarterly revenue target is twelve million dollars.",
        "Quarterly operations and regional planning notes.",
        "A general company update with no financial measures.",
    ]

    scores = bm25_scores("What is the quarterly revenue target?", documents)

    assert scores[0] > scores[1] > scores[2]
    assert bm25_scores("the and is", documents) == [0.0, 0.0, 0.0]


@pytest.mark.asyncio
async def test_retrieval_uses_bm25_without_embedding_vectors(fake_supabase):
    fake, user = fake_supabase
    document_id = str(uuid4())
    fake.tables["documents"] = [{
        "id": document_id,
        "owner_id": str(user.id),
        "name": "report.txt",
        "status": "ready",
    }]
    fake.tables["document_chunks"] = [
        {
            "id": str(uuid4()),
            "document_id": document_id,
            "content": "Quarterly revenue target is twelve million dollars.",
        },
        {
            "id": str(uuid4()),
            "document_id": document_id,
            "content": "Regional office operations schedule for next quarter.",
        },
    ]
    engine = RagEngine()

    ranked = await engine.retrieve(user, "What is the quarterly revenue target?")

    assert ranked[0][0]["content"].startswith("Quarterly revenue target")
    assert ranked[0][2] == 1.0


@pytest.mark.asyncio
async def test_chat_stream_forwards_tokens_and_persists_answer(fake_supabase, monkeypatch):
    fake, _ = fake_supabase

    async def tokens():
        yield "The revenue "
        yield "target is $1.2 million."

    async def stream_answer(user, query, document_ids=None):
        return [], tokens()

    monkeypatch.setattr(chat_api.rag_engine, "stream_answer", stream_answer)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/chat/stream",
            headers={"Authorization": "Bearer test-access-token"},
            json={"message": "What is the revenue target?"},
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"
    assert 'data: "The revenue "' in response.text
    assert 'data: "target is $1.2 million."' in response.text
    assert "event: done" in response.text
    assert any(
        message["role"] == "assistant"
        and message["content"] == "The revenue target is $1.2 million."
        for message in fake.tables["messages"]
    )
