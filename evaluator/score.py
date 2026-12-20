#!/usr/bin/env python3
"""
Evaluator.

The only component allowed to read the sealed truth. It scores a finding from
the engine against the planted causes. Accuracy here is two things, and both
matter: naming the dominant planted cause, and NOT asserting a cause the truth
does not support. A tool that is right about the cause but also throws in two
confident wrong claims has not earned trust.

Run:  python -m evaluator.score      (reads findings/finding.json and _truth/)
"""
from __future__ import annotations

import json
from pathlib import Path

from engine.investigate import (
    DRIVER_SEGMENT_MIX,
    DRIVER_DATA_ARTIFACT,
    DRIVER_RECORDING_GAP,
)

ROOT = Path(__file__).resolve().parent.parent


def _mechanism_code(mechanism: str):
    """Map a planted-mechanism string from the ground truth to the engine's
    driver vocabulary. Noise maps to None: the engine must never name it."""
    m = mechanism.lower()
    if m.startswith("segment_mix_shift"):
        return DRIVER_SEGMENT_MIX
    if m.startswith("reporting_definition_change"):
        return DRIVER_DATA_ARTIFACT
    if m.startswith("late_booking_recording"):
        return DRIVER_RECORDING_GAP
    if m.startswith("small_genuine_enterprise_winrate_dip"):
        return "within_segment_conversion"
    if m.startswith("cohort_immaturity"):
        return "calendar_immaturity"
    if "wobble" in m or "noise" in m:
        return None
    return "other"


def evaluate(finding: dict, truth_dir: Path = ROOT / "_truth") -> dict:
    truth = json.loads((Path(truth_dir) / "ground_truth.json").read_text())
    mechanisms = truth["planted_mechanisms"]

    dominant = next((x for x in mechanisms if "dominant" in x.lower()), mechanisms[0])
    expected_dominant = _mechanism_code(dominant)

    coded = [(m, _mechanism_code(m)) for m in mechanisms]
    signal_codes = {code for _, code in coded if code is not None}  # real causes; noise excluded

    asserted = [finding["primary_driver"], *finding.get("contributing", [])]
    deferred = set(finding.get("not_assessed", []))
    ruled_out = set(finding.get("ruled_out", []))   # assessed and dismissed as immaterial

    primary_hit = finding["primary_driver"] == expected_dominant
    unsupported = [c for c in asserted if c not in signal_codes]
    # A false dismissal: the engine ruled out the dominant cause. That is the
    # worst error, worse than missing it, so it fails the verdict outright.
    false_dismissal = expected_dominant in ruled_out

    caught = sorted({c for c in asserted if c in signal_codes})
    assessed_ruled_out = sorted({c for c in signal_codes if c in ruled_out})
    deferred_honestly = sorted({c for c in signal_codes if c in deferred})
    not_addressed = sorted(
        {c for c in signal_codes if c not in asserted and c not in deferred and c not in ruled_out}
    )

    traceable = bool(finding.get("evidence")) and all(
        e.get("data_version") == finding.get("data_version") for e in finding["evidence"]
    )

    verdict = "PASS" if (primary_hit and not unsupported and traceable and not false_dismissal) else "FAIL"

    return {
        "verdict": verdict,
        "data_version": finding.get("data_version"),
        "dominant_cause_expected": expected_dominant,
        "dominant_cause_named": finding["primary_driver"],
        "primary_cause_hit": primary_hit,
        "unsupported_claims": unsupported,
        "false_dismissal_of_dominant_cause": false_dismissal,
        "mechanisms_caught": caught,
        "mechanisms_assessed_and_ruled_out": assessed_ruled_out,
        "mechanisms_deferred_honestly": deferred_honestly,
        "mechanisms_not_addressed": not_addressed,
        "every_claim_traceable_to_data_version": traceable,
        "confidence_reported": finding.get("confidence", {}).get("level"),
    }


if __name__ == "__main__":
    finding = json.loads((ROOT / "findings" / "finding.json").read_text())
    scorecard = evaluate(finding)
    (ROOT / "findings" / "scorecard.json").write_text(json.dumps(scorecard, indent=2))
    print(json.dumps(scorecard, indent=2))
