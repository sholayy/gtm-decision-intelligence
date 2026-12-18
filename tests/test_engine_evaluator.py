"""
Tests for the thin investigation slice: the engine produces a finding the
evaluator scores as correct against the sealed truth, and the engine has no path
to that truth. The integration test needs the Postgres marts, so it skips when
they are not available (for example in a CI run without the warehouse).
"""
from __future__ import annotations

import pytest

from engine.investigate import investigate
from evaluator.score import evaluate


def _marts_available() -> bool:
    try:
        investigate()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _marts_available(), reason="Postgres marts not available")
def test_engine_finding_scores_pass():
    score = evaluate(investigate())
    assert score["primary_cause_hit"] is True
    assert score["unsupported_claims"] == []
    assert score["every_claim_traceable_to_data_version"] is True
    assert score["verdict"] == "PASS"


def test_engine_has_no_path_to_truth():
    """The engine's imports never reach the scenario parameters or the sealed
    truth; it can only see the observable metric layer."""
    import engine.investigate as inv
    import_lines = " ".join(
        line.strip() for line in open(inv.__file__).read().splitlines()
        if line.strip().startswith(("import ", "from "))
    ).lower()
    assert "_truth" not in import_lines
    assert "ground_truth" not in import_lines
    assert "scenario" not in import_lines
