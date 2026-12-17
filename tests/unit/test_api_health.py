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
    # raw codes, translatable by season_labels: the first IPL season reads as 2008, not 2007
    assert body["season_labels"].get(body["season_min"], body["season_min"]) == "2008"
    assert body["data_source"]


def test_openapi_schema_available(api_client):
    r = api_client.get("/openapi.json")
    assert r.status_code == 200
    schema = r.json()
    assert "/api/ask" in schema["paths"]
    assert "/api/compare" in schema["paths"]


def test_meta_season_labels_come_from_when_matches_were_played(api_client):
    """No single rule on the raw string is right for all three: 2007/08 was played in
    2008, 2009/10 in 2010, but 2020/21 in 2020."""
    labels = api_client.get("/api/meta").json()["season_labels"]
    assert labels["2007/08"] == "2008" and labels["2009/10"] == "2010" and labels["2020/21"] == "2020"
    assert labels["2016"] == "2016"
    assert len(set(labels.values())) == len(labels)  # one-to-one


def test_meta_team_and_venue_labels_come_from_the_dataset(api_client):
    """Result rows carry ids (`kings_xi_punjab`, `m_chinnaswamy_stadium`); the client
    shows them by the names the dataset records, never a name guessed from the id."""
    meta = api_client.get("/api/meta").json()
    assert meta["team_labels"]["royal_challengers_bangalore"] == "Royal Challengers Bangalore"
    assert meta["team_labels"]["kings_xi_punjab"] == "Kings XI Punjab"
    assert meta["venue_labels"]["punjab_cricket_association_is_bindra_stadium"] == "Punjab Cricket Association IS Bindra Stadium"
    assert len(meta["team_labels"]) == 19 and len(meta["venue_labels"]) == 41
