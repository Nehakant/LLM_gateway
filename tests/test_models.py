from tests.test_api import body, client


def test_lists_only_configured_models():
    ids = [m["id"] for m in client.get("/v1/models").json()["data"]]
    assert "fake/echo" in ids
    assert all(i.startswith("fake/") for i in ids)


def test_unknown_model():
    r = client.post("/v1/chat/completions", json=body("fake/nope"))
    assert r.status_code == 400
