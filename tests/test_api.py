from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.core import executor

client = TestClient(create_app(Settings(
    _env_file=None, openai_api_key="", gemini_api_key="", anthropic_api_key="")))


def body(model="fake/echo", **extra):
    return {"model": model, "messages": [{"role": "user", "content": "hi"}], **extra}


def test_chat():
    r = client.post("/v1/chat/completions", json=body())
    assert r.json()["choices"][0]["message"]["content"] == "Echo: hi"


def test_stream():
    r = client.post("/v1/chat/completions", json=body(stream=True))
    assert r.text.endswith("data: [DONE]\n\n")


def test_provider_error():
    r = client.post("/v1/chat/completions", json=body("fake/error"))
    assert r.status_code == 502


def test_invalid_body():
    assert client.post("/v1/chat/completions", json={}).status_code == 422