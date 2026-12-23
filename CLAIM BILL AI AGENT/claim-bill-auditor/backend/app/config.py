"""Application configuration loaded from environment variables."""

from pathlib import Path
from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
WORKSPACE_DIR = PROJECT_DIR.parent.parent

# Load local .env first, falling back to project/workspace root .env without overwriting.
for env_path in (BACKEND_DIR / ".env", PROJECT_DIR / ".env", WORKSPACE_DIR / ".env"):
    if env_path.exists():
        load_dotenv(env_path, override=False)


class Settings(BaseSettings):
    """Typed application settings validated at startup."""

    google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")
    gemini_embed_model: str = Field(default="gemini-embedding-001", alias="GEMINI_EMBED_MODEL")

    database_url: str = Field(
        default=f"sqlite:///{(BACKEND_DIR / 'data' / 'processed' / 'claimpilot.db').as_posix()}",
        alias="DATABASE_URL",
    )
    chroma_dir: str = Field(
        default=str(BACKEND_DIR / "data" / "processed" / "chroma_db"),
        alias="CHROMA_DIR",
    )

    langfuse_public_key: str = Field(default="", alias="LANGFUSE_PUBLIC_KEY")
    langfuse_secret_key: str = Field(default="", alias="LANGFUSE_SECRET_KEY")
    langfuse_host: str = Field(default="https://cloud.langfuse.com", alias="LANGFUSE_HOST")

    jwt_secret: str = Field(default="dev-only-jwt-secret-change-in-production-32bytes", alias="JWT_SECRET")
    max_upload_mb: int = Field(default=10, alias="MAX_UPLOAD_MB")
    allowed_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173", alias="ALLOWED_ORIGINS")

    @property
    def resolved_api_key(self) -> str:
        """Return whichever Gemini key name is configured."""
        return self.gemini_api_key or self.google_api_key

    @property
    def langfuse_enabled(self) -> bool:
        """True only when both Langfuse keys are provided."""
        return bool(self.langfuse_public_key and self.langfuse_secret_key)


settings = Settings()
