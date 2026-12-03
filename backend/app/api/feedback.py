from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.security import AuthenticatedUser, get_current_user
from app.core.supabase import supabase

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


class FeedbackRequest(BaseModel):
    message_id: str
    rating: str = Field(pattern="^(positive|negative)$")
    comment: str | None = Field(default=None, max_length=2000)


@router.post("")
async def feedback(
    payload: FeedbackRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        message_id = str(UUID(payload.message_id))
    except (ValueError, AttributeError) as exc:
        raise HTTPException(status_code=404, detail="Message not found") from exc

    messages = await supabase.select(
        "messages",
        user.access_token,
        {"select": "id", "id": f"eq.{message_id}", "limit": "1"},
    )
    if not messages:
        raise HTTPException(status_code=404, detail="Message not found")

    filters = {
        "message_id": f"eq.{message_id}",
        "user_id": f"eq.{user.id}",
    }
    existing = await supabase.select(
        "feedback",
        user.access_token,
        {"select": "id", **filters, "limit": "1"},
    )
    values = {"rating": payload.rating, "comment": payload.comment}
    if existing:
        await supabase.update(
            "feedback",
            user.access_token,
            {"id": f"eq.{existing[0]['id']}", "user_id": f"eq.{user.id}"},
            values,
        )
    else:
        await supabase.insert(
            "feedback",
            user.access_token,
            {"message_id": message_id, "user_id": str(user.id), **values},
        )
    return {"id": message_id, "status": "recorded"}
