import json
import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.core.security import AuthenticatedUser, get_current_user
from app.core.supabase import supabase
from app.rag.engine import RagEngine
from app.schemas.chat import ChatRequest, ChatResponse, CitationResponse

router = APIRouter(tags=["chat"])
rag_engine = RagEngine()
logger = logging.getLogger(__name__)


async def get_or_create_conversation(
    user: AuthenticatedUser,
    conversation_id: str | None,
) -> tuple[dict[str, Any], bool]:
    if conversation_id:
        try:
            conversation_id = str(UUID(conversation_id))
        except (ValueError, AttributeError) as exc:
            raise HTTPException(status_code=404, detail="Conversation not found") from exc
        conversations = await supabase.select(
            "conversations",
            user.access_token,
            {
                "select": "id,title,created_at,updated_at",
                "id": f"eq.{conversation_id}",
                "owner_id": f"eq.{user.id}",
                "limit": "1",
            },
        )
        if not conversations:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return conversations[0], False

    created = await supabase.insert(
        "conversations",
        user.access_token,
        {"owner_id": str(user.id), "title": "New conversation"},
    )
    if not created:
        raise HTTPException(status_code=502, detail="Supabase did not create the conversation")
    return created[0], True


async def create_message(
    user: AuthenticatedUser,
    conversation_id: str,
    role: str,
    content: str,
) -> dict[str, Any]:
    messages = await supabase.insert(
        "messages",
        user.access_token,
        {
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
        },
    )
    if not messages:
        raise HTTPException(status_code=502, detail="Supabase did not save the message")
    return messages[0]


async def save_citations(
    user: AuthenticatedUser,
    message_id: str,
    citations: list[dict[str, Any]],
) -> None:
    if not citations:
        return
    await supabase.insert(
        "citations",
        user.access_token,
        [
            {
                "message_id": message_id,
                "document_id": citation["document_id"],
                "document_name": citation["document_name"],
                "chunk_id": citation["chunk_id"],
                "page_number": citation["page_number"],
                "excerpt": citation["excerpt"],
                "confidence": citation["confidence"],
            }
            for citation in citations
        ],
    )


def _validate_document_ids(document_ids: list[str]) -> None:
    try:
        for document_id in document_ids:
            UUID(document_id)
    except (ValueError, AttributeError) as exc:
        raise HTTPException(status_code=404, detail="Document not found") from exc


@router.post("/api/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    _validate_document_ids(payload.document_ids)
    conversation, is_new = await get_or_create_conversation(user, payload.conversation_id)
    await create_message(user, conversation["id"], "user", payload.message)
    answer, citations = await rag_engine.answer(user, payload.message, payload.document_ids)
    assistant_message = await create_message(user, conversation["id"], "assistant", answer)
    await save_citations(user, assistant_message["id"], citations)
    if is_new:
        await supabase.update(
            "conversations",
            user.access_token,
            {"id": f"eq.{conversation['id']}", "owner_id": f"eq.{user.id}"},
            {"title": payload.message[:120]},
        )
    return ChatResponse(
        conversation_id=str(conversation["id"]),
        message_id=str(assistant_message["id"]),
        answer=answer,
        citations=[CitationResponse(**citation) for citation in citations],
    )


@router.post("/api/chat/stream")
async def chat_stream(
    payload: ChatRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    _validate_document_ids(payload.document_ids)
    conversation, is_new = await get_or_create_conversation(user, payload.conversation_id)
    await create_message(user, conversation["id"], "user", payload.message)
    citations, tokens = await rag_engine.stream_answer(
        user,
        payload.message,
        payload.document_ids,
    )

    async def events():
        yield f"event: start\ndata: {json.dumps({'conversation_id': str(conversation['id'])})}\n\n"
        for citation in citations:
            yield f"event: citation\ndata: {json.dumps(citation)}\n\n"
        answer_parts: list[str] = []
        try:
            async for token in tokens:
                answer_parts.append(token)
                yield f"event: token\ndata: {json.dumps(token)}\n\n"
            answer = "".join(answer_parts) or "I could not generate an answer. Please try again."
            if not answer_parts:
                yield f"event: token\ndata: {json.dumps(answer)}\n\n"
            assistant_message = await create_message(
                user,
                conversation["id"],
                "assistant",
                answer,
            )
            await save_citations(user, assistant_message["id"], citations)
            if is_new:
                await supabase.update(
                    "conversations",
                    user.access_token,
                    {"id": f"eq.{conversation['id']}", "owner_id": f"eq.{user.id}"},
                    {"title": payload.message[:120]},
                )
            yield (
                "event: done\ndata: "
                f"{json.dumps({'conversation_id': str(conversation['id']), 'message_id': str(assistant_message['id'])})}\n\n"
            )
        except Exception:
            logger.exception("Streaming chat answer failed")
            yield (
                "event: error\ndata: "
                f"{json.dumps({'message': 'The local AI model could not complete the answer. Check that Ollama is running and its models are installed.'})}\n\n"
            )

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/api/conversations")
async def conversations(user: AuthenticatedUser = Depends(get_current_user)):
    items = await supabase.select(
        "conversations",
        user.access_token,
        {
            "select": "id,title,created_at,updated_at",
            "owner_id": f"eq.{user.id}",
            "order": "updated_at.desc",
        },
    )
    return items


@router.get("/api/conversations/{conversation_id}")
async def conversation_detail(
    conversation_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
):
    conversation, _ = await get_or_create_conversation(user, conversation_id)
    messages = await supabase.select(
        "messages",
        user.access_token,
        {
            "select": "id,role,content,created_at",
            "conversation_id": f"eq.{conversation['id']}",
            "order": "created_at.asc",
        },
    )
    message_ids = [str(message["id"]) for message in messages]
    citations: list[dict[str, Any]] = []
    if message_ids:
        citations = await supabase.select(
            "citations",
            user.access_token,
            {
                "select": "message_id,document_id,document_name,chunk_id,page_number,excerpt,confidence",
                "message_id": f"in.({','.join(message_ids)})",
            },
        )
    citations_by_message: dict[str, list[dict[str, Any]]] = {
        message_id: [] for message_id in message_ids
    }
    for citation in citations:
        citations_by_message[str(citation["message_id"])].append(citation)
    return {
        "id": str(conversation["id"]),
        "title": conversation["title"],
        "messages": [
            {
                **message,
                "citations": citations_by_message.get(str(message["id"]), []),
            }
            for message in messages
        ],
    }


@router.delete("/api/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
):
    conversation, _ = await get_or_create_conversation(user, conversation_id)
    await supabase.delete(
        "conversations",
        user.access_token,
        {"id": f"eq.{conversation['id']}", "owner_id": f"eq.{user.id}"},
    )
