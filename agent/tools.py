#!/usr/bin/env python3
"""
Tool catalog for the investigation agent.

Each mart is exposed as a named, described, zero-argument tool that returns rows
as plain JSON-safe dicts. This is the only data surface the agent may touch: the
clean, tested, reconciled marts, the same layer the scripted engine reads. The
catalog has no path to the sealed truth or the scenario parameters, so an agent
driven by it cannot see the answer it is meant to find.

A deterministic planner and a model planner both drive this one catalog, so the
agent's reasoning swaps out without touching data access.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
from decimal import Decimal
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parent.parent


def _connect():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        user=os.environ.get("PGUSER", "gtm"),
        password=os.environ.get("PGPASSWORD", "gtm"),
        dbname=os.environ.get("PGDATABASE", "gtm"),
    )


def _jsonable(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (_dt.date, _dt.datetime)):
        return v.isoformat()
    return v


def _rows(sql: str) -> list[dict]:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(sql)
    cols = [d[0] for d in cur.description]
    rows = [{c: _jsonable(v) for c, v in zip(cols, r)} for r in cur.fetchall()]
    conn.close()
    return rows


# --- the tools -------------------------------------------------------------

def data_version() -> dict:
    """The dataset manifest, including data_version. Every claim the agent makes
    must be tagged with this version."""
    return json.loads((ROOT / "data" / "manifest.json").read_text())


def bookings_reconciliation() -> list[dict]:
    return _rows("select * from analytics.fct_bookings_reconciliation order by quarter")


def pipeline_created() -> list[dict]:
    return _rows("select * from analytics.fct_pipeline_created order by quarter, segment")


def conversion() -> list[dict]:
    return _rows("select * from analytics.fct_conversion order by quarter, segment")


def coverage() -> list[dict]:
    return _rows("select * from analytics.fct_coverage order by segment")


def velocity() -> list[dict]:
    return _rows("select * from analytics.fct_velocity order by quarter, segment, stage")


def data_quality() -> list[dict]:
    return _rows("select * from analytics.fct_data_quality order by entity, dq_reason")


def forecast_backtest() -> dict:
    """Maturation-curve forecast of each cohort's final conversion, backtested
    against actual. The forward read with no fixed window."""
    from forecast.maturation import backtest
    return backtest()


def decision_economics() -> dict:
    """Value per lead by segment, the dollar cost of the mix shift at constant
    volume, and the reallocation break-even. Prices the decision."""
    from decision.economics import economics
    return economics()


# Registry the planners read. description is written for a model choosing tools;
# input_schema is empty because every tool is a zero-argument read.
TOOLS = [
    {"name": "data_version",
     "description": "Dataset manifest with data_version. Call first; tag every claim with this version.",
     "fn": data_version},
    {"name": "bookings_reconciliation",
     "description": "Reported bookings reconciled to source by quarter: calendar_bookings (finance view), "
                    "won_amount_by_close (CRM view), and recording_gap between them.",
     "fn": bookings_reconciliation},
    {"name": "pipeline_created",
     "description": "New pipeline by quarter and segment on a consistent lead definition: opps_created and "
                    "pipeline_value. The leading indicator of demand.",
     "fn": pipeline_created},
    {"name": "conversion",
     "description": "Within-segment conversion by quarter and segment: lead_to_opp_rate and the matured "
                    "win_rate. Flat within-segment win rate means a decline is mix, not execution.",
     "fn": conversion},
    {"name": "coverage",
     "description": "Open pipeline by segment as of the vantage date, a forward read. The target it is "
                    "measured against is a separate customer input, not in this data.",
     "fn": coverage},
    {"name": "velocity",
     "description": "Median and p75 days in each stage by quarter and segment. A second execution check: "
                    "flat stage times mean deals are not stalling.",
     "fn": velocity},
    {"name": "data_quality",
     "description": "Data-quality anomalies caught and quarantined before the marts, by entity and reason. "
                    "Confirms the numbers were computed on clean records.",
     "fn": data_quality},
    {"name": "forecast_backtest",
     "description": "Maturation-curve forecast of each cohort's final conversion, backtested against actual. "
                    "The forward read that needs no fixed maturity window.",
     "fn": forecast_backtest},
    {"name": "decision_economics",
     "description": "Value per lead by segment, the dollar cost of the Q2 mix shift at constant lead volume, "
                    "and the reallocation break-even. Turns the diagnosis into a priced decision.",
     "fn": decision_economics},
]

TOOLS_BY_NAME = {t["name"]: t for t in TOOLS}


def run_tool(name: str) -> object:
    """Call a tool by name. The planners go through here so every data read is in
    one place and can be logged or replayed."""
    if name not in TOOLS_BY_NAME:
        raise KeyError(f"unknown tool: {name}")
    return TOOLS_BY_NAME[name]["fn"]()


if __name__ == "__main__":
    for t in TOOLS:
        result = run_tool(t["name"])
        n = len(result) if isinstance(result, list) else 1
        print(f"{t['name']:>24}: {n} row(s)")
