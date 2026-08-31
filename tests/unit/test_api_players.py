"""`/api/players/*`."""


def test_search_returns_candidates(api_client):
    r = api_client.get("/api/players/search", params={"q": "Kohli"})
    assert r.status_code == 200
    names = [c["display_name"] for c in r.json()]
    assert "V Kohli" in names and "T Kohli" in names


def test_search_short_query_returns_422(api_client):
    r = api_client.get("/api/players/search", params={"q": ""})
    assert r.status_code == 422


def test_profile_batter(api_client):
    r = api_client.get("/api/players/ba607b88")
    assert r.status_code == 200
    body = r.json()
    assert body["display_name"] == "V Kohli"
    assert body["career_batting"]["runs"] == 9336
    assert "powerplay" in body["phase_batting"]
    assert "season_trend" in body["visualizations"]


def test_profile_unknown_player_returns_404(api_client):
    r = api_client.get("/api/players/does-not-exist")
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"


def test_career_story(api_client):
    r = api_client.get("/api/players/ba607b88/story", params={"role": "batting", "depth": "analysis"})
    assert r.status_code == 200
    body = r.json()
    assert body["story"]["story_type"] == "player_career"
    assert body["story"]["claims"]
    assert body["story"]["evidence"]
