"""Phase 18 API: `/api/matchcentre/*` against the real all-format dataset (skipped when it
isn't built), plus the not-built path."""

import pytest
from fastapi.testclient import TestClient

from ipl_intelligence.api.app import app
from ipl_intelligence.matchcentre.build import current_db
from ipl_intelligence.matchcentre.db import WorldDatabase

needs_world = pytest.mark.skipif(not current_db().exists(), reason="All-format dataset not built.")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("IPL_SEARCH_WARMUP", "0")
    with TestClient(app) as c:
        yield c


@needs_world
def test_feed_coverage_and_match(client):
    feed = client.get("/api/matchcentre/feed", params={"days": 5, "format": "T20"}).json()
    assert feed["total_matches"] > 0 and set(feed["formats"]) == {"T20"}
    m = feed["days"][0]["matches"][0]
    assert m["result"] and m["innings"] and isinstance(m["tags"], list)
    cov = client.get("/api/matchcentre/coverage").json()
    assert {f["format"] for f in cov["formats"]} == {"Test", "ODI", "T20"} and cov["total_matches"] > 9000
    r = client.get(f"/api/matchcentre/matches/{m['match_id']}", headers={"accept-encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip"
    body = r.json()
    assert body["header"]["match_id"] == m["match_id"] and body["timeline"] and body["innings"]
    assert body["players"] and body["venue"]


@needs_world
def test_errors(client):
    r = client.get("/api/matchcentre/matches/999999999")
    assert r.status_code == 404 and r.json()["code"] == "not_found"
    assert client.get("/api/matchcentre/matches/abc..def").status_code == 422
    assert client.get("/api/matchcentre/feed", params={"days": 0}).status_code == 422
    assert client.get("/api/matchcentre/feed", params={"format": "T10"}).status_code == 422


def test_not_built_is_a_clean_503(client, tmp_path):
    client.app.state.world_db = WorldDatabase(tmp_path)
    r = client.get("/api/matchcentre/feed")
    assert r.status_code == 503 and r.json()["code"] == "data_not_ready"


@needs_world
def test_coverage_reports_the_last_sync(client):
    if not (client.app.state.world_db.out_root / "sync_status.json").exists():
        pytest.skip("no sync has run on this machine yet")
    cov = client.get("/api/matchcentre/coverage").json()
    assert cov["sync"]["last_checked"] and isinstance(cov["sync"]["ok"], bool)
    assert cov["sync"]["newest_published"] <= cov["latest_date"] or cov["sync"]["added"] >= 0
