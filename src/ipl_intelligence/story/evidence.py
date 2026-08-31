"""`EvidenceCollector` -- the Phase 10 counterpart of
`investigation.evidence.EvidenceCollector`, sequential-id evidence composition for
non-match-scoped `story.models.Evidence`. Every `add(...)` call wraps an
already-computed value; nothing here derives a new statistic.
"""

from __future__ import annotations

from ipl_intelligence.story.models import Evidence


class EvidenceCollector:
    def __init__(self) -> None:
        self.items: list[Evidence] = []

    def add(
        self,
        evidence_type: str,
        *,
        entities: list[str] | None = None,
        values: dict | None = None,
        source_tool: str,
        significance: str | None = None,
        sample_size: int | None = None,
        qualification_met: bool | None = None,
        visualization_ref: str | None = None,
    ) -> Evidence:
        item = Evidence(
            evidence_id=f"E{len(self.items) + 1}",
            evidence_type=evidence_type,
            entities=entities or [],
            values=values or {},
            source_tool=source_tool,
            significance=significance,
            sample_size=sample_size,
            qualification_met=qualification_met,
            visualization_ref=visualization_ref,
        )
        self.items.append(item)
        return item
