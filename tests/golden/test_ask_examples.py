"""The Ask page's example prompts (frontend/src/pages/AskPage.jsx `EXAMPLE_PROMPTS`)
must all be answered DETERMINISTICALLY -- with no AI provider at all. A first-screen
example that silently depends on a paid external service fails for anyone without a
key, or whose account is out of credits (found in real use: "Best qualified
death-over bowlers" reached the AI route and surfaced a raw 429 error). Read straight
from the JSX so the list and this guard can't drift apart."""

import re
from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.session import ConversationSession

DB_PATH = Path("data/processed/ipl.duckdb")
ASK_PAGE = Path("frontend/src/pages/AskPage.jsx")

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists()
    or not duckdb.connect(str(DB_PATH), read_only=True).execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'deliveries_resolved'"
    ).fetchone()[0],
    reason="Real processed + analytics-built dataset not present locally.",
)


def _example_prompts() -> list[str]:
    source = ASK_PAGE.read_text(encoding="utf-8")
    block = re.search(r"const EXAMPLE_PROMPTS = \[(.*?)\]", source, re.S).group(1)
    return [a or b for a, b in re.findall(r"'([^']*)'|\"([^\"]*)\"", block)]


def test_examples_were_found():
    assert len(_example_prompts()) >= 4


@pytest.mark.parametrize("question", _example_prompts())
def test_every_ask_page_example_works_without_ai(question):
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        response = Agent(connection=con, provider=None, max_iterations=4).ask(question, ConversationSession())
    finally:
        con.close()
    assert response.route in (Route.DETERMINISTIC, Route.CONTEXT), (question, response.answer)
    assert "ambiguous" not in response.answer.lower(), (question, response.answer)
    assert "could not be answered" not in response.answer.lower(), (question, response.answer)
