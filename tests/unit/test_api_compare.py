"""`/api/compare` and `/api/matchup` -- the Comparison Lab (Phase 11 requirement 16)."""


def test_compare_basic(api_client):
    r = api_client.post("/api/compare", json={"players": ["Virat Kohli", "RG Sharma"], "role": "batting", "depth": "analysis"})
    assert r.status_code == 200
    body = r.json()
    assert "V Kohli" in body["story"]["conclusion"]
    assert body["story"]["weighted_score"] is None
    assert "player_comparison" in body["visualizations"]


def test_compare_deep_dive_adds_season_trend(api_client):
    r = api_client.post("/api/compare", json={"players": ["Virat Kohli", "RG Sharma"], "role": "batting", "depth": "deep_dive"})
    body = r.json()
    assert "season_trend" in body["visualizations"]


def test_compare_with_weights(api_client):
    r = api_client.post(
        "/api/compare",
        json={"players": ["Virat Kohli", "RG Sharma"], "role": "batting", "weights": {"runs": 0.5, "strike_rate": 0.5}},
    )
    assert r.status_code == 200
    ws = r.json()["story"]["weighted_score"]
    assert ws is not None
    assert set(ws["scores"].keys()) == {"V Kohli", "RG Sharma"}
    assert ws["normalization_note"]


def test_compare_invalid_weights_rejected(api_client):
    r = api_client.post(
        "/api/compare",
        json={"players": ["Virat Kohli", "RG Sharma"], "role": "batting", "weights": {"runs": 0.2, "strike_rate": 0.2}},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"


def test_compare_unresolvable_player(api_client):
    r = api_client.post("/api/compare", json={"players": ["Virat Kohli", "Zzznotarealplayer"], "role": "batting"})
    assert r.status_code == 422
    assert r.json()["code"] == "unsupported"


def test_compare_ambiguous_player(api_client):
    r = api_client.post("/api/compare", json={"players": ["Kohli", "RG Sharma"], "role": "batting"})
    assert r.status_code == 409
    body = r.json()
    assert body["code"] == "ambiguous"
    names = [c["display_name"] for c in body["candidates"]]
    assert "V Kohli" in names and "T Kohli" in names


def test_compare_requires_exactly_two_players(api_client):
    r = api_client.post("/api/compare", json={"players": ["Virat Kohli"], "role": "batting"})
    assert r.status_code == 422


def test_compare_phase_scoped(api_client):
    r = api_client.post("/api/compare", json={"players": ["MS Dhoni", "KA Pollard"], "role": "batting", "phase": "death"})
    assert r.status_code == 200
    dims = {d["dimension"] for d in r.json()["story"]["dimension_results"]}
    assert "runs" in dims


def test_matchup(api_client):
    r = api_client.post("/api/matchup", json={"batter": "Virat Kohli", "bowler": "JJ Bumrah"})
    assert r.status_code == 200
    body = r.json()
    assert body["story"]["story_type"] == "matchup_story"
    assert "matchup" in body["visualizations"]
