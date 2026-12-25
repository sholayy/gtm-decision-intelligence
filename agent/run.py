#!/usr/bin/env python3
"""
Run the investigation agent and grade it.

The reference planner is deterministic and needs no key, so one run says all there
is to say. The model planner is non-deterministic, so --runs N measures the two
numbers that decide trust: how often it names the dominant cause, and how often it
stays free of unsupported claims. A single lucky answer is not evidence; a rate
across runs is.

    python -m agent.run                               reference, 1 run
    python -m agent.run --planner model --runs 20     model (needs ANTHROPIC_API_KEY)
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from agent.loop import investigate
from evaluator.score import evaluate

ROOT = Path(__file__).resolve().parent.parent
QUESTION = "Reported bookings rose. Is the business healthy, or is a problem building?"


def _planner(kind: str, model: str | None):
    if kind == "reference":
        from agent.planner import ReferencePlanner
        return ReferencePlanner()
    if kind == "model":
        from agent.planner import ModelPlanner
        return ModelPlanner(model=model)
    raise ValueError(f"unknown planner: {kind}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--planner", default="reference", choices=["reference", "model"])
    ap.add_argument("--model", default=None, help="model id for the model planner (or set AGENT_MODEL)")
    ap.add_argument("--runs", type=int, default=1)
    args = ap.parse_args()

    scorecards = []
    last_finding = None
    for _ in range(args.runs):
        finding, _ = investigate(QUESTION, _planner(args.planner, args.model))
        scorecards.append(evaluate(finding))
        last_finding = finding

    out = ROOT / "findings"
    out.mkdir(exist_ok=True)
    (out / "finding.json").write_text(json.dumps(last_finding, indent=2))

    n = args.runs
    summary = {
        "planner": args.planner,
        "runs": n,
        "pass_rate": round(sum(s["verdict"] == "PASS" for s in scorecards) / n, 3),
        "dominant_cause_hit_rate": round(sum(s["primary_cause_hit"] for s in scorecards) / n, 3),
        "fabrication_free_rate": round(sum(not s["unsupported_claims"] for s in scorecards) / n, 3),
        "verdicts": dict(Counter(s["verdict"] for s in scorecards)),
    }
    (out / "agent_scorecard.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
