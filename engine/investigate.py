#!/usr/bin/env python3
"""
Investigation engine (scripted path).

Gathers the metric layer through the shared tool catalog, then hands the rows to
build_finding for the reasoning. It reads ONLY the marts (through the tools) and
the dataset manifest, never the scenario parameters or the sealed _truth: the
engine must not see the answer it is trying to find.

This is the fixed-sequence path. The agent path (agent/) drives the same tools
and the same reasoning through a planner that can be swapped for a model.

Run:  python -m engine.investigate      (writes findings/finding.json)
"""
from __future__ import annotations

import json
from pathlib import Path

from agent.tools import TOOLS, run_tool
from engine.reason import build_finding

ROOT = Path(__file__).resolve().parent.parent


def investigate(q1: str = "2026-01-01", q2: str = "2026-04-01") -> dict:
    tool_results = {t["name"]: run_tool(t["name"]) for t in TOOLS}
    return build_finding(tool_results, q1, q2)


if __name__ == "__main__":
    result = investigate()
    out = ROOT / "findings"
    out.mkdir(exist_ok=True)
    (out / "finding.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
