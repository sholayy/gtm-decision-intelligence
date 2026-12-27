#!/usr/bin/env python3
"""
Maturation-curve forecasting: the survival-analysis answer to the fixed-window
problem.

Instead of picking a maturity window and discarding cohorts younger than it, this
learns how a cohort's wins arrive over time from older, fully-closed cohorts (the
maturation curve), then forecasts a young cohort's final conversion by dividing
what it has booked so far by the fraction of its wins the curve says should be in
by now. No cutoff, and the forecast comes with a backtest: stand at a date when
the Q2 cohort was still immature, forecast its final conversion, and compare to
what actually happened once every deal closed.

Reads clean rows only (int_*_clean); never the sealed truth.

Run:  python -m forecast.maturation
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2

ROOT = Path(__file__).resolve().parent.parent
Q1, Q2 = pd.Timestamp("2026-01-01"), pd.Timestamp("2026-04-01")
AS_OF = pd.Timestamp("2026-06-30")   # end of Q2: forecast its final outcome from here
SEGMENTS = ("Enterprise", "Mid-Market", "SMB")


def _connect():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        user=os.environ.get("PGUSER", "gtm"),
        password=os.environ.get("PGPASSWORD", "gtm"),
        dbname=os.environ.get("PGDATABASE", "gtm"),
    )


def _load() -> pd.DataFrame:
    """One row per lead: segment, lead_created, and days_to_win (NaN if the lead
    never produced a won deal). Read from the clean, quarantined layer."""
    sql = """
        select l.lead_id, l.segment, l.created_at as lead_created,
               o.closed_at, o.is_won
        from analytics.int_leads_clean l
        left join analytics.int_opportunities_clean o on o.lead_id = l.lead_id
    """
    conn = _connect()
    cur = conn.cursor()
    cur.execute(sql)
    df = pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])
    conn.close()
    df["lead_created"] = pd.to_datetime(df["lead_created"])
    df["closed_at"] = pd.to_datetime(df["closed_at"])
    won = (df["is_won"] == True) & df["closed_at"].notna()  # noqa: E712  NaN-safe, no downcast warning
    df["won"] = won
    df["days_to_win"] = np.where(won, (df["closed_at"] - df["lead_created"]).dt.days, np.nan)
    df["cohort"] = df["lead_created"].dt.to_period("Q").dt.start_time
    # one row per lead; a lead maps to at most one won opp in this data
    return df.sort_values("won").drop_duplicates("lead_id", keep="last")


def maturation_curve(train: pd.DataFrame, segment: str):
    """Sorted days_to_win of the training cohort's wins for this segment. The
    curve F(age) is the fraction of those at or below a given age."""
    d = train[(train["segment"] == segment) & train["won"]]["days_to_win"].to_numpy()
    return np.sort(d)


def _fraction_matured(curve: np.ndarray, age: float) -> float:
    if len(curve) == 0:
        return 1.0
    return float(np.searchsorted(curve, age, side="right") / len(curve))


def forecast_segment(train: pd.DataFrame, target: pd.DataFrame, segment: str, as_of: pd.Timestamp) -> dict:
    curve = maturation_curve(train, segment)
    seg = target[(target["segment"] == segment) & (target["lead_created"] <= as_of)].copy()
    n_leads = len(seg)
    if n_leads == 0:
        return {}
    ages = (as_of - seg["lead_created"]).dt.days.to_numpy()
    expected_fraction = float(np.mean([_fraction_matured(curve, a) for a in ages]))
    observed_wins = int(((seg["won"]) & (seg["days_to_win"] <= (as_of - seg["lead_created"]).dt.days)).sum())
    realized_wins = int(seg["won"].sum())  # every deal has closed, so this is the final truth
    forecast_wins = observed_wins / expected_fraction if expected_fraction else float("nan")
    return {
        "segment": segment,
        "leads": n_leads,
        "pct_matured_at_as_of": round(100 * expected_fraction, 1),
        "observed_conv_at_as_of_pct": round(100 * observed_wins / n_leads, 2),
        "forecast_final_conv_pct": round(100 * forecast_wins / n_leads, 2),
        "realized_final_conv_pct": round(100 * realized_wins / n_leads, 2),
        "forecast_error_pct_points": round(100 * (forecast_wins - realized_wins) / n_leads, 2),
    }


def backtest(as_of: pd.Timestamp = AS_OF) -> dict:
    df = _load()
    train = df[df["cohort"] == Q1]    # older, fully matured cohort teaches the curve
    target = df[df["cohort"] == Q2]   # forecast this one as of as_of, then check it
    rows = [forecast_segment(train, target, s, as_of) for s in SEGMENTS]
    rows = [r for r in rows if r]
    return {"as_of": str(as_of.date()), "trained_on": "Q1 2026", "forecast_for": "Q2 2026", "by_segment": rows}


if __name__ == "__main__":
    report = backtest()
    out = ROOT / "findings"
    out.mkdir(exist_ok=True)
    (out / "forecast_backtest.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
