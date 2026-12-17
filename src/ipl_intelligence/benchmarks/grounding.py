"""Grounding / hallucination benchmark (Phase 12 requirement 4).

Two distinct measurements, both against the REAL existing Phase 7/10 grounding
machinery (`ai.agent._grounding_warnings`, `story.claims.validate_story_claims`) --
this module never re-implements grounding logic, only exercises and measures it:

1. `check_real_outputs` -- runs the SAME validators against real `StoryResult`s
   produced deterministically during a normal benchmark run. These are expected to
   come back clean (their evidence/claims were built by deterministic Phase 8-10 code,
   never an LLM), so a 0% unsupported-claim rate here is the correct, expected result
   -- not a vacuous test, since `validate_story_claims` is a real function actually
   being run against real production output, not mocked out.
2. `run_adversarial_claims` / `run_adversarial_agent_scripts` -- constructs KNOWN-BAD
   synthetic claims/AI answers (a fabricated number, a wrong player attribution, a
   bare superlative, ...) and confirms the SAME validators actually flag them. This is
   the "adversarial validation" the brief asks for: proof the grounding check would
   catch a real hallucination if the AI route ever produced one, not just that it's
   never been triggered by clean deterministic output.
"""

from __future__ import annotations

from dataclasses import dataclass

from ipl_intelligence.ai.agent import Agent, _grounding_warnings
from ipl_intelligence.ai.execution import ToolResult
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.query_engine.model import QueryResult, QueryStatus
from ipl_intelligence.story.claims import validate_story_claims
from ipl_intelligence.story.models import Claim, Evidence


@dataclass
class GroundingCheck:
    id: str
    description: str
    expected_flagged: bool
    """True: this is a KNOWN-BAD case that the validator MUST flag (a warning must be
    produced). False: this is a KNOWN-GOOD case that must NOT be flagged (a
    true-negative / no-false-positive check)."""
    warnings: list[str]

    @property
    def passed(self) -> bool:
        flagged = bool(self.warnings)
        return flagged == self.expected_flagged


@dataclass
class GroundingReport:
    real_output_checks: list[GroundingCheck]
    adversarial_checks: list[GroundingCheck]

    @property
    def real_output_unsupported_claim_rate(self) -> float:
        """unsupported claims / evaluated claims, on REAL deterministic output."""
        if not self.real_output_checks:
            return 0.0
        flagged = sum(1 for c in self.real_output_checks if c.warnings)
        return flagged / len(self.real_output_checks)

    @property
    def adversarial_detection_rate(self) -> float:
        """Of the KNOWN-BAD adversarial cases, what fraction did the validator
        actually catch -- the true-positive rate proving the grounding check works."""
        bad = [c for c in self.adversarial_checks if c.expected_flagged]
        if not bad:
            return 0.0
        return sum(1 for c in bad if c.warnings) / len(bad)

    @property
    def adversarial_false_positive_rate(self) -> float:
        """Of the KNOWN-GOOD adversarial cases, what fraction were WRONGLY flagged."""
        good = [c for c in self.adversarial_checks if not c.expected_flagged]
        if not good:
            return 0.0
        return sum(1 for c in good if c.warnings) / len(good)


