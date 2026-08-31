"""Phase 0 sanity check: confirms the package imports and pytest is wired up correctly.

Real statistical tests begin in Phase 2+ once there is logic to test (see
docs/TESTING_STRATEGY.md and CLAUDE.md rule 6).
"""

import ipl_intelligence


def test_package_imports():
    assert ipl_intelligence is not None
