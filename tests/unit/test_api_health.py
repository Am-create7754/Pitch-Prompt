"""`/api/health` and `/api/meta`."""


def test_health(api_client):
    r = api_client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_meta(api_client):
    r = api_client.get("/api/meta")
    assert r.status_code == 200
    body = r.json()
    assert body["match_count"] > 0
    assert body["delivery_count"] > 0
    assert body["player_count"] > 0
    assert body["season_min"] is not None
    assert body["data_source"]


def test_openapi_schema_available(api_client):
    r = api_client.get("/openapi.json")
    assert r.status_code == 200
    schema = r.json()
    assert "/api/ask" in schema["paths"]
    assert "/api/compare" in schema["paths"]
