"""FastAPI application entry point for ClaimPilot."""

from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db import check_db_connection, init_db
from app.routes import claims, policies


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Ensure database tables exist when the API starts."""
    init_db()
    yield


app = FastAPI(
    title="ClaimPilot API",
    description="Neuro-symbolic AI insurance claim review backend.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.allowed_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(policies.router)
app.include_router(claims.router)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Verify API, database connectivity, and key configuration."""
    try:
        check_db_connection()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database connection failed: {exc}") from exc

    return {
        "status": "ok",
        "database": "connected",
        "model": settings.gemini_model,
        "api_key_configured": str(bool(settings.resolved_api_key)).lower(),
    }
