#!/usr/bin/env python3
"""
Integrity scorer.

A second evaluator, for data quality rather than cause. It grades the integrity
layer against the sealed anomaly registry: of the anomalies the generator
planted, how many did the pipeline catch (recall), and did it flag anything that
was not planted (a false positive). Like the cause evaluator, it is allowed to
read the sealed truth; the integrity layer it grades is not.

Catching every planted anomaly is only half the bar. Flagging clean records as
junk would quietly drop real pipeline, so a false positive fails the verdict the
same way a miss does.

Run:  python -m evaluator.score_integrity   (reads the marts DB and _truth/)
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parent.parent

# dq_reason value -> (flagged model, id column). The reason strings match the
# registry's "type" field exactly, so the two sides compare directly.
CAUGHT_SOURCES = {
    "duplicate_lead":         ("analytics.int_leads_flagged",         "lead_id"),
    "out_of_order_timestamp": ("analytics.int_opportunities_flagged", "opportunity_id"),
    "orphan_booking":         ("analytics.int_bookings_flagged",      "booking_id"),
    "amount_mismatch":        ("analytics.int_bookings_flagged",      "booking_id"),
    "duplicate_booking":      ("analytics.int_bookings_flagged",      "booking_id"),
}

# registry "type" -> the id field naming the offending record in the registry
REGISTRY_ID_FIELD = {
    "duplicate_lead": "lead_id",
    "out_of_order_timestamp": "opportunity_id",
    "orphan_booking": "booking_id",
    "amount_mismatch": "booking_id",
    "duplicate_booking": "booking_id",
}


def _connect():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", ""),
        dbname=os.environ.get("PGDATABASE", "gtm"),
    )


def _caught(cur) -> dict[str, set]:
    caught: dict[str, set] = {}
    for reason, (model, id_col) in CAUGHT_SOURCES.items():
        cur.execute(f"select {id_col} from {model} where dq_reason = %s", (reason,))
        caught[reason] = {r[0] for r in cur.fetchall()}
    return caught


def score_integrity(truth_dir: Path = ROOT / "_truth") -> dict:
    registry = json.loads((Path(truth_dir) / "ground_truth.json").read_text())["anomaly_registry"]
    planted: dict[str, set] = {}
    for a in registry:
        t = a["type"]
        planted.setdefault(t, set()).add(a[REGISTRY_ID_FIELD[t]])

    conn = _connect()
    cur = conn.cursor()
    caught = _caught(cur)
    conn.close()

    by_type = {}
    all_pass = True
    for t in sorted(set(planted) | set(caught)):
        p, c = planted.get(t, set()), caught.get(t, set())
        missed = sorted(p - c)
        false_positives = sorted(c - p)
        by_type[t] = {
            "planted": len(p),
            "caught": len(p & c),
            "recall": round(len(p & c) / len(p), 3) if p else None,
            "missed": missed,
            "false_positives": false_positives,
        }
        if missed or false_positives:
            all_pass = False

    total_planted = sum(len(v) for v in planted.values())
    total_caught = sum(v["caught"] for v in by_type.values())
    return {
        "verdict": "PASS" if all_pass else "FAIL",
        "total_planted": total_planted,
        "total_caught": total_caught,
        "overall_recall": round(total_caught / total_planted, 3) if total_planted else None,
        "by_type": by_type,
    }


if __name__ == "__main__":
    scorecard = score_integrity()
    out = ROOT / "findings"
    out.mkdir(exist_ok=True)
    (out / "integrity_scorecard.json").write_text(json.dumps(scorecard, indent=2))
    print(json.dumps(scorecard, indent=2))
