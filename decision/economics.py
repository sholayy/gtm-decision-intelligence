#!/usr/bin/env python3
"""
Decision economics: turn the diagnosis into a priced decision.

The diagnosis says the Q2 lead mix moved from Enterprise to SMB with flat
within-segment conversion. That is a money problem only if a lead is worth
different amounts by segment, so this starts there: value per lead = final
conversion x average won-deal value, per segment. Then it prices the shift by
holding Q2 lead volume constant and swapping the Q2 segment mix for Q1's, which
isolates the dollar cost of the mix move. Finally it states the reallocation
break-even in real dollars.

Costs (cost per lead, CAC, margin) are not in the six source tables, so the spend
decision is expressed against the computed value premium, never an invented CAC.

Reads clean rows only (int_*_clean); never the sealed truth.

Run:  python -m decision.economics
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parent.parent
SEGMENTS = ("Enterprise", "Mid-Market", "SMB")


def _connect():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        user=os.environ.get("PGUSER", "gtm"),
        password=os.environ.get("PGPASSWORD", "gtm"),
        dbname=os.environ.get("PGDATABASE", "gtm"),
    )


def _rows():
    sql = """
        with leads as (
            select l.lead_id, l.segment,
                   date_trunc('quarter', l.created_at)::date as cohort
            from analytics.int_leads_clean l
        ),
        joined as (
            select le.segment, le.cohort, le.lead_id,
                   (o.is_won and o.closed_at is not null) as won,
                   o.amount
            from leads le
            left join analytics.int_opportunities_clean o on o.lead_id = le.lead_id
        )
        select segment, cohort,
               count(*)                                   as leads,
               sum(case when won then 1 else 0 end)       as wins,
               avg(case when won then amount end)         as avg_deal_value
        from joined
        group by segment, cohort
    """
    conn = _connect()
    cur = conn.cursor()
    cur.execute(sql)
    cols = [d[0] for d in cur.description]
    out = [dict(zip(cols, r)) for r in cur.fetchall()]
    conn.close()
    return out


def economics(q1: str = "2026-01-01", q2: str = "2026-04-01") -> dict:
    rows = _rows()
    by = {(str(r["cohort"]), r["segment"]): r for r in rows}

    seg_econ = {}
    for s in SEGMENTS:
        r2 = by.get((q2, s))
        if not r2 or not r2["leads"]:
            continue
        conv = r2["wins"] / r2["leads"]
        adv = float(r2["avg_deal_value"] or 0.0)
        seg_econ[s] = {
            "q2_leads": int(r2["leads"]),
            "conversion_pct": round(100 * conv, 2),
            "avg_deal_value": round(adv),
            "value_per_lead": round(conv * adv),
        }

    q1_leads = {s: int(by[(q1, s)]["leads"]) for s in SEGMENTS if (q1, s) in by}
    q1_total = sum(q1_leads.values())
    q2_total = sum(seg_econ[s]["q2_leads"] for s in seg_econ)

    # eventual revenue of the Q2 cohort: actual mix vs Q1 mix, same total volume
    r_actual = sum(seg_econ[s]["q2_leads"] * seg_econ[s]["value_per_lead"] for s in seg_econ)
    r_held = sum(
        (q2_total * (q1_leads.get(s, 0) / q1_total)) * seg_econ[s]["value_per_lead"]
        for s in seg_econ
    )
    cost_of_shift = r_held - r_actual

    vpl_ent = seg_econ.get("Enterprise", {}).get("value_per_lead", 0)
    vpl_smb = seg_econ.get("SMB", {}).get("value_per_lead", 0)
    value_premium = vpl_ent - vpl_smb

    # Execution effect: bookings lost to the within-segment win-rate change, at
    # constant mix and volume. The counterpart to the mix cost, in the same units,
    # so the brief can show whichever one is the real money problem this quarter.
    value_segments = ("Enterprise", "Mid-Market")
    execution_cost = 0.0
    for s in value_segments:
        r1, r2 = by.get((q1, s)), by.get((q2, s))
        if r1 and r2 and r1["leads"] and r2["leads"] and s in seg_econ:
            conv1, conv2 = r1["wins"] / r1["leads"], r2["wins"] / r2["leads"]
            execution_cost += r2["leads"] * (conv2 - conv1) * seg_econ[s]["avg_deal_value"]
    execution_cost = round(execution_cost)
    dominant = "execution" if abs(execution_cost) > abs(cost_of_shift) else "mix"

    vpl_line = (
        f"An Enterprise lead is worth ${vpl_ent:,.0f} and an SMB lead ${vpl_smb:,.0f}, "
        f"about {round(vpl_ent / vpl_smb, 1)}x."
    )
    if dominant == "execution":
        headline = (
            f"{vpl_line} The money problem this quarter is execution: win rates fell in the value segments, "
            f"costing about ${abs(execution_cost):,.0f} in eventual bookings at flat mix and volume."
        )
    else:
        headline = (
            f"{vpl_line} The Q2 mix shift toward SMB is tracking to cost ${cost_of_shift:,.0f} in eventual "
            f"bookings at the same lead volume."
        )

    return {
        "headline": headline,
        "dominant_effect": dominant,
        "value_per_lead": {s: seg_econ[s]["value_per_lead"] for s in seg_econ},
        "segment_detail": seg_econ,
        "mix_cost": {
            "q2_cohort_revenue_actual_mix": round(r_actual),
            "q2_cohort_revenue_held_at_q1_mix": round(r_held),
            "cost_of_the_shift": round(cost_of_shift),
            "method": "Q2 lead volume held constant; only the segment mix is swapped to Q1's. Isolates the mix move.",
        },
        "execution_cost": {
            "bookings_lost_to_winrate_change": execution_cost,
            "q2_cohort_revenue_actual": round(r_actual),
            "q2_cohort_revenue_at_q1_winrates": round(r_actual - execution_cost),
            "method": "Mix and volume held constant; only the within-segment win rate changes. Isolates execution.",
        },
        "reallocation_break_even": {
            "value_premium_enterprise_over_smb": round(value_premium),
            "rule": (
                f"Shifting demand-gen spend from SMB to Enterprise pays as long as an Enterprise lead "
                f"costs no more than ${value_premium:,.0f} extra over an SMB lead. Supply your segment "
                f"cost-per-lead to turn this into a yes or no; it is not in the CRM data."
            ),
        },
        "the_risk_that_flips_it": (
            "This recommendation inverts if SMB's real value per lead is higher than modeled, for example "
            "if SMB deals expand or renew at rates this data does not capture, or if Enterprise cost per lead "
            "exceeds the value premium above. Get segment cost-per-lead and post-sale expansion before committing."
        ),
    }


if __name__ == "__main__":
    report = economics()
    out = ROOT / "findings"
    out.mkdir(exist_ok=True)
    (out / "decision_economics.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
