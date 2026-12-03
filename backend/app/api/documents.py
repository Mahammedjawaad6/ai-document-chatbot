import asyncio
import hashlib
import logging
import tempfile
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status

from app.core.config import get_settings
from app.core.security import AuthenticatedUser, get_current_user
from app.core.supabase import SupabaseError, supabase, supabase_http_exception
from app.document_processing.extractor import chunk_pages, extract_document
from app.schemas.documents import DocumentResponse, DocumentUploadResponse

router = APIRouter(prefix="/api/documents", tags=["documents"])
settings = get_settings()
logger = logging.getLogger(__name__)
ALLOWED_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
DOCUMENT_FIELDS = "id,name,mime_type,file_size,status,page_count,error_message,file_hash,storage_key,created_at"


def response(document: dict) -> DocumentResponse:
    return DocumentResponse(
        id=str(document["id"]),
        name=document["name"],
        mime_type=document["mime_type"],
        file_size=document["file_size"],
        status=document["status"],
        page_count=document["page_count"],
        error_message=document.get("error_message"),
    )


def _document_filter(document_id: str, user: AuthenticatedUser) -> dict[str, str]:
    return {"id": f"eq.{document_id}", "owner_id": f"eq.{user.id}"}


async def process_document(
    document: dict,
    user: AuthenticatedUser,
    content: bytes,
) -> None:
    document_id = str(document["id"])
    try:
        await supabase.update(
            "documents",
            user.access_token,
            _document_filter(document_id, user),
            {"status": "processing", "error_message": None},
        )
        suffix = Path(document["name"]).suffix.lower()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / f"{document_id}{suffix}"
            await asyncio.to_thread(path.write_bytes, content)
            pages = await asyncio.to_thread(extract_document, path, document["mime_type"])
        chunks = await asyncio.to_thread(
            chunk_pages,
            pages,
            settings.chunk_size,
            settings.chunk_overlap,
        )
        if chunks:
            rows = [
                {
                    "document_id": document_id,
                    "chunk_index": chunk["chunk_index"],
                    "content": chunk["content"],
                    "page_number": chunk["page_number"],
                    "token_count": chunk["token_count"],
                }
                for chunk in chunks
            ]
            for start in range(0, len(rows), 100):
                await supabase.insert("document_chunks", user.access_token, rows[start:start + 100])
        await supabase.update(
            "documents",
            user.access_token,
            _document_filter(document_id, user),
            {
                "status": "ready",
                "page_count": max((page.page_number for page in pages), default=0),
                "error_message": None,
            },
        )
    except Exception as exc:
        logger.exception("Document processing failed for %s", document_id)
        await supabase.update(
            "documents",
            user.access_token,
            _document_filter(document_id, user),
            {"status": "failed", "error_message": str(exc)[:2000]},
        )
        raise


async def _get_document(document_id: str, user: AuthenticatedUser) -> dict:
    try:
        document_uuid = str(UUID(document_id))
    except (ValueError, AttributeError) as exc:
        raise HTTPException(status_code=404, detail="Document not found") from exc
    documents = await supabase.select(
        "documents",
        user.access_token,
        {
            "select": DOCUMENT_FIELDS,
            **_document_filter(document_uuid, user),
            "limit": "1",
        },
    )
    if not documents:
        raise HTTPException(status_code=404, detail="Document not found")
    return documents[0]


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(get_current_user),
):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_TYPES:
        raise HTTPException(status_code=422, detail="Unsupported file format")
    content = await file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds upload size limit")
    if suffix == ".pdf" and not content.startswith(b"%PDF"):
        raise HTTPException(status_code=422, detail="Invalid PDF file")
    if suffix in {".docx", ".xlsx", ".pptx"} and not content.startswith(b"PK"):
        raise HTTPException(status_code=422, detail="Invalid Office document")

    file_hash = hashlib.sha256(content).hexdigest()
    try:
        duplicates = await supabase.select(
            "documents",
            user.access_token,
            {
                "select": DOCUMENT_FIELDS,
                "owner_id": f"eq.{user.id}",
                "file_hash": f"eq.{file_hash}",
                "limit": "1",
            },
        )
        if duplicates:
            duplicate = duplicates[0]
            return DocumentUploadResponse(
                document=response(duplicate),
                processing_job_id=str(duplicate["id"]),
            )

        document_id = str(uuid4())
        storage_key = f"{user.id}/{document_id}{suffix}"
        inserted = await supabase.insert(
            "documents",
            user.access_token,
            {
                "id": document_id,
                "owner_id": str(user.id),
                "name": file.filename or f"document{suffix}",
                "mime_type": ALLOWED_TYPES[suffix],
                "file_size": len(content),
                "file_hash": file_hash,
                "storage_key": storage_key,
                "status": "uploaded",
            },
        )
        if not inserted:
            raise HTTPException(status_code=502, detail="Supabase did not create the document record")
        document = inserted[0]
        try:
            await supabase.upload_object(
                user.access_token,
                storage_key,
                content,
                ALLOWED_TYPES[suffix],
            )
        except SupabaseError as exc:
            await supabase.update(
                "documents",
                user.access_token,
                _document_filter(document_id, user),
                {"status": "failed", "error_message": str(exc)[:2000]},
            )
            raise supabase_http_exception(exc) from exc
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise supabase_http_exception(exc) from exc

    background_tasks.add_task(process_document, document, user, content)
    return DocumentUploadResponse(
        document=response(document),
        processing_job_id=document_id,
    )


@router.get("", response_model=list[DocumentResponse])
async def list_documents(user: AuthenticatedUser = Depends(get_current_user)):
    documents = await supabase.select(
        "documents",
        user.access_token,
        {
            "select": DOCUMENT_FIELDS,
            "owner_id": f"eq.{user.id}",
            "order": "created_at.desc",
        },
    )
    return [response(document) for document in documents]


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
):
    return response(await _get_document(document_id, user))


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
):
    document = await _get_document(document_id, user)
    await supabase.delete_object(user.access_token, document["storage_key"])
    await supabase.delete(
        "documents",
        user.access_token,
        _document_filter(str(document["id"]), user),
    )


@router.get("/{document_id}/status", response_model=DocumentResponse)
async def document_status(
    document_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
):
    return response(await _get_document(document_id, user))
