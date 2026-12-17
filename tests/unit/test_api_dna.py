"""Phase 15: Player DNA through the API, the natural-language parser and the AI tool."""

import pytest

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.dna.service import dna_report
from ipl_intelligence.nlu.model import ParseStatus
from ipl_intelligence.nlu.rules import parse

BUMRAH, KOHLI, ROHIT = "462411b3", "ba607b88", "740742ef"


def test_dna_endpoint(api_client):
    body = api_client.get(f"/api/players/{BUMRAH}/dna").json()
    report = body["report"]
    assert report["primary_role"] == "bowling"
    assert report["dna"]["bowling"]["eligible"] and not report["dna"]["batting"]["eligible"]
    assert len(report["similar"]["bowling"]) == 5 and "batting" not in report["similar"]
    assert all(s["explanation"] for s in report["similar"]["bowling"])
    spec = body["visualizations"]["dna_bowling"]
    assert spec["spec_type"] == "dna_profile" and spec["supported"]
    assert all(0 <= p["x"] <= 100 for p in spec["series"][0]["points"])


def test_dna_compare_endpoint(api_client):
    body = api_client.get(f"/api/players/{KOHLI}/dna/compare/{ROHIT}", params={"role": "batting"}).json()
    cmp = body["comparison"]
    assert cmp["similarity"]["shared_dimensions"] >= 9
    assert len(body["visualizations"]["dna_batting_compare"]["series"]) == 2


def test_dna_endpoint_errors_are_structured(api_client):
    assert api_client.get("/api/players/notaplayer/dna").status_code == 404
    same = api_client.get(f"/api/players/{KOHLI}/dna/compare/{KOHLI}")
    assert same.status_code == 422 and same.json()["code"] == "unsupported"
    assert api_client.get(f"/api/players/{KOHLI}/dna/compare/{ROHIT}", params={"role": "fielding"}).status_code == 422


@pytest.mark.parametrize("question,players,role", [
    ("players similar to JJ Bumrah", ["jj bumrah"], None),
    ("who plays like V Kohli", ["v kohli"], None),
    ("V Kohli's batting DNA", ["v kohli"], "batting"),
    ("bowling dna of JJ Bumrah", ["jj bumrah"], "bowling"),
    ("batters like AB de Villiers", ["ab de villiers"], "batting"),
    ("how similar are V Kohli and RG Sharma", ["v kohli", "rg sharma"], None),
    ("compare V Kohli and RG Sharma batting dna", ["v kohli", "rg sharma"], "batting"),
])
def test_dna_questions_parse(api_connection, question, players, role):
    parsed = parse(question, api_connection)
    assert parsed.status == ParseStatus.PARSED and parsed.matched_rule == "dna"
    assert parsed.dna_request.players == players and parsed.dna_request.role == role


def test_plain_comparisons_are_not_taken_by_the_dna_rule(api_connection):
    assert parse("compare V Kohli and RG Sharma", api_connection).matched_rule == "compare"
    assert parse("who is better, V Kohli or RG Sharma", api_connection).matched_rule == "story"


def test_ask_returns_the_dna_view_payload(api_client):
    body = api_client.post("/api/ask", json={"question": "players similar to JJ Bumrah", "ai_enabled": False}).json()
    assert body["route"] == "deterministic"
    assert body["dna_report"]["display_name"] == "JJ Bumrah"
    assert "dna_bowling" in body["visualizations"]
    pair = api_client.post("/api/ask", json={"question": "how similar are V Kohli and RG Sharma", "ai_enabled": False}).json()
    assert pair["dna_comparison"]["role"] == "batting"  # Kohli's primary role


def test_ambiguous_name_in_a_dna_question_is_settled_and_said(api_client):
    body = api_client.post("/api/ask", json={"question": "who plays like kohli", "ai_enabled": False}).json()
    assert body["dna_report"]["display_name"] == "V Kohli"
    assert body["interpretation"]["confidence"] == "medium"


def test_ai_can_only_describe_the_tool_result(api_connection):
    report = dna_report(BUMRAH, api_connection)
    top = report.similar["bowling"][0]
    grounded = f"{top.display_name} is the closest match (similarity {top.similarity:.2f})."
    script = [
        ProviderResponse(tool_calls=(ToolCallRequest(id="1", name="player_dna", arguments={"player": "JJ Bumrah"}),)),
        ProviderResponse(text=grounded),
    ]
    agent = Agent(connection=api_connection, provider=FakeProvider(script=script), max_iterations=4)
    response = agent.ask("Describe how JJ Bumrah's style lines up against everyone else, poetically")
    assert response.route == Route.AI
    assert response.dna_report is not None and response.dna_report.similar["bowling"][0].display_name == top.display_name
    assert response.warnings == []  # every number it used came from the tool

    fabricated = [
        ProviderResponse(tool_calls=(ToolCallRequest(id="1", name="player_dna", arguments={"player": "JJ Bumrah"}),)),
        ProviderResponse(text="He has taken 4242 wickets in the style of Malinga."),
    ]
    agent = Agent(connection=api_connection, provider=FakeProvider(script=fabricated), max_iterations=4)
    response = agent.ask("Describe how JJ Bumrah's style lines up against everyone else, poetically")
    # The grounding check is a whole-number heuristic (ai.agent._grounding_warnings):
    # it flags any number absent from the tool evidence -- a common small number like
    # "97" can coincidentally appear there, so the fabricated figure here is one that
    # can't.
    assert any("4242" in w for w in response.warnings)
