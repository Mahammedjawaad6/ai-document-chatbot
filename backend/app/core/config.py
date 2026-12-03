from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env", PROJECT_DIR / ".env"),
        extra="ignore",
    )

    app_name: str = "AI Document Chatbot"
    app_env: str = "development"
    secret_key: str = "change-this-development-secret"
    jwt_access_token_expire_minutes: int = 30
    jwt_refresh_token_expires_days: int = 7
    database_url: str = "sqlite+aiosqlite:///./chatbot.db"
    redis_url: str = "redis://localhost:6379/0"
    frontend_url: str = "http://localhost:3000"
    supabase_url: str = "https://wchugcppgupuaauxacth.supabase.co"
    supabase_publishable_key: str = "sb_publishable_5vnSVBcG0f0PItGPSylSyg_FgVnXt8L"
    supabase_jwks_url: str = "https://wchugcppgupuaauxacth.supabase.co/auth/v1/.well-known/jwks.json"
    supabase_storage_bucket: str = "documents"
    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_chat_model: str = "qwen2.5:3b"
    llm_api_key: str = "ollama"
    max_upload_mb: int = 25
    chunk_size: int = 900
    chunk_overlap: int = 150
    top_k: int = 8
    storage_dir: str = "./storage"

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+asyncpg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+asyncpg://", 1)
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
