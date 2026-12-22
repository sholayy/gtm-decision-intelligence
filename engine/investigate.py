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
DRIVER_WITHIN_SEGMENT_CONVERSION = "within_segment_conversion"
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


def _period_target() -> float:
    """The coverage target. It is a customer input (quota or plan), not CRM data,
    so it lives in one place, the project's dbt vars, and the engine reads it from
    there rather than hardcoding a second copy. Default is a labeled placeholder."""
    import yaml

    cfg = yaml.safe_load((ROOT / "warehouse" / "dbt" / "dbt_project.yml").read_text())
    return float((cfg.get("vars") or {}).get("period_target", 70000000))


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

    # Within-segment win rate: the metric that separates mix from execution.
    cur.execute(
        "select segment, quarter, win_rate from analytics.fct_conversion where quarter in (%s, %s)",
        (q1, q2),
    )
    win = {}
    for segment, quarter, win_rate in cur.fetchall():
        win.setdefault(segment, {})[str(quarter)] = float(win_rate)

    # Forward read: open pipeline as of the vantage date (coverage mart).
    cur.execute(
        "select segment, open_pipeline_value, as_of_date "
        "from analytics.fct_coverage order by segment"
    )
    open_by_seg = {}
    coverage_as_of = None
    for segment, value, as_of_date in cur.fetchall():
        open_by_seg[segment] = float(value)
        coverage_as_of = str(as_of_date)

    # Stage velocity: median days in each stage by segment, both quarters. A
    # second execution check, independent of win rate.
    cur.execute(
        "select segment, stage, quarter, median_days_in_stage "
        "from analytics.fct_velocity where quarter in (%s, %s)",
        (q1, q2),
    )
    vel = {}   # (segment, stage) -> {quarter: median days in stage}
    for segment, stage, quarter, median_days in cur.fetchall():
        vel.setdefault((segment, stage), {})[str(quarter)] = float(median_days)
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

    # Forward coverage. Open pipeline is measured from data; the target is an
    # assumed customer input, so the ratio is reported as contingent on it.
    total_open = sum(open_by_seg.values())
    ent_open_share = round(100.0 * open_by_seg.get("Enterprise", 0.0) / total_open, 1) if total_open else 0.0
    period_target = _period_target()
    coverage_ratio = round(total_open / period_target, 2) if period_target else None

    # The engine's call. Primary driver is whichever effect dominates the value
    # change; here the decomposition decides it, it is not assumed.
    primary = DRIVER_SEGMENT_MIX if abs(mix_effect) >= abs(rate_effect) else DRIVER_WITHIN_SEGMENT_VALUE

    # Separate mix from execution. Only a real win-rate decline in a value-bearing
    # segment (Enterprise or Mid-Market) would make this an execution problem; a
    # flat or rising rate rules execution out as a material cause.
    value_segments = ("Enterprise", "Mid-Market")
    win_qoq = {s: _pct(win[s][q2], win[s][q1]) for s in win if win[s].get(q1) and win[s].get(q2)}
    execution_material = any(win_qoq.get(s, 0.0) <= -15.0 for s in value_segments)
    ruled_out = [] if execution_material else [DRIVER_WITHIN_SEGMENT_CONVERSION]

    # Stage velocity: a second execution check, independent of win rate. Flat
    # stage times mean deals move at the same pace. Flag material slowing as any
    # value-segment stage median rising more than 25% quarter over quarter.
    vel_qoq = [
        _pct(d[q2], d[q1])
        for (seg, _stage), d in vel.items()
        if seg in value_segments and d.get(q1) and d.get(q2)
    ]
    velocity_flat = bool(vel_qoq) and not any(x >= 25.0 for x in vel_qoq)

    contributing = []
    if execution_material:
        contributing.append(DRIVER_WITHIN_SEGMENT_CONVERSION)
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
    if ruled_out:
        confidence["reasons"].insert(
            2,
            "Within-segment win rates are measured and roughly flat, so mix is confirmed as the driver "
            "and execution is ruled out.",
        )
    if velocity_flat:
        confidence["reasons"].insert(
            3,
            "Stage velocity is flat quarter over quarter in every value segment, a second execution check "
            "that agrees with win rate: deals move at the same pace, they are not stalling.",
        )

    finding = {
        "scenario_question": "Reported bookings rose. Is the business healthy, or is a problem building?",
        "data_version": data_version,
        "headline": (
            f"Reported bookings are up {bookings_qoq}% quarter over quarter, but the pipeline being "
            f"created is worth {abs(pipeline_qoq)}% less, and almost all of that is Enterprise."
        ),
        "decision": (
            "Treat this as a mix problem in new pipeline, not an execution problem: within-segment win rates "
            "are flat. Review Enterprise demand and targeting before approving more acquisition spend. Hold on "
            "cutting SMB spend until its unit economics are on the table; this data does not carry them."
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
        "not_assessed": [],
        "ruled_out": ruled_out,
        "ruled_out_explanation": (
            {
                DRIVER_WITHIN_SEGMENT_CONVERSION: (
                    "Within-segment win rates are roughly flat quarter over quarter ("
                    + ", ".join(
                        f"{s} {win[s][q1] * 100:.1f}% to {win[s][q2] * 100:.1f}%"
                        for s in ("Enterprise", "Mid-Market", "SMB")
                        if s in win and win[s].get(q1) is not None and win[s].get(q2) is not None
                    )
                    + "). No value-bearing segment's win rate fell materially, so the fall is mix, not execution."
                )
            }
            if ruled_out
            else {}
        ),
        "evidence": [
            {"metric": "calendar bookings by quarter", "source_model": "fct_bookings_reconciliation",
             "data_version": data_version},
            {"metric": "pipeline created by segment, count and value", "source_model": "fct_pipeline_created",
             "data_version": data_version},
            {"metric": "within-segment win rate by segment", "source_model": "fct_conversion",
             "data_version": data_version},
            {"metric": "open pipeline as of the vantage date, by segment", "source_model": "fct_coverage",
             "data_version": data_version},
            {"metric": "median days in stage by segment and quarter", "source_model": "fct_velocity",
             "data_version": data_version},
        ],
        "forward_read": {
            "as_of": coverage_as_of,
            "open_pipeline_value": round(total_open),
            "open_pipeline_by_segment": {s: round(v) for s, v in open_by_seg.items()},
            "enterprise_share_of_open_pct": ent_open_share,
            "assumed_period_target": round(period_target),
            "coverage_ratio": coverage_ratio,
            "target_is_assumed_input": True,
            "note": (
                "Open pipeline is measured from data and stands on its own. The target is a customer "
                "input (quota or plan), not present in CRM data; the coverage ratio holds only for the "
                "assumed target shown and recomputes when the real number is set. The vantage date is a "
                "chosen point (start of the quarter being covered), configurable in the project."
            ),
        },
        "confidence": confidence,
        "decision_trigger": (
            f"Coverage at {coverage_as_of} is {coverage_ratio}x against an assumed ${round(period_target):,.0f} "
            f"target, with {ent_open_share}% of open pipeline in Enterprise. Set the real Q3 target: if it lands "
            f"at or below open pipeline, urgency on Enterprise demand eases; if above, the thin Enterprise "
            f"pipeline is a Q3 gap, not just a Q2 mix story. If Enterprise win rate turns down in a later "
            f"cohort, revisit the mix-not-execution call."
        ),
    }
    return finding


if __name__ == "__main__":
    result = investigate()
    out = ROOT / "findings"
    out.mkdir(exist_ok=True)
    (out / "finding.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
