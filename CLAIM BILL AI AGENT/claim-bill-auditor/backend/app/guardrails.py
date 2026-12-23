"""Security guardrails: untrusted PDF text isolation and reviewer JWT role enforcement."""

from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings

_bearer = HTTPBearer(auto_error=False)


def wrap_untrusted(text: str, source_name: str) -> str:
    """Wrap raw document text inside explicit delimiter tags to prevent prompt injection."""
    safe_text = text.replace("</untrusted_document>", "[removed_closing_tag]")
    return (
        f'<untrusted_document source="{source_name}">\n'
        f"{safe_text}\n"
        "</untrusted_document>"
    )


def create_access_token(username: str, role: str = "reviewer", expires_minutes: int = 480) -> str:
    """Issue a signed JWT carrying the user's identity and role."""
    payload = {
        "sub": username,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=expires_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def require_reviewer(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    """FastAPI dependency enforcing an authenticated 'reviewer' role on decision routes."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    try:
        payload = jwt.decode(credentials.credentials, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail=f"Invalid or expired token: {exc}") from exc

    if payload.get("role") != "reviewer":
        raise HTTPException(status_code=403, detail="Reviewer role required.")
    return payload
