"""Phase 0 smoke tests verifying FastAPI health, SQLite connection, and LLM wrapper validation."""

from types import SimpleNamespace
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.main import app
from app import llm


class _PingSchema(BaseModel):
    status: str
    item_count: int


def test_health_endpoint():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"


def test_call_llm_retries_and_validates_schema(monkeypatch):
    responses = iter([
        SimpleNamespace(text="{bad json"),
        SimpleNamespace(text='{"status": "ready", "item_count": 3}'),
    ])

    class _FakeModels:
        def generate_content(self, **kwargs):
            return next(responses)

    fake_client = SimpleNamespace(models=_FakeModels())
    monkeypatch.setattr(llm, "_get_genai_client", lambda: fake_client)

    result = llm.call_llm("Return JSON", "Ping", schema=_PingSchema, max_retries=1)
    assert isinstance(result, _PingSchema)
    assert result.status == "ready"
    assert result.item_count == 3
