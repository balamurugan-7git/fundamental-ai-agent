"""FastAPI application entry point for ClaimPilot."""

import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.config import BACKEND_DIR, settings
from app.db import SessionLocal, check_db_connection, init_db
from app.models import PolicyRecord
from app.rag.ingest import POLICY_CONFIG_DIR, ingest_policy
from app.routes import claims, policies

_DEFAULT_POLICIES = (
    ("POL-CARESHIELD-2026", "CareShield Silver Health Policy", "CareShield_Silver_Policy.pdf"),
    ("POL-MEDIGUARD-2026", "MediGuard Gold Health Plan", "MediGuard_Gold_Policy.pdf"),
)


def _seed_default_policies_if_empty() -> None:
    """Auto-index bundled sample policies on fresh cloud deploys (e.g., Render ephemeral disk)."""
    if os.getenv("PYTEST_CURRENT_TEST") or not settings.resolved_api_key:
        return
    with SessionLocal() as db:
        if db.query(PolicyRecord).count() > 0:
            return
        policies_dir = BACKEND_DIR / "data" / "raw" / "policies"
        for policy_id, policy_name, filename in _DEFAULT_POLICIES:
            pdf_path = policies_dir / filename
            if pdf_path.is_file():
                yaml_exists = (POLICY_CONFIG_DIR / f"{policy_id}.yaml").is_file()
                try:
                    ingest_policy(
                        pdf_path,
                        policy_id=policy_id,
                        policy_name=policy_name,
                        db=db,
                        bootstrap_yaml=not yaml_exists,
                    )
                except Exception:
                    pass


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Ensure database tables and sample policies exist when the API starts."""
    init_db()
    _seed_default_policies_if_empty()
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
    allow_origin_regex=r"^https://.*\.vercel\.app$",
    allow_credentials=False,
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
