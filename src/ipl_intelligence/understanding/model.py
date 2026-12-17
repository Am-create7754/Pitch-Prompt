"""The interpretation contract returned alongside an answer: HOW a question was
understood and how sure the system is -- never a statistic itself. See
docs/QUERY_ENGINE_SPEC.md "Query understanding and clarification"."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Confidence(str, Enum):
    HIGH = "high"
    """Every meaningful word was explained by a grounded mapping: executed normally,
    nothing extra shown."""
    MEDIUM = "medium"
    """One reasonable reading, but it needed an approximation, a default or a
    data-based choice (e.g. which "Kohli"): executed, with "I interpreted your
    question as ..." and a Yes / Not quite check shown under the answer."""
    LOW = "low"
    """Several grounded readings fit about equally well: nothing is executed; 2-3
    "Did you mean" options are offered instead."""
    UNCLEAR = "unclear"
    """No grounded reading at all: explains what is missing (and why, when the
    question needs data the dataset doesn't have) -- never a guessed answer."""


class InterpretationOption(BaseModel):
    """One grounded reading the user can pick. `question` is a canonical phrasing the
    deterministic pipeline itself understands with HIGH confidence, so choosing it
    goes back through the normal parse -> AST -> validation -> execution path."""

    question: str
    label: str
    """A short human description of what the option will compute."""


class Interpretation(BaseModel):
    confidence: Confidence
    interpreted_as: str | None = None
    """One sentence describing the executed reading (MEDIUM), or None."""
    canonical_question: str | None = None
    """The canonical phrasing that was executed (MEDIUM/HIGH via understanding)."""
    assumptions: list[str] = Field(default_factory=list)
    """Each approximation/default/choice made, in plain words (e.g. '"end overs"
    read as the death overs (overs 16-20)')."""
    options: list[InterpretationOption] = Field(default_factory=list)
    """LOW: the readings to choose from. MEDIUM: the alternatives shown on "Not
    quite"."""
    unavailable: list[str] = Field(default_factory=list)
    """Why part of the question can't be derived from this dataset (e.g. "ball
    speed isn't recorded in the ball-by-ball data")."""
    needed: str | None = None
    """UNCLEAR: what information the system needs to answer."""
