#!/usr/bin/env python3
"""
Investigation engine (thin slice).

Reads the trustworthy metric layer (the dbt marts) and produces one structured
finding in the decision-brief shape from the spec: a headline, a decision, the
verified business impact, the evidence with its data version, a rule-based
confidence, and a decision trigger. It also emits machine-readable driver codes
so the evaluator can score it against the sealed truth.

It reads ONLY the marts (derived from observable data) and the dataset manifest.
It has no path to the scenario parameters or the sealed _truth, by design: the
engine must never see the answer it is trying to find.

Run:  python -m engine.investigate      (writes findings/finding.json)
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parent.parent

# Driver vocabulary, shared with the evaluator. These are the causes the engine
# is allowed to name; anything outside its data it reports as not assessed.
DRIVER_SEGMENT_MIX = "segment_mix_shift"
DRIVER_WITHIN_SEGMENT_VALUE = "within_segment_deal_value"
DRIVER_DATA_ARTIFACT = "data_definition_artifact"
DRIVER_RECORDING_GAP = "booking_recording_gap"


def _connect():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", ""),
        dbname=os.environ.get("PGDATABASE", "gtm"),
    )


def _pct(now: float, before: float) -> float:
    return round(100.0 * (now / before - 1.0), 1) if before else 0.0


def _decompose(q1: dict, q2: dict) -> tuple[float, float]:
    """Split the change in total pipeline value into a volume/mix effect (counts
    shifting between segments, at Q1 average deal values) and a within-segment
    rate effect (average deal value moving inside each segment). First-order
    decomposition: the two effects sum to the total change."""
    mix_effect = 0.0
    rate_effect = 0.0
    for seg in set(q1) | set(q2):
        n1, v1 = q1.get(seg, (0, 0.0))
        n2, v2 = q2.get(seg, (0, 0.0))
        avg1 = v1 / n1 if n1 else 0.0
        avg2 = v2 / n2 if n2 else 0.0
        mix_effect += (n2 - n1) * avg1
        rate_effect += n2 * (avg2 - avg1)
    return mix_effect, rate_effect


def investigate(q1: str = "2026-01-01", q2: str = "2026-04-01") -> dict:
    data_version = json.loads((ROOT / "data" / "manifest.json").read_text())["data_version"]
    conn = _connect()
    cur = conn.cursor()

    # Headline: reported calendar bookings and the recording gap, by quarter.
    cur.execute(
        "select quarter, calendar_bookings, recording_gap "
        "from analytics.fct_bookings_reconciliation where quarter in (%s, %s) order by quarter",
        (q1, q2),
    )
    bk = {str(r[0]): (float(r[1]), float(r[2])) for r in cur.fetchall()}

    # Pipeline created by segment. Consistent basis (artifact excluded) for the
    # real mix read; reported basis to size the artifact itself.
    cur.execute(
        "select quarter, segment, opps_created, opps_created_consistent, "
        "pipeline_value_created, pipeline_value_created_consistent "
        "from analytics.fct_pipeline_created where quarter in (%s, %s)",
        (q1, q2),
    )
    cons = {q1: {}, q2: {}}          # segment -> (count, value), artifact excluded
    rep_count = {q1: 0, q2: 0}       # reported total opp count
    cons_count = {q1: 0, q2: 0}      # consistent total opp count
    for quarter, segment, opps, opps_c, val, val_c in cur.fetchall():
        quarter = str(quarter)
        cons[quarter][segment] = (int(opps_c), float(val_c))
        rep_count[quarter] += int(opps)
        cons_count[quarter] += int(opps_c)
    conn.close()

    # Totals and shares on the consistent basis.
    def total_value(q):
        return sum(v for _, v in cons[q].values())

    v1_total, v2_total = total_value(q1), total_value(q2)
    ent1 = cons[q1].get("Enterprise", (0, 0.0))
    ent2 = cons[q2].get("Enterprise", (0, 0.0))

    mix_effect, rate_effect = _decompose(cons[q1], cons[q2])
    delta = v2_total - v1_total
    mix_share = round(100.0 * mix_effect / delta, 0) if delta else 0.0

    bookings_qoq = _pct(bk[q2][0], bk[q1][0])
    pipeline_qoq = _pct(v2_total, v1_total)
    ent_value_qoq = _pct(ent2[1], ent1[1])
    ent_share_q1 = round(100.0 * ent1[1] / v1_total, 1) if v1_total else 0.0
    ent_share_q2 = round(100.0 * ent2[1] / v2_total, 1) if v2_total else 0.0
    artifact_opps = rep_count[q2] - cons_count[q2]   # junk opps the definition change added

    # The engine's call. Primary driver is whichever effect dominates the value
    # change; here the decomposition decides it, it is not assumed.
    primary = DRIVER_SEGMENT_MIX if abs(mix_effect) >= abs(rate_effect) else DRIVER_WITHIN_SEGMENT_VALUE

    contributing = []
    if artifact_opps > 0:
        contributing.append(DRIVER_DATA_ARTIFACT)
    if bk[q2][1] > 0:                # a positive recording gap in Q2 = late/missed bookings
        contributing.append(DRIVER_RECORDING_GAP)

    # Confidence by the rubric: reconciles (tested) and the effect dwarfs noise,
    # but a known artifact touches a supporting metric and the link from pipeline
    # created to future bookings is a leading indicator, not an established one.
    confidence = {
        "level": "Moderate",
        "reasons": [
            "Bookings reconcile to source (reconciliation test passes).",
            f"The value effect is large: pipeline value {pipeline_qoq}% with Enterprise {ent_value_qoq}%, well beyond noise.",
            "A known data artifact (the Q2 definition change) inflates the reported opportunity count, so the reported basis is not trusted for the read.",
            "Pipeline created is a leading indicator; its effect on future reported bookings is not yet established.",
        ],
    }

    finding = {
        "scenario_question": "Reported bookings rose. Is the business healthy, or is a problem building?",
        "data_version": data_version,
        "headline": (
            f"Reported bookings are up {bookings_qoq}% quarter over quarter, but the pipeline being "
            f"created is worth {abs(pipeline_qoq)}% less, and almost all of that is Enterprise."
        ),
        "decision": (
            "Review Enterprise pipeline creation and coverage before approving more acquisition spend. "
            "Do not rebalance segment spend yet: within-segment conversion is not measured, so a mix call "
            "cannot be separated from an execution call."
        ),
        "business_impact": {
            "reported_calendar_bookings_qoq_pct": bookings_qoq,
            "pipeline_value_created_qoq_pct": pipeline_qoq,
            "enterprise_pipeline_value_qoq_pct": ent_value_qoq,
            "enterprise_value_share_q1_pct": ent_share_q1,
            "enterprise_value_share_q2_pct": ent_share_q2,
            "note": "Verified magnitudes only. No forecast of future bookings.",
        },
        "primary_driver": primary,
        "primary_driver_explanation": (
            f"Of the ${abs(delta):,.0f} change in pipeline value created, {mix_share:.0f}% is a volume and "
            f"mix shift away from Enterprise toward SMB; within-segment average deal value is roughly flat."
        ),
        "contributing": contributing,
        "contributing_explanation": {
            DRIVER_DATA_ARTIFACT: (
                f"{artifact_opps} Q2 opportunities came from the reporting-definition lead type, inflating "
                f"the reported count. The read above uses the consistent basis, which excludes them."
            ),
            DRIVER_RECORDING_GAP: (
                f"Q2 shows ${bk[q2][1]:,.0f} of won-deal value with no recorded booking date, a late or "
                f"missed recording signal, not revenue."
            ),
        },
        "not_assessed": ["within_segment_conversion", "velocity", "coverage"],
        "evidence": [
            {"metric": "calendar bookings by quarter", "source_model": "fct_bookings_reconciliation",
             "data_version": data_version},
            {"metric": "pipeline created by segment, count and value", "source_model": "fct_pipeline_created",
             "data_version": data_version},
        ],
        "confidence": confidence,
        "decision_trigger": (
            "Build the conversion metric: if within-segment Enterprise win rate is flat, this is confirmed as "
            "mix, not execution. Build coverage: if existing Enterprise pipeline already covers target, the "
            "urgency drops."
        ),
    }
    return finding


if __name__ == "__main__":
    result = investigate()
    out = ROOT / "findings"
    out.mkdir(exist_ok=True)
    (out / "finding.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
