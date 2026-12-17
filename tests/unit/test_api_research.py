"""Phase 17 API: `POST /api/research` and `/api/ask` routing research questions to the
research agent, against the real dataset via the shared Phase 11 API fixtures."""

from conftest import make_ai_client
from ipl_intelligence.ai.provider import ProviderResponse


def test_research_endpoint_returns_report_and_charts(api_client):
    r = api_client.post("/api/research", json={"question": "Which teams recovered most often after losing 3 wickets inside the powerplay?"})
    assert r.status_code == 200
    body = r.json()
    report = body["report"]
    assert report["status"] == "complete" and report["plan"]["study"] == "recovery_frequency"
    assert report["findings"] and report["evidence"] and report["synthesis"]
    assert set(report["chart_refs"]) == set(body["visualizations"])
    assert report["metrics"]["tool_calls"] == len(report["plan"]["steps"])
    assert report["metrics"]["llm_calls"] == 0


def test_research_endpoint_budget_and_validation(api_client):
    r = api_client.post("/api/research", json={"question": "Why did CSK struggle in chases after 2020?", "max_tool_calls": 1})
    report = r.json()["report"]
    assert report["status"] == "partial" and report["metrics"]["tool_calls"] == 1 and report["metrics"]["budget_exhausted"]
    assert any(s["status"] == "skipped_budget" for s in report["plan"]["steps"])
    assert api_client.post("/api/research", json={"question": "x"}).status_code == 422
    assert api_client.post("/api/research", json={"question": "q" * 501}).status_code == 422
    assert api_client.post("/api/research", json={"question": "Why did CSK struggle?", "max_tool_calls": 500}).status_code == 422


def test_research_endpoint_unsupported_and_needs_input(api_client):
    body = api_client.post("/api/research", json={"question": "Tell me something about cricket"}).json()
    assert body["report"]["status"] == "unsupported" and body["report"]["suggestions"] and body["visualizations"] == {}
    body = api_client.post("/api/research", json={"question": "Which players could solve Team X's death-over weakness based on Player DNA?"}).json()
    assert body["report"]["status"] == "needs_input" and all("death-over" in s for s in body["report"]["suggestions"])


def test_ask_routes_research_questions(api_client):
    r = api_client.post("/api/ask", json={"question": "Why did CSK struggle in away chases after 2020?", "ai_enabled": False})
    body = r.json()
    assert body["route"] == "deterministic" and body["research"]["plan"]["study"] == "chase_diagnosis"
    assert set(body["research"]["chart_refs"]) == set(body["visualizations"])
    assert body["answer"].startswith(body["research"]["executive_finding"])
    assert body["metadata"]["ai_used"] is False and body["metadata"]["model_calls"] == 0


def test_ask_research_missing_team_asks_for_it(api_client):
    body = api_client.post("/api/ask", json={"question": "Which players could have solved Team X's middle-over weakness based on Player DNA and similarity?"}).json()
    assert body["route"] == "clarify" and body["research"] is None
    assert body["interpretation"]["needed"].startswith("Which team?")
    assert body["interpretation"]["options"]


def test_ask_still_routes_non_research_questions(api_client):
    body = api_client.post("/api/ask", json={"question": "Kohli strike rate in 2016"}).json()
    assert body["research"] is None and body["simple_result"] is not None
    body = api_client.post("/api/ask", json={"question": "Find successful 180+ chases"}).json()
    assert body["research"] is None and body["search"] is not None


def test_ask_research_with_ai_summary_is_grounded(api_connection):
    ok = "The evidence is mixed and nothing was significant after correction."
    with make_ai_client(api_connection, [ProviderResponse(text=ok)]) as client:
        body = client.post("/api/ask", json={"question": "Which teams recovered most often after losing 3 wickets inside the powerplay?"}).json()
    assert body["research"]["ai_summary"] == ok and body["research"]["metrics"]["llm_calls"] == 1
    assert body["metadata"]["model_calls"] == 1
