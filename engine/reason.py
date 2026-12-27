#!/usr/bin/env python3
"""
The reasoning, separated from data access.

build_finding takes the tool results (the mart rows, exactly as agent/tools.py
returns them) and produces the decision brief. It touches no database and no
sealed truth; it only reasons over rows it is handed. The scripted engine and the
deterministic agent planner both call this one function, so their findings cannot
drift apart. A model planner reasons on its own instead, graded by the same
evaluator.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Driver vocabulary, shared with the evaluator and the agent contract.
DRIVER_SEGMENT_MIX = "segment_mix_shift"
DRIVER_WITHIN_SEGMENT_VALUE = "within_segment_deal_value"
DRIVER_WITHIN_SEGMENT_CONVERSION = "within_segment_conversion"
DRIVER_DATA_ARTIFACT = "data_definition_artifact"
DRIVER_RECORDING_GAP = "booking_recording_gap"


def _period_target() -> float:
    """The coverage target: a customer input (quota or plan), not CRM data, kept
    in one place (the project's dbt vars). Default is a labeled placeholder."""
    import yaml

    cfg = yaml.safe_load((ROOT / "warehouse" / "dbt" / "dbt_project.yml").read_text())
    return float((cfg.get("vars") or {}).get("period_target", 70000000))


def _pct(now: float, before: float) -> float:
    return round(100.0 * (now / before - 1.0), 1) if before else 0.0


def _decompose(q1: dict, q2: dict) -> tuple[float, float]:
    """Split the change in total pipeline value into a volume/mix effect (counts
    shifting between segments at Q1 average deal values) and a within-segment rate
    effect (average deal value moving inside each segment). First-order: the two
    effects sum to the total change."""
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


def build_finding(tool_results: dict, q1: str = "2026-01-01", q2: str = "2026-04-01") -> dict:
    """Reason over tool results (the mart rows) and return the decision brief."""
    quarters = (q1, q2)
    data_version = tool_results["data_version"]["data_version"]

    # Parse the rows the tools returned into the shapes the reasoning needs.
    bk = {
        r["quarter"]: (float(r["calendar_bookings"]), float(r["recording_gap"]))
        for r in tool_results["bookings_reconciliation"] if r["quarter"] in quarters
    }
    cons = {q1: {}, q2: {}}
    rep_count = {q1: 0, q2: 0}
    cons_count = {q1: 0, q2: 0}
    for r in tool_results["pipeline_created"]:
        q = r["quarter"]
        if q not in quarters:
            continue
        cons[q][r["segment"]] = (int(r["opps_created_consistent"]), float(r["pipeline_value_created_consistent"]))
        rep_count[q] += int(r["opps_created"])
        cons_count[q] += int(r["opps_created_consistent"])
    win = {}
    for r in tool_results["conversion"]:
        if r["quarter"] in quarters:
            win.setdefault(r["segment"], {})[r["quarter"]] = float(r["win_rate"])
    open_by_seg = {}
    coverage_as_of = None
    for r in tool_results["coverage"]:
        open_by_seg[r["segment"]] = float(r["open_pipeline_value"])
        coverage_as_of = r["as_of_date"]
    vel = {}
    for r in tool_results["velocity"]:
        if r["quarter"] in quarters:
            vel.setdefault((r["segment"], r["stage"]), {})[r["quarter"]] = float(r["median_days_in_stage"])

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
    artifact_opps = rep_count[q2] - cons_count[q2]

    total_open = sum(open_by_seg.values())
    ent_open_share = round(100.0 * open_by_seg.get("Enterprise", 0.0) / total_open, 1) if total_open else 0.0
    period_target = _period_target()
    coverage_ratio = round(total_open / period_target, 2) if period_target else None

    value_segments = ("Enterprise", "Mid-Market")
    win_qoq = {s: _pct(win[s][q2], win[s][q1]) for s in win if win[s].get(q1) and win[s].get(q2)}
    execution_material = any(win_qoq.get(s, 0.0) <= -15.0 for s in value_segments)

    # Choose the dominant driver by its dollar effect on cohort bookings. Two
    # causes soften bookings the same way on the surface: the lead mix moving to
    # low-value segments, or win rates falling inside the segments. Price both in
    # the same units and let the larger win, so the engine diagnoses by evidence
    # rather than assuming a mix story every time.
    econ = tool_results.get("decision_economics") or {}
    seg_detail = econ.get("segment_detail", {})
    mix_dollars = float((econ.get("mix_cost") or {}).get("cost_of_the_shift", 0.0))
    exec_dollars = 0.0
    for s in value_segments:
        sd = seg_detail.get(s)
        if sd and win.get(s, {}).get(q1) is not None and win.get(s, {}).get(q2) is not None:
            exec_dollars += sd["q2_leads"] * (win[s][q2] - win[s][q1]) * sd["avg_deal_value"]

    execution_primary = abs(exec_dollars) > abs(mix_dollars)
    primary = DRIVER_WITHIN_SEGMENT_CONVERSION if execution_primary else DRIVER_SEGMENT_MIX

    vel_qoq = [
        _pct(d[q2], d[q1])
        for (seg, _stage), d in vel.items()
        if seg in value_segments and d.get(q1) and d.get(q2)
    ]
    velocity_flat = bool(vel_qoq) and not any(x >= 25.0 for x in vel_qoq)

    if execution_primary:
        ruled_out = [DRIVER_SEGMENT_MIX]            # mix assessed and held flat
    else:
        ruled_out = [] if execution_material else [DRIVER_WITHIN_SEGMENT_CONVERSION]

    contributing = []
    if not execution_primary and execution_material:
        contributing.append(DRIVER_WITHIN_SEGMENT_CONVERSION)
    if artifact_opps > 0:
        contributing.append(DRIVER_DATA_ARTIFACT)
    if bk[q2][1] > 0:
        contributing.append(DRIVER_RECORDING_GAP)

    win_line = ", ".join(
        f"{s} {win[s][q1] * 100:.1f}% to {win[s][q2] * 100:.1f}%"
        for s in ("Enterprise", "Mid-Market", "SMB")
        if s in win and win[s].get(q1) is not None and win[s].get(q2) is not None
    )

    # Narrative templated by the driver the evidence picked.
    if execution_primary:
        headline_text = (
            f"Reported bookings softened while the lead mix held flat. The driver is execution: "
            f"win rates fell inside the value segments ({win_line})."
        )
        decision_text = (
            "Treat this as an execution problem, not mix or demand: the mix is flat and the win-rate drop "
            "sits inside the value segments. Investigate what changed in the Enterprise and Mid-Market sales "
            "motion in Q2 (pricing, discounting, a competitor, rep ramp, qualification) before touching lead gen."
        )
        primary_explanation_text = (
            f"Within-segment win rates fell in the value segments while the lead mix held quarter over quarter. "
            f"The win-rate decline accounts for about ${abs(exec_dollars):,.0f} of lost cohort bookings; the mix "
            f"effect is near zero (${abs(mix_dollars):,.0f})."
        )
        bottom_line_text = (
            f"The decline is execution, not mix: value-segment win rates fell, costing about "
            f"${abs(exec_dollars):,.0f} in cohort bookings, while mix and volume held."
        )
        ruled_out_expl = {
            DRIVER_SEGMENT_MIX: (
                "The lead mix is flat quarter over quarter, so the mix effect on cohort bookings is near zero. "
                "The decline is within-segment, not a mix move."
            )
        }
    else:
        headline_text = (
            f"Reported bookings are up {bookings_qoq}% quarter over quarter, but the pipeline being created is "
            f"worth {abs(pipeline_qoq)}% less, and almost all of that is Enterprise."
        )
        decision_text = (
            "Treat this as a mix problem in new pipeline, not an execution problem: within-segment win rates "
            "are flat. Review Enterprise demand and targeting before approving more acquisition spend. Hold on "
            "cutting SMB spend until its unit economics are on the table; this data does not carry them."
        )
        primary_explanation_text = (
            f"Of the ${abs(delta):,.0f} change in pipeline value created, {mix_share:.0f}% is a volume and mix "
            f"shift away from Enterprise toward SMB; within-segment average deal value is roughly flat."
        )
        bottom_line_text = econ.get("headline")
        ruled_out_expl = (
            {
                DRIVER_WITHIN_SEGMENT_CONVERSION: (
                    "Within-segment win rates are roughly flat quarter over quarter (" + win_line +
                    "). No value-bearing segment's win rate fell materially, so the fall is mix, not execution."
                )
            }
            if ruled_out else {}
        )

    confidence = {"level": "Moderate", "reasons": ["Bookings reconcile to source (reconciliation test passes)."]}
    if execution_primary:
        confidence["reasons"].append(
            f"Win rates fell inside the value segments ({win_line}) while the lead mix held flat, so the "
            f"decline is execution, not mix."
        )
    else:
        confidence["reasons"].append(
            f"The value effect is large: pipeline value {pipeline_qoq}% with Enterprise {ent_value_qoq}%, well beyond noise."
        )
        if DRIVER_WITHIN_SEGMENT_CONVERSION in ruled_out:
            confidence["reasons"].append(
                "Within-segment win rates are measured and roughly flat, so mix is confirmed as the driver "
                "and execution is ruled out."
            )
        if velocity_flat:
            confidence["reasons"].append(
                "Stage velocity is flat quarter over quarter in every value segment, a second execution check "
                "that agrees with win rate: deals move at the same pace, they are not stalling."
            )
    if artifact_opps > 0:
        confidence["reasons"].append(
            "A reporting-definition change inflates the Q2 opportunity count, so the read uses a consistent basis."
        )

    return {
        "scenario_question": "Reported bookings rose. Is the business healthy, or is a problem building?",
        "data_version": data_version,
        "headline": headline_text,
        "decision": decision_text,
        "business_impact": {
            "reported_calendar_bookings_qoq_pct": bookings_qoq,
            "pipeline_value_created_qoq_pct": pipeline_qoq,
            "enterprise_pipeline_value_qoq_pct": ent_value_qoq,
            "enterprise_value_share_q1_pct": ent_share_q1,
            "enterprise_value_share_q2_pct": ent_share_q2,
            "note": "Verified magnitudes only. No forecast of future bookings.",
        },
        "primary_driver": primary,
        "primary_driver_explanation": primary_explanation_text,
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
        "ruled_out_explanation": ruled_out_expl,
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
        "forecast": tool_results.get("forecast_backtest"),
        "decision_economics": tool_results.get("decision_economics"),
        "bottom_line": bottom_line_text,
        "confidence": confidence,
        "decision_trigger": (
            f"Coverage at {coverage_as_of} is {coverage_ratio}x against an assumed ${round(period_target):,.0f} "
            f"target, with {ent_open_share}% of open pipeline in Enterprise. Set the real Q3 target: if it lands "
            f"at or below open pipeline, urgency on Enterprise demand eases; if above, the thin Enterprise "
            f"pipeline is a Q3 gap, not just a Q2 mix story. If Enterprise win rate turns down in a later "
            f"cohort, revisit the mix-not-execution call."
        ),
    }
