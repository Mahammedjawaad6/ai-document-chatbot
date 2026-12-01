import json
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_session
from app.core.security import get_current_user
from app.models.entities import Conversation, Message, MessageRole, Citation, User
from app.rag.engine import RagEngine
from app.schemas.chat import ChatRequest, ChatResponse, CitationResponse

router = APIRouter(tags=["chat"])
rag_engine = RagEngine()


async def get_or_create_conversation(
    session: AsyncSession,
    user: User,
    conversation_id: str | None,
) -> Conversation:
    if conversation_id:
        try:
            conversation = await session.get(Conversation, UUID(conversation_id))
        except (ValueError, AttributeError):
            raise HTTPException(status_code=404, detail="Conversation not found")
        if conversation is None or conversation.owner_id != user.id:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return conversation
    conversation = Conversation(owner_id=user.id)
    session.add(conversation)
    await session.flush()
    return conversation


@router.post("/api/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    conversation = await get_or_create_conversation(session, user, payload.conversation_id)
    session.add(Message(conversation_id=conversation.id, role=MessageRole.USER, content=payload.message))
    answer, citations = await rag_engine.answer(session, user, payload.message, payload.document_ids)
    assistant_message = Message(conversation_id=conversation.id, role=MessageRole.ASSISTANT, content=answer)
    session.add(assistant_message)
    await session.flush()
    for citation in citations:
        session.add(Citation(
            message_id=assistant_message.id,
            document_id=UUID(citation["document_id"]),
            chunk_id=UUID(citation["chunk_id"]),
            page_number=citation["page_number"],
            excerpt=citation["excerpt"],
            confidence=citation["confidence"],
        ))
    if len((await session.scalars(select(Message).where(Message.conversation_id == conversation.id))).all()) <= 2:
        conversation.title = payload.message[:120]
    await session.commit()
    return ChatResponse(
        conversation_id=str(conversation.id),
        message_id=str(assistant_message.id),
        answer=answer,
        citations=[CitationResponse(**citation) for citation in citations],
    )


@router.post("/api/chat/stream")
async def chat_stream(payload: ChatRequest, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    conversation = await get_or_create_conversation(session, user, payload.conversation_id)
    session.add(Message(conversation_id=conversation.id, role=MessageRole.USER, content=payload.message))
    answer, citations = await rag_engine.answer(session, user, payload.message, payload.document_ids)

    async def events():
        yield f"event: start\ndata: {json.dumps({'conversation_id': str(conversation.id)})}\n\n"
        for citation in citations:
            yield f"event: citation\ndata: {json.dumps(citation)}\n\n"
        for word in answer.split():
            yield f"event: token\ndata: {json.dumps(word + ' ')}\n\n"
        assistant_message = Message(conversation_id=conversation.id, role=MessageRole.ASSISTANT, content=answer)
        session.add(assistant_message)
        await session.flush()
        for citation in citations:
            session.add(Citation(
                message_id=assistant_message.id,
                document_id=UUID(citation["document_id"]),
                chunk_id=UUID(citation["chunk_id"]),
                page_number=citation["page_number"],
                excerpt=citation["excerpt"],
                confidence=citation["confidence"],
            ))
        await session.commit()
        if len((await session.scalars(select(Message).where(Message.conversation_id == conversation.id))).all()) <= 2:
            conversation.title = payload.message[:120]
            await session.commit()
        yield f"event: done\ndata: {json.dumps({'conversation_id': str(conversation.id), 'message_id': str(assistant_message.id)})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@router.get("/api/conversations")
async def conversations(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    items = (await session.execute(
        select(Conversation).where(Conversation.owner_id == user.id).order_by(Conversation.updated_at.desc())
    )).scalars().all()
    return [{"id": str(item.id), "title": item.title, "created_at": item.created_at, "updated_at": item.updated_at} for item in items]


@router.get("/api/conversations/{conversation_id}")
async def conversation_detail(conversation_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    try:
        conversation = await session.get(Conversation, UUID(conversation_id))
    except (ValueError, AttributeError):
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conversation is None or conversation.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    messages = (await session.execute(
        select(Message).where(Message.conversation_id == conversation.id).order_by(Message.created_at)
    )).scalars().all()
    message_ids = [message.id for message in messages]
    citations_by_message: dict[UUID, list[dict]] = {message_id: [] for message_id in message_ids}
    if message_ids:
        citations = (await session.execute(
            select(Citation).where(Citation.message_id.in_(message_ids))
        )).scalars().all()
        for citation in citations:
            citations_by_message[citation.message_id].append({
                "document_id": str(citation.document_id),
                "chunk_id": str(citation.chunk_id),
                "page_number": citation.page_number,
                "excerpt": citation.excerpt,
                "confidence": citation.confidence,
            })
    return {
        "id": str(conversation.id),
        "title": conversation.title,
        "messages": [
            {
                "id": str(message.id),
                "role": message.role.value,
                "content": message.content,
                "created_at": message.created_at,
                "citations": citations_by_message.get(message.id, []),
            }
            for message in messages
        ],
    }


@router.delete("/api/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    try:
        conversation = await session.get(Conversation, UUID(conversation_id))
    except (ValueError, AttributeError):
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conversation is None or conversation.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await session.delete(conversation)
    await session.commit()
