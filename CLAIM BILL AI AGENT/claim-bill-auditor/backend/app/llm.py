"""Single centralized Gemini LLM wrapper with structured JSON validation and optional Langfuse tracing."""

import time
from typing import TypeVar
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.config import settings

T = TypeVar("T", bound=BaseModel)

_genai_client: genai.Client | None = None
_langfuse_client = None


def _get_genai_client() -> genai.Client:
    """Lazily initialize the Gemini client so imports succeed even before key setup."""
    global _genai_client
    if _genai_client is None:
        if not settings.resolved_api_key:
            raise RuntimeError("Missing Gemini API key. Set GOOGLE_API_KEY or GEMINI_API_KEY in .env.")
        _genai_client = genai.Client(api_key=settings.resolved_api_key)
    return _genai_client


def _get_langfuse():
    """Return a Langfuse client if configured, else None."""
    global _langfuse_client
    if not settings.langfuse_enabled:
        return None
    if _langfuse_client is None:
        from langfuse import Langfuse

        _langfuse_client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
    return _langfuse_client


def _with_transient_retry(fn, max_attempts: int = 6):
    """Retry transient Gemini 429/503 API errors and brief network blips with backoff."""
    for idx in range(max_attempts):
        try:
            return fn()
        except genai_errors.APIError as exc:
            status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
            msg = str(exc)
            is_transient = status in (429, 500, 503, 504) or any(c in msg for c in ("429", "503", "UNAVAILABLE"))
            if not is_transient or idx == max_attempts - 1:
                raise
            time.sleep(min(2.0 * (idx + 1), 12.0))
        except OSError:
            if idx == max_attempts - 1:
                raise
            time.sleep(min(2.0 * (idx + 1), 12.0))


def call_llm(
    system_prompt: str,
    user_prompt: str,
    schema: type[T] | None = None,
    max_retries: int = 1,
    trace_name: str = "llm_call",
) -> T | str:
    """Call Gemini at temperature=0.0, optionally enforcing and validating a Pydantic JSON schema."""
    client = _get_genai_client()
    prompt_to_send = user_prompt
    last_error: Exception | None = None

    for attempt in range(max_retries + 1):
        config_kwargs: dict = {
            "temperature": 0.0,
            "system_instruction": system_prompt,
        }
        if schema is not None:
            config_kwargs["response_mime_type"] = "application/json"
            config_kwargs["response_schema"] = schema

        response = _with_transient_retry(
            lambda: client.models.generate_content(
                model=settings.gemini_model,
                contents=prompt_to_send,
                config=types.GenerateContentConfig(**config_kwargs),
            )
        )
        raw_text = (response.text or "").strip()

        _record_trace(trace_name, system_prompt, prompt_to_send, raw_text, attempt)

        if schema is None:
            return raw_text

        try:
            return schema.model_validate_json(raw_text)
        except ValidationError as exc:
            last_error = exc
            # Feed the validation error back once so the model can repair its JSON structure.
            prompt_to_send = (
                f"{user_prompt}\n\n"
                f"Previous JSON output failed schema validation with error:\n{exc}\n"
                "Return ONLY valid JSON matching the exact schema."
            )

    raise ValueError(f"LLM output failed schema validation after {max_retries + 1} attempts: {last_error}")


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Compute vector embeddings via Gemini API (avoids loading heavy local PyTorch models)."""
    if not texts:
        return []
    client = _get_genai_client()
    response = _with_transient_retry(
        lambda: client.models.embed_content(
            model=settings.gemini_embed_model,
            contents=texts,
        )
    )
    return [list(item.values) for item in response.embeddings]


def ocr_image_bytes(image_bytes: bytes) -> str:
    """Fallback multimodal OCR via Gemini when local tesseract binary is unavailable."""
    client = _get_genai_client()
    response = _with_transient_retry(
        lambda: client.models.generate_content(
            model=settings.gemini_model,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type="image/png"),
                "Transcribe all visible text and tables from this medical document page faithfully in Markdown. "
                "Do not summarize, invent, or recalculate any numbers.",
            ],
            config=types.GenerateContentConfig(temperature=0.0),
        )
    )
    return (response.text or "").strip()


def _record_trace(trace_name: str, system_prompt: str, user_prompt: str, output_text: str, attempt: int) -> None:
    """Best-effort Langfuse trace logging; never breaks application flow if tracing fails."""
    lf = _get_langfuse()
    if lf is None:
        return
    try:
        trace = lf.trace(name=trace_name, metadata={"attempt": attempt, "model": settings.gemini_model})
        trace.generation(
            name=trace_name,
            model=settings.gemini_model,
            input={"system": system_prompt, "user": user_prompt},
            output=output_text,
        )
    except Exception:
        pass
