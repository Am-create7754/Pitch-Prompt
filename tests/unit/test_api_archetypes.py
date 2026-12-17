"""Phase 16 through the API, the natural-language parser and the AI tool."""

import pytest

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.nlu.model import ParseStatus
from ipl_intelligence.nlu.rules import parse

DHONI, BUMRAH, KOHLI = "4a8a2e3b", "462411b3", "ba607b88"


def test_weaknesses_endpoint(api_client):
    body = api_client.get(f"/api/players/{DHONI}/weaknesses").json()
    report = body["report"]
    assert report["role"] == "batting" and report["eligible"]  # his primary role
    assert "finisher" in report["archetype"]["archetype"]["name"].lower()
    weak = report["weaknesses"][0]
    assert weak["dimension_key"] == "middle_strike_rate" and weak["strength"] == "strong"
    spec = body["visualizations"]["phase_profile_batting"]
    assert spec["spec_type"] == "phase_profile" and len(spec["series"]) == 2


def test_weaknesses_endpoint_for_an_ineligible_role(api_client):
    body = api_client.get(f"/api/players/{BUMRAH}/weaknesses", params={"role": "batting"}).json()
    assert body["report"]["eligible"] is False and body["visualizations"] == {}


def test_similar_stronger_endpoint(api_client):
    body = api_client.get(f"/api/players/{DHONI}/similar-stronger").json()["search"]
    assert body["target_dimension_label"] == "Middle-overs strike rate" and body["candidates"][0]["display_name"] == "DA Miller"
    style = api_client.get(f"/api/players/{DHONI}/similar-stronger", params={"dimension": "six_share"}).json()["search"]
    assert style["candidates"] == [] and "better and worse direction" in style["note"]


def test_archetypes_endpoint(api_client):
    body = api_client.get("/api/archetypes", params={"role": "bowling"}).json()
    catalog = body["catalog"]
    assert catalog["role"] == "bowling" and 4 <= catalog["k"] <= 8 and len(catalog["archetypes"]) == catalog["k"]
    assert body["visualizations"]["archetype_factors_bowling"]["spec_type"] == "archetype_factors"
    assert api_client.get("/api/archetypes", params={"role": "fielding"}).status_code == 422


@pytest.mark.parametrize("question,mode,players,area,role", [
    ("Find players similar to V Kohli but stronger in his weakest area", "stronger", ["v kohli"], None, None),
    ("players similar to MS Dhoni but better in the middle overs", "stronger", ["ms dhoni"], "the middle overs", None),
    ("what are MS Dhoni's strengths and weaknesses", "weaknesses", ["ms dhoni"], None, None),
    ("weaknesses of JJ Bumrah", "weaknesses", ["jj bumrah"], None, None),
    ("where does RG Sharma struggle", "weaknesses", ["rg sharma"], None, None),
    ("what type of player is AB de Villiers", "weaknesses", ["ab de villiers"], None, None),
    ("bowling archetypes", "archetypes", [], None, "bowling"),
    ("player archetypes", "archetypes", [], None, None),
])
def test_phase16_questions_parse(api_connection, question, mode, players, area, role):
    parsed = parse(question, api_connection)
    assert parsed.status == ParseStatus.PARSED and parsed.matched_rule == "dna"
    r = parsed.dna_request
    assert (r.mode, r.players, r.area, r.role) == (mode, players, area, role)


def test_ask_routes_each_mode_to_its_view_payload(api_client):
    def ask(q):
        return api_client.post("/api/ask", json={"question": q, "ai_enabled": False}).json()

    weak = ask("what are MS Dhoni's strengths and weaknesses")
    assert weak["weakness_report"]["display_name"] == "MS Dhoni" and "phase_profile_batting" in weak["visualizations"]
    stronger = ask("Find players similar to MS Dhoni but stronger in his weakest area")
    assert stronger["stronger_search"]["candidates"][0]["display_name"] == "DA Miller"
    cats = ask("player archetypes")
    assert [c["role"] for c in cats["archetype_catalogs"]] == ["batting", "bowling"]
    unmapped = ask("players similar to MS Dhoni but better at pizza")
    assert "doesn't match a measured batting dimension" in unmapped["stronger_search"]["note"]


def test_ai_tool_modes_return_the_deterministic_objects(api_connection):
    script = [
        ProviderResponse(tool_calls=(ToolCallRequest(id="1", name="player_dna", arguments={"player": "MS Dhoni", "mode": "weaknesses"}),)),
        ProviderResponse(text="MS Dhoni's middle-overs strike rate is 100.47."),
    ]
    agent = Agent(connection=api_connection, provider=FakeProvider(script=script), max_iterations=4)
    response = agent.ask("Talk me through what holds MS Dhoni back, in plain words")
    assert response.route == Route.AI
    assert response.weakness_report is not None and response.weakness_report.weaknesses[0].dimension_key == "middle_strike_rate"
    assert response.warnings == []  # the number it used is in the tool evidence

    script = [
        ProviderResponse(tool_calls=(ToolCallRequest(id="1", name="player_dna", arguments={"mode": "archetypes", "role": "batting"}),)),
        ProviderResponse(text="Here are the archetypes."),
    ]
    agent = Agent(connection=api_connection, provider=FakeProvider(script=script), max_iterations=4)
    response = agent.ask("Walk me through how batters naturally group together, conceptually")
    assert response.archetype_catalogs and response.archetype_catalogs[0].role == "batting"
