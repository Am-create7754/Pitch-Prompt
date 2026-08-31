"""`/api/leaderboards`."""


def test_leaderboard_basic(api_client):
    r = api_client.get("/api/leaderboards", params={"metric": "runs", "role": "batting"})
    assert r.status_code == 200
    body = r.json()
    assert "qualified under" in body["story"]["conclusion"]
    assert "leaderboard" in body["visualizations"]


def test_leaderboard_death_economy(api_client):
    r = api_client.get("/api/leaderboards", params={"metric": "economy", "role": "bowling", "phase": "death"})
    assert r.status_code == 200
    assert r.json()["story"]["evidence"]


def test_leaderboard_unmet_qualification_is_honest(api_client):
    r = api_client.get("/api/leaderboards", params={"metric": "strike_rate", "role": "batting", "season": "1999"})
    assert r.status_code == 200
    body = r.json()
    assert body["story"]["evidence"] == []
    assert "No player meets" in body["story"]["conclusion"]


def test_leaderboard_limit_validated(api_client):
    r = api_client.get("/api/leaderboards", params={"metric": "runs", "role": "batting", "limit": 500})
    assert r.status_code == 422
