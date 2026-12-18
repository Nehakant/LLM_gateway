from tests.test_api import body, client


def test_fallback_end_to_end():
    r = client.post("/v1/chat/completions", json=body("fake/error-backup"))
    assert r.status_code == 200
    assert r.json()["model"] == "fake/echo"


def test_fallback_when_streaming():
    r = client.post("/v1/chat/completions", json=body("fake/error-backup", stream=True))
    assert r.status_code == 200 and r.text.endswith("data: [DONE]\n\n")