"""A deterministic, scripted `AIProvider` -- no network call, no external dependency.
Used by every agent test (this phase's "external LLM calls must NOT be required for
the normal automated test suite" requirement) and by the CLI/real-data validation runs
when no real API key is configured.
"""

from __future__ import annotations

from ipl_intelligence.ai.provider import ProviderMessage, ProviderResponse, ToolSchema


class FakeProvider:
    """Replays a fixed script of `ProviderResponse`s, one per `complete()` call,
    ignoring the actual message/tool contents (tests construct the script to match
    whatever scenario they're exercising -- e.g. "call tool X, then answer", or
    "always ask for another tool call" to test the iteration limit)."""

    def __init__(self, script: list[ProviderResponse]) -> None:
        self._script = list(script)
        self.calls: list[tuple[str, list[ProviderMessage], list[ToolSchema]]] = []
        """Every `complete()` invocation this fake received, for test assertions."""

    def complete(self, *, system: str, messages: list[ProviderMessage], tools: list[ToolSchema]) -> ProviderResponse:
        self.calls.append((system, list(messages), list(tools)))
        if not self._script:
            return ProviderResponse(text="(fake provider script exhausted)")
        return self._script.pop(0)
