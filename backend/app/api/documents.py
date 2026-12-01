import hashlib
import asyncio
from pathlib import Path
from uuid import UUID, uuid4
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, File, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import SessionLocal, get_session
from app.core.security import get_current_user
from app.core.config import get_settings
from app.document_processing.extractor import extract_document, chunk_pages
from app.embeddings.provider import OpenAIEmbeddingProvider
from app.models.entities import Document, DocumentChunk, DocumentStatus, User
from app.schemas.documents import DocumentResponse, DocumentUploadResponse
import json

router = APIRouter(prefix="/api/documents", tags=["documents"])
settings = get_settings()
ALLOWED_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def response(document: Document) -> DocumentResponse:
    return DocumentResponse(
        id=str(document.id),
        name=document.name,
        mime_type=document.mime_type,
        file_size=document.file_size,
        status=document.status.value,
        page_count=document.page_count,
        error_message=document.error_message,
    )


async def process_document(document_id: str) -> None:
    async with SessionLocal() as session:
        document = await session.get(Document, UUID(document_id))
        if document is None:
            return
        document.status = DocumentStatus.PROCESSING
        await session.commit()
        try:
            path = Path(document.storage_key)
            pages = extract_document(path, document.mime_type)
            chunks = chunk_pages(pages, settings.chunk_size, settings.chunk_overlap)
            provider = OpenAIEmbeddingProvider()
            embeddings = await provider.embed_many([chunk["content"] for chunk in chunks])
            for chunk, embedding in zip(chunks, embeddings):
                session.add(DocumentChunk(
                    document_id=document.id,
                    chunk_index=chunk["chunk_index"],
                    content=chunk["content"],
                    page_number=chunk["page_number"],
                    token_count=chunk["token_count"],
                    embedding_json=json.dumps(embedding),
                ))
            document.page_count = max((page.page_number for page in pages), default=0)
            document.status = DocumentStatus.READY
            await session.commit()
        except Exception as exc:
            document.status = DocumentStatus.FAILED
            document.error_message = str(exc)[:2000]
            await session.commit()


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported file format")
    content = await file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File exceeds upload size limit")
    if suffix == ".pdf" and not content.startswith(b"%PDF"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid PDF file")
    if suffix in {".docx", ".xlsx", ".pptx"} and not content.startswith(b"PK"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid Office document")
    file_hash = hashlib.sha256(content).hexdigest()
    duplicate = await session.scalar(
        select(Document).where(Document.owner_id == user.id, Document.file_hash == file_hash)
    )
    if duplicate:
        return DocumentUploadResponse(document=response(duplicate), processing_job_id=str(duplicate.id))

    storage = Path(settings.storage_dir)
    storage.mkdir(parents=True, exist_ok=True)
    storage_key = storage / f"{uuid4().hex}{suffix}"
    await asyncio.to_thread(storage_key.write_bytes, content)
    document = Document(
        owner_id=user.id,
        name=file.filename or storage_key.name,
        mime_type=ALLOWED_TYPES[suffix],
        file_size=len(content),
        file_hash=file_hash,
        storage_key=str(storage_key),
    )
    session.add(document)
    await session.commit()
    await session.refresh(document)
    background_tasks.add_task(process_document, str(document.id))
    return DocumentUploadResponse(document=response(document), processing_job_id=str(document.id))


@router.get("", response_model=list[DocumentResponse])
async def list_documents(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    documents = (await session.execute(
        select(Document).where(Document.owner_id == user.id).order_by(Document.created_at.desc())
    )).scalars().all()
    return [response(document) for document in documents]


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(document_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    try:
        document = await session.get(Document, UUID(document_id))
    except (ValueError, AttributeError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    if document is None or document.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return response(document)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    try:
        document = await session.get(Document, UUID(document_id))
    except (ValueError, AttributeError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    if document is None or document.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    Path(document.storage_key).unlink(missing_ok=True)
    await session.delete(document)
    await session.commit()


@router.get("/{document_id}/status", response_model=DocumentResponse)
async def document_status(document_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    try:
        document = await session.get(Document, UUID(document_id))
    except (ValueError, AttributeError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    if document is None or document.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return response(document)
