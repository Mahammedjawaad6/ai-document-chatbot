from pydantic import BaseModel, Field
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_session
from app.core.security import get_current_user
from app.models.entities import Feedback, Message, User

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


class FeedbackRequest(BaseModel):
    message_id: str
    rating: str = Field(pattern="^(positive|negative)$")
    comment: str | None = Field(default=None, max_length=2000)


@router.post("")
async def feedback(
    payload: FeedbackRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    try:
        message_uuid = UUID(payload.message_id)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=404, detail="Message not found")
    message = await session.scalar(
        select(Message)
        .join(Message.conversation)
        .where(
            Message.id == message_uuid,
            Message.conversation.has(owner_id=user.id),
        )
    )
    if message is None:
        raise HTTPException(status_code=404, detail="Message not found")
    existing = await session.scalar(
        select(Feedback).where(
            Feedback.message_id == message.id,
            Feedback.user_id == user.id,
        )
    )
    if existing:
        existing.rating = payload.rating
        existing.comment = payload.comment
    else:
        session.add(Feedback(
            message_id=message.id,
            user_id=user.id,
            rating=payload.rating,
            comment=payload.comment,
        ))
    await session.commit()
    return {"id": str(message.id), "status": "recorded"}
