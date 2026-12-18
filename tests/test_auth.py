from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class FakeSession:
    def __init__(self, row):
        self.row = row

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, stmt):
        return SimpleNamespace(first=lambda: self.row)


def make_client(row):
    app = create_app(Settings(_env_file=None))
    app.state.sessionmaker = lambda: FakeSession(row)  # pretend the database is configured
    return TestClient(app)


BODY = {"model": "fake/echo", "messages": [{"role": "user", "content": "hi"}]}


def test_missing_key_is_401():
    assert make_client(None).post("/v1/chat/completions", json=BODY).status_code == 401


def test_unknown_key_is_401():
    r = make_client(None).post("/v1/chat/completions", json=BODY,
                               headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


def test_valid_key_is_accepted():
    client = make_client(SimpleNamespace(id=1, user_id=2, monthly_limit_usd=None))
    r = client.post("/v1/chat/completions", json=BODY, headers={"Authorization": "Bearer ok"})
    assert r.status_code == 200
