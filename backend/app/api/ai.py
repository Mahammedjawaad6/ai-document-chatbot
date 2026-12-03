from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.security import AuthenticatedUser, get_current_user
from app.rag.engine import RagEngine

router = APIRouter(prefix="/api/ai", tags=["ai"])
rag_engine = RagEngine()


class DocumentActionRequest(BaseModel):
    document_ids: list[str] = Field(min_length=1)
    message: str = "Summarize the selected documents."


def validate_document_ids(document_ids: list[str]) -> None:
    try:
        [UUID(document_id) for document_id in document_ids]
    except (ValueError, AttributeError) as exc:
        raise HTTPException(status_code=404, detail="Document not found") from exc


@router.post("/summarize")
async def summarize(
    payload: DocumentActionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    validate_document_ids(payload.document_ids)
    answer, citations = await rag_engine.answer(
        user,
        "Summarize the main points, findings, and conclusions.",
        payload.document_ids,
    )
    return {"answer": answer, "citations": citations}


@router.post("/compare-documents")
async def compare(
    payload: DocumentActionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    validate_document_ids(payload.document_ids)
    answer, citations = await rag_engine.answer(
        user,
        "Compare the selected documents, identify similarities, differences, and conflicts.",
        payload.document_ids,
    )
    return {"answer": answer, "citations": citations}


@router.post("/search")
async def search(
    payload: DocumentActionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    validate_document_ids(payload.document_ids)
    answer, citations = await rag_engine.answer(
        user,
        payload.message,
        payload.document_ids,
    )
    return {"answer": answer, "citations": citations}
