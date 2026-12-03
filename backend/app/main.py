from contextlib import asynccontextmanager
import logging
import uuid
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.core.config import get_settings
from app.core.supabase import SupabaseError, supabase_http_exception
from app.api.auth import router as auth_router
from app.api.documents import router as documents_router
from app.api.chat import router as chat_router
from app.api.ai import router as ai_router
from app.api.feedback import router as feedback_router

settings = get_settings()
logger = logging.getLogger("ai_document_chatbot")


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(documents_router)
app.include_router(chat_router)
app.include_router(ai_router)
app.include_router(feedback_router)


@app.middleware("http")
async def request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(Exception)
async def safe_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled request failure", exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred", "request_id": request.headers.get("X-Request-ID")},
    )


@app.exception_handler(SupabaseError)
async def supabase_exception_handler(request: Request, exc: SupabaseError):
    error = supabase_http_exception(exc)
    if error.status_code >= 500:
        logger.error("Supabase request failed: %s", exc.detail)
    return JSONResponse(
        status_code=error.status_code,
        content={"detail": error.detail, "request_id": request.headers.get("X-Request-ID")},
    )


@app.get("/api/health")
async def health():
    return {"status": "ok", "app": settings.app_name}
