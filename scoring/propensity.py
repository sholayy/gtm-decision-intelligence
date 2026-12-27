#!/usr/bin/env python3
"""
Per-lead propensity model: the prescriptive layer on top of the diagnosis.

The economics layer says a lead is not a lead at the segment level (an Enterprise
lead is worth ~56x an SMB one). This pushes that one level down: it predicts each
lead's win probability from its observable attributes, multiplies by the segment's
average deal value, and gets an expected value per lead. That turns "the mix
shifted" into "fund these lead profiles, not those."

Honest limits of synthetic data. The generator builds wins from segment and
industry only, so this model can at best recover that structure. The point here
is the method and its calibration, not a real-world lift number: a model trained
on data we generated mostly re-learns the parameters we wrote. The one real test
it can pass is beating a segment-only baseline, which proves it found the
within-segment signal (industry) rather than parroting the segment average.

Trains on the fully-closed Q1 cohort and scores Q2, the realistic setup: learn
from deals that have resolved, rank the ones still coming in. Reads clean rows
only (int_*_clean, stg_accounts); never the sealed truth.

Run:  python -m scoring.propensity
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parent.parent
Q1_START = pd.Timestamp("2026-01-01")
Q2_START = pd.Timestamp("2026-04-01")

CATEGORICAL = ["segment", "industry", "channel", "lead_type"]
NUMERIC = ["log_employees"]


def _connect():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        user=os.environ.get("PGUSER", "gtm"),
        password=os.environ.get("PGPASSWORD", "gtm"),
        dbname=os.environ.get("PGDATABASE", "gtm"),
    )


def _query(sql: str) -> pd.DataFrame:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(sql)
    df = pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])
    conn.close()
    return df


def _load() -> pd.DataFrame:
    """One row per lead: observable features and whether it was ultimately won.
    Every deal in this snapshot has closed, so is_won is the final outcome."""
    df = _query("""
        select l.lead_id, l.segment, l.channel, l.lead_type, l.created_at,
               a.industry, a.employee_count,
               coalesce(o.is_won, false) as is_won
        from analytics.int_leads_clean l
        join analytics.stg_accounts a on a.account_id = l.account_id
        left join analytics.int_opportunities_clean o on o.lead_id = l.lead_id
    """)
    df["created_at"] = pd.to_datetime(df["created_at"])
    df["is_won"] = df["is_won"].astype(bool)
    df["log_employees"] = np.log1p(df["employee_count"].astype(float))
    df["cohort"] = df["created_at"].dt.to_period("Q").dt.start_time
    # a lead maps to at most one opp here; guard against any fan-out from the join
    return df.sort_values("is_won").drop_duplicates("lead_id", keep="last")


def _segment_deal_value() -> dict:
    """Average won-deal size by segment, from observed bookings-eligible wins."""
    v = _query("""
        select segment, avg(amount)::float as avg_amount
        from analytics.int_opportunities_clean
        where is_won group by segment
    """)
    return dict(zip(v["segment"], v["avg_amount"]))


def _model() -> Pipeline:
    pre = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
        ("num", "passthrough", NUMERIC),
    ])
    # Plain logistic regression: the coefficients stay readable as odds ratios,
    # which is the point for a lead-scoring model someone has to trust and act on.
    return Pipeline([("pre", pre), ("lr", LogisticRegression(max_iter=2000, C=1.0))])


def _clean_name(n: str) -> str:
    """cat__industry_Fintech -> industry=Fintech, splitting on the known column
    so multi-word columns like lead_type survive."""
    if n.startswith("cat__"):
        body = n[len("cat__"):]
        for col in CATEGORICAL:
            if body.startswith(col + "_"):
                return f"{col}={body[len(col) + 1:]}"
        return body
    return n.replace("num__", "")


def _odds_ratios(model: Pipeline, top: int = 6) -> dict:
    names = model.named_steps["pre"].get_feature_names_out()
    coefs = model.named_steps["lr"].coef_[0]
    clean = [_clean_name(n) for n in names]
    pairs = sorted(zip(clean, np.exp(coefs)), key=lambda x: x[1], reverse=True)
    fmt = lambda kv: {"feature": kv[0], "odds_ratio": round(float(kv[1]), 2)}
    return {"raises_win_odds_most": [fmt(p) for p in pairs[:top]],
            "lowers_win_odds_most": [fmt(p) for p in pairs[-top:][::-1]]}


def score() -> dict:
    df = _load()
    train = df[df["cohort"] == Q1_START]
    test = df[df["cohort"] == Q2_START].copy()
    if len(train) == 0 or len(test) == 0:
        raise SystemExit("need both a Q1 train cohort and a Q2 scoring cohort")

    model = _model()
    model.fit(train[CATEGORICAL + NUMERIC], train["is_won"])
    p_test = model.predict_proba(test[CATEGORICAL + NUMERIC])[:, 1]

    # Baseline that knows only the segment. If the full model does not beat it on
    # ranking (AUC), the extra features are noise and per-lead scoring is theater.
    base = _model()
    base.fit(train[["segment"]].assign(industry="_", channel="_", lead_type="_",
                                        log_employees=0.0)[CATEGORICAL + NUMERIC],
             train["is_won"])
    p_base = base.predict_proba(
        test[["segment"]].assign(industry="_", channel="_", lead_type="_",
                                 log_employees=0.0)[CATEGORICAL + NUMERIC])[:, 1]

    seg_val = _segment_deal_value()
    test["p_win"] = p_test
    test["p_base"] = p_base
    test["exp_value"] = test["p_win"] * test["segment"].map(seg_val)

    # Score the fit on test BEFORE reordering, so labels and predictions stay
    # aligned. AUC asks: ranked by predicted win, do winners sort to the top?
    auc_full = float(roc_auc_score(test["is_won"], test["p_win"]))
    auc_base = float(roc_auc_score(test["is_won"], test["p_base"]))
    brier_full = float(brier_score_loss(test["is_won"], test["p_win"]))

    # Prescriptive view: rank Q2 leads by expected value, into deciles (1 = best).
    test = test.sort_values("exp_value", ascending=False).reset_index(drop=True)
    test["decile"] = (np.floor(np.arange(len(test)) / len(test) * 10) + 1).astype(int)
    by_dec = test.groupby("decile").agg(
        leads=("lead_id", "size"),
        mean_exp_value=("exp_value", "mean"),
        actual_win_rate=("is_won", "mean"),
    ).reset_index()
    top_ev = float(by_dec.loc[by_dec["decile"] == 1, "mean_exp_value"].iloc[0])
    bot_ev = float(by_dec.loc[by_dec["decile"] == 10, "mean_exp_value"].iloc[0])
    top20_share = float(test.loc[test["decile"] <= 2, "exp_value"].sum()
                        / test["exp_value"].sum())

    # Name the best and worst actual profiles (segment + industry + channel) by
    # realized win rate, min 40 leads so it is not a small-sample fluke.
    prof = (test.groupby(["segment", "industry", "channel"])
            .agg(leads=("lead_id", "size"), win_rate=("is_won", "mean"),
                 exp_value=("exp_value", "mean")).reset_index())
    prof = prof[prof["leads"] >= 40].sort_values("exp_value", ascending=False)
    name = lambda r: f"{r['industry']} {r['segment']} via {r['channel']}"

    report = {
        "model": "logistic regression, trained on Q1 2026, scored on Q2 2026",
        "ranking_quality": {
            "auc_full_model": round(auc_full, 3),
            "auc_segment_only": round(auc_base, 3),
            "brier_full_model": round(brier_full, 4),
            "reads": "AUC above the segment-only baseline is the within-segment signal the model found.",
        },
        "what_moves_win_odds": _odds_ratios(model),
        "expected_value_per_lead": {
            "top_decile_mean": round(top_ev),
            "bottom_decile_mean": round(bot_ev),
            "top_over_bottom": round(top_ev / bot_ev, 1) if bot_ev else None,
            "share_of_value_in_top_20_pct": round(top20_share, 3),
        },
        "fund_these": [
            {"profile": name(r), "leads": int(r["leads"]),
             "win_rate_pct": round(100 * r["win_rate"], 1),
             "exp_value_per_lead": round(r["exp_value"])}
            for _, r in prof.head(3).iterrows()
        ],
        "starve_these": [
            {"profile": name(r), "leads": int(r["leads"]),
             "win_rate_pct": round(100 * r["win_rate"], 1),
             "exp_value_per_lead": round(r["exp_value"])}
            for _, r in prof.tail(3).iloc[::-1].iterrows()
        ],
        "decile_table": by_dec.to_dict(orient="records"),
        "caveat": ("Synthetic data: the generator builds wins from segment and "
                   "industry, so this proves the method and its calibration, not a "
                   "real-world lift. On real data the same pipeline would learn the "
                   "true drivers."),
    }
    return report


if __name__ == "__main__":
    report = score()
    out = ROOT / "findings"
    out.mkdir(exist_ok=True)
    (out / "propensity.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "decile_table"}, indent=2))
