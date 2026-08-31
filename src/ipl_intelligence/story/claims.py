"""Claim construction + the Phase 10 claim validator (this phase's requirements 16-18).

`validate_story_claims` is a practical, structural safety net -- the same philosophy
Phase 9's `agent._grounding_warnings` already uses (docs/DECISIONS.md "Phase 7:
grounding is a heuristic warning, not a hard filter"): it does not attempt full
natural-language theorem proving, but it does catch the concrete failure modes the
brief names -- an evidence_id that doesn't exist, a number in a claim's prose that
isn't in any cited evidence, an unqualified superlative, and a "strong" claim resting
on a tiny/unqualified sample.
"""

from __future__ import annotations

import re

from ipl_intelligence.investigation.rankings import classify_strength
from ipl_intelligence.story.models import Claim, Evidence

_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
_ORDINAL_RANK_RE = re.compile(r"#\d+")
"""A "#2"/"#3" ranking position is a label, not a factual value pulled from
evidence (a leaderboard's `values` dict has no explicit rank field) -- stripped
before the numeric-grounding check so it's never flagged as an unsupported number."""

BARE_SUPERLATIVES = frozenset(
    {"best", "worst", "greatest", "dominant", "most dangerous", "goat", "greatest of all time", "most consistent"}
)
"""Words this phase's requirement 18 says must never appear undefined."""

_QUALIFYING_PHRASES = (
    "by ", "among", "qualified", "highest", "lowest", "in this comparison", "under this",
    "in the death overs", "in the powerplay", "in the middle overs", "this dataset", "these criteria",
)
"""A bare superlative is acceptable only alongside one of these -- e.g. "highest
strike rate among qualified batters" is fine, "most dangerous batter" alone is not."""


def make_claim(
    claims: list[Claim],
    statement: str,
    evidence_ids: list[str],
    *,
    counter_evidence_ids: list[str] | None = None,
    limitations: list[str] | None = None,
    strength_override: str | None = None,
) -> Claim:
    """Appends and returns a new `Claim` with a sequential id. `strength` defaults to
    `investigation.rankings.classify_strength` applied to the SUPPORTING evidence
    count -- the same transparent, evidence-count-based rule Phase 9 already
    established (never a fabricated confidence percentage); pass `strength_override`
    only when a caller has already computed a more specific strength (e.g. downgraded
    for a tiny sample)."""
    strength = strength_override or classify_strength(len(evidence_ids))
    claim = Claim(
        claim_id=f"C{len(claims) + 1}",
        statement=statement,
        evidence_ids=evidence_ids,
        counter_evidence_ids=counter_evidence_ids or [],
        strength=strength,
        limitations=limitations or [],
    )
    claims.append(claim)
    return claim


def validate_story_claims(claims: list[Claim], evidence: list[Evidence], known_entities: list[str] | None = None) -> list[str]:
    """Returns a list of warning strings (empty if every claim passes) -- never
    raises, so a caller can decide whether to surface, downgrade, or drop a flagged
    claim. Mirrors `ai.agent._grounding_warnings`'s "heuristic warning, not a hard
    filter" philosophy."""
    warnings: list[str] = []
    evidence_by_id = {e.evidence_id: e for e in evidence}
    known_entities = known_entities or []

    for claim in claims:
        missing = [eid for eid in claim.evidence_ids if eid not in evidence_by_id]
        missing += [eid for eid in claim.counter_evidence_ids if eid not in evidence_by_id]
        if missing:
            warnings.append(f"{claim.claim_id} cites unknown evidence id(s): {missing}")
            continue

        cited = [evidence_by_id[eid] for eid in claim.evidence_ids]
        evidence_blob = " ".join(str(e.values) for e in cited)
        evidence_numbers = [float(n) for n in _NUMBER_RE.findall(evidence_blob)]
        claim_numbers = set(_NUMBER_RE.findall(_ORDINAL_RANK_RE.sub("", claim.statement)))
        unsupported_numbers = sorted(
            n for n in claim_numbers
            if n not in evidence_blob and not any(abs(float(n) - ev) < 0.05 for ev in evidence_numbers)
        )
        # A rounded-for-display value (e.g. "6.7" in prose vs. the full-precision
        # 6.666666666666667 an evidence field actually stores) is a legitimate
        # match, not a fabrication -- checked with a small absolute tolerance above
        # so this heuristic doesn't cry wolf on ordinary display rounding.
        if unsupported_numbers:
            warnings.append(f"{claim.claim_id} states number(s) {unsupported_numbers} not found in its cited evidence")

        lowered = claim.statement.lower()
        for superlative in BARE_SUPERLATIVES:
            if superlative in lowered and not any(q in lowered for q in _QUALIFYING_PHRASES):
                warnings.append(f"{claim.claim_id} uses an undefined superlative ({superlative!r}) with no qualifying evidence phrase")

        cited_sample_sizes = [e.sample_size for e in cited if e.sample_size is not None]
        cited_unqualified = any(e.qualification_met is False for e in cited)
        if claim.strength == "strong" and (cited_unqualified or (cited_sample_sizes and min(cited_sample_sizes) < 20)):
            warnings.append(f"{claim.claim_id} is marked 'strong' but rests on a small/unqualified sample -- consider downgrading")

        if known_entities:
            mentioned = [name for name in known_entities if name in claim.statement]
            cited_entities = {ent for e in cited for ent in e.entities}
            unsupported_entities = [name for name in mentioned if name not in cited_entities]
            if unsupported_entities:
                warnings.append(f"{claim.claim_id} mentions {unsupported_entities} not present in its cited evidence's entities")

    return warnings