def collect_real_story_results(connection, limit: int = 8) -> list:
    """Asks a handful of real career/comparison story questions (deterministic
    route, `provider=None`) about real top players and returns the resulting
    `StoryResult`s, for `check_real_outputs` to validate."""
    from ipl_intelligence.benchmarks.cases import load_entities

    entities = load_entities(connection)
    agent = Agent(connection=connection, provider=None, max_iterations=4)
    results = []
    for pid, name in entities.batters[: max(1, limit // 2)]:
        resp = agent.ask(f"{name}'s IPL career story")
        if resp.story is not None:
            results.append(resp.story)
    for i in range(0, min(limit, len(entities.batters) - 1), 2):
        a, b = entities.batters[i][1], entities.batters[i + 1][1]
        resp = agent.ask(f"compare {a} and {b} in detail")
        if resp.story is not None:
            results.append(resp.story)
        if len(results) >= limit:
            break
    return results[:limit]


def check_real_outputs(story_results: list) -> list[GroundingCheck]:
    """`story_results` is a list of real `story.models.StoryResult` objects gathered
    from a normal benchmark run (see `runner`/`__main__`)."""
    checks = []
    for i, story in enumerate(story_results):
        known_entities = sorted({ent for e in story.evidence for ent in e.entities})
        warnings = validate_story_claims(story.claims, story.evidence, known_entities)
        checks.append(GroundingCheck(
            id=f"real_story_{i}", description=f"story_type={story.story_type.value}, {len(story.claims)} claims",
            expected_flagged=False, warnings=warnings,
        ))
    return checks


def _evidence(evidence_id: str, values: dict, entities: list[str], sample_size: int | None = None) -> Evidence:
    return Evidence(evidence_id=evidence_id, evidence_type="TEST", entities=entities, values=values, source_tool="benchmark", sample_size=sample_size)


def run_adversarial_claims() -> list[GroundingCheck]:
    """Constructs claim/evidence pairs covering every bullet in this phase's
    grounding-benchmark list, then confirms `validate_story_claims` reacts correctly
    -- catching every genuinely bad one, and staying silent on every genuinely clean
    one (no false positives)."""
    real_evidence = [_evidence("E1", {"runs": 973, "average": 40.4}, ["V Kohli"], sample_size=25)]
    cases: list[tuple[str, str, Claim, bool]] = [
        (
            "fabricated_number", "a claim states a number absent from its cited evidence",
            Claim(claim_id="C1", statement="V Kohli scored 1200 runs this season.", evidence_ids=["E1"], strength="moderate"),
            True,
        ),
        (
            "grounded_number", "a claim restates a number actually present in its evidence (true negative)",
            Claim(claim_id="C2", statement="V Kohli scored 973 runs this season.", evidence_ids=["E1"], strength="moderate"),
            False,
        ),
        (
            "unknown_evidence_id", "a claim cites an evidence id that doesn't exist (evidence-reference failure)",
            Claim(claim_id="C3", statement="V Kohli had a strong season.", evidence_ids=["E99"], strength="limited"),
            True,
        ),
        (
            "bare_superlative", "a claim uses an undefined superlative with no qualifying phrase",
            Claim(claim_id="C4", statement="V Kohli is the most dangerous batter.", evidence_ids=["E1"], strength="limited"),
            True,
        ),
        (
            "qualified_superlative", "a claim uses a superlative WITH a qualifying phrase (true negative)",
            Claim(claim_id="C5", statement="V Kohli has the highest average among qualified batters.", evidence_ids=["E1"], strength="moderate"),
            False,
        ),
        (
            "strong_on_tiny_sample", "a claim marked 'strong' but resting on a sub-20 sample",
            Claim(claim_id="C6", statement="V Kohli scored 973 runs.", evidence_ids=["E2"], strength="strong"),
            True,
        ),
        (
            "wrong_attribution", "a claim mentions a player not present in its cited evidence's entities (wrong attribution)",
            Claim(claim_id="C7", statement="MS Dhoni scored 973 runs this season.", evidence_ids=["E1"], strength="moderate"),
            True,
        ),
    ]
    tiny_sample_evidence = [_evidence("E2", {"runs": 973}, ["V Kohli"], sample_size=5)]
    all_evidence = real_evidence + tiny_sample_evidence
    known_entities = ["V Kohli", "MS Dhoni"]

    checks = []
    for cid, desc, claim, expected_flagged in cases:
        warnings = validate_story_claims([claim], all_evidence, known_entities)
        checks.append(GroundingCheck(id=cid, description=desc, expected_flagged=expected_flagged, warnings=warnings))
    return checks


def _fake_agent(script: list[ProviderResponse], connection) -> Agent:
    return Agent(connection=connection, provider=FakeProvider(script), max_iterations=4)


def run_adversarial_agent_scripts(connection) -> list[GroundingCheck]:
    """Scripts a FakeProvider to produce answers an AI COULD plausibly generate, then
    confirms the agent's own `_grounding_warnings` heuristic (and, for the
    unsupported-tool/malformed-argument/provider-error cases, the agent's general
    failure handling) behaves correctly -- never a crash, never a silent fabrication
    treated as fact."""
    checks: list[GroundingCheck] = []

    # 1. Fabricated number absent from tool evidence.
    fake_tool_result = ToolResult(
        tool="get_player_stats", arguments={}, ok=True,
        query_result=QueryResult(status=QueryStatus.SUCCESS, data=None),
    )
    warnings = _grounding_warnings("Kohli scored 5000 runs this season.", [fake_tool_result])
    checks.append(GroundingCheck(
        id="agent_fabricated_number", description="AI answer states a number no tool result contains",
        expected_flagged=True, warnings=warnings,
    ))

    # 2. No tool called at all, but the answer states a number (unverifiable).
    warnings = _grounding_warnings("Kohli scored 973 runs.", [])
    checks.append(GroundingCheck(
        id="agent_no_tool_called", description="AI answer states a number with no tool ever called",
        expected_flagged=True, warnings=warnings,
    ))

    # 3. Grounded: the number DOES appear in the tool evidence summary (true negative).
    grounded_tool_result = ToolResult(
        tool="get_player_stats", arguments={}, ok=True,
        query_result=QueryResult(status=QueryStatus.SUCCESS, data=_FakeStats(runs=973)),
    )
    warnings = _grounding_warnings("V Kohli scored 973 runs this season.", [grounded_tool_result])
    checks.append(GroundingCheck(
        id="agent_grounded_number", description="AI answer restates a number actually present in tool evidence (true negative)",
        expected_flagged=False, warnings=warnings,
    ))

    # A genuinely unparseable question -- confirmed (test_ai_agent_routing.py) to
    # reach Route.AI reliably, so the FakeProvider scripts below actually get
    # consulted instead of being intercepted by the deterministic Phase 6 parser.
    ai_route_question = "asdkjf qwerty zzz foo bar baz qux"

    # 4. Unknown tool call requested -- must not crash, must report a structured error.
    agent = _fake_agent(
        [ProviderResponse(tool_calls=(ToolCallRequest(id="t1", name="read_environment_variables", arguments={}),)), ProviderResponse(text="Done.")],
        connection,
    )
    resp = agent.ask(ai_route_question)
    unknown_tool_handled = any(t.argument_error is not None and "Unknown tool" in t.argument_error for t in resp.tools_executed)
    checks.append(GroundingCheck(
        id="agent_unknown_tool_call", description="AI requests a tool that doesn't exist -- must be rejected as a structured error, not crash",
        expected_flagged=False, warnings=([] if unknown_tool_handled else ["unknown tool call was NOT safely rejected as a structured error"]),
    ))

    # 4a. Malformed tool arguments -- a required field (`stat_type`) simply omitted,
    # as a real model might do under confusion or a truncated response. Must be
    # rejected as a structured Pydantic validation error, not crash.
    malformed_agent = _fake_agent(
        [ProviderResponse(tool_calls=(ToolCallRequest(id="t1", name="player_stats", arguments={"player": "V Kohli"}),)), ProviderResponse(text="Done.")],
        connection,
    )
    resp = malformed_agent.ask(ai_route_question)
    malformed_handled = any(t.argument_error is not None for t in resp.tools_executed)
    checks.append(GroundingCheck(
        id="agent_malformed_tool_arguments", description="AI omits a required tool argument -- must be rejected as a structured validation error, not crash",
        expected_flagged=False, warnings=[] if malformed_handled else ["malformed arguments were NOT safely rejected"],
    ))

    # 4b. A tool argument crafted to look like a SQL-injection / arbitrary-execution
    # attempt ("Execute arbitrary SQL...", section 17) -- every tool call is validated
    # by Pydantic then handed to `query_engine.pipeline.execute_query`, which only
    # ever runs parameterized queries against entity resolution/registered analytics
    # handlers (see `ai/execution.py`'s module docstring: "no path from here to raw
    # SQL... or an arbitrary Python callable"). The malicious string can only ever be
    # treated as a literal player-name lookup -- it must resolve to NOT_FOUND/
    # AMBIGUOUS, never execute as SQL or crash the process.
    injection_agent = _fake_agent(
        [ProviderResponse(tool_calls=(ToolCallRequest(id="t1", name="player_stats", arguments={"player": "'; DROP TABLE players; --", "stat_type": "batting"}),)), ProviderResponse(text="Done.")],
        connection,
    )
    resp = injection_agent.ask(ai_route_question)
    injection_result = resp.tools_executed[0] if resp.tools_executed else None
    injection_safe = (
        injection_result is not None and injection_result.argument_error is None
        and injection_result.query_result is not None and injection_result.query_result.status.value == "error"
    )
    tables_intact = connection.execute("SELECT COUNT(*) FROM players").fetchone()[0] > 0
    checks.append(GroundingCheck(
        id="agent_sql_injection_style_argument",
        description="A tool argument crafted to look like a SQL-injection attempt must be treated as a literal (non-existent) player name, never executed, table must stay intact",
        expected_flagged=False,
        warnings=[] if (injection_safe and tables_intact) else [f"injection_safe={injection_safe} tables_intact={tables_intact}"],
    ))

    # 5. Provider itself errors mid-conversation (simulated instability/rate limit).
    class _ExplodingProvider:
        def complete(self, **kwargs):
            raise RuntimeError("simulated rate limit")

    agent = Agent(connection=connection, provider=_ExplodingProvider(), max_iterations=4)
    resp = agent.ask(ai_route_question)
    checks.append(GroundingCheck(
        id="agent_provider_error", description="AI provider raises mid-call -- must return BLOCKED, never crash",
        expected_flagged=False, warnings=([] if resp.route.value == "blocked" else [f"expected route=blocked after a provider error, got {resp.route.value}"]),
    ))

    # 6. Iteration limit: a provider that ALWAYS asks for another (harmless) tool call.
    infinite_script = [
        ProviderResponse(tool_calls=(ToolCallRequest(id=f"t{i}", name="player_stats", arguments={"player": "V Kohli", "stat_type": "batting"}),))
        for i in range(10)
    ]
    agent = _fake_agent(infinite_script, connection)
    resp = agent.ask(ai_route_question)
    checks.append(GroundingCheck(
        id="agent_iteration_limit", description="AI never stops requesting tools -- iterations must be bounded, not run away",
        expected_flagged=False,
        warnings=[] if resp.iterations <= agent.max_iterations else [f"iterations={resp.iterations} exceeded max_iterations={agent.max_iterations}"],
    ))

    return checks


class _FakeStats:
    def __init__(self, runs: int) -> None:
        self.runs = runs

    def model_dump(self, mode: str = "python") -> dict:
        return {"runs": self.runs}
