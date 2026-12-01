from pydantic import BaseModel


class DocumentResponse(BaseModel):
    id: str
    name: str
    mime_type: str
    file_size: int
    status: str
    page_count: int
    error_message: str | None = None


class DocumentUploadResponse(BaseModel):
    document: DocumentResponse
    processing_job_id: str
