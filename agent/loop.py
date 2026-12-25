#!/usr/bin/env python3
"""
The agent loop.

A planner owns the control flow of an investigation: it decides which tools to
call and when it has enough to answer. This module defines that contract and a
thin runner, so a deterministic planner and a model planner are driven the same
way and return the same shape.

A planner implements:
    run(question: str) -> tuple[finding: dict, transcript: list[dict]]
where transcript is the ordered list of {"tool": name, "result": rows} it read.
"""
from __future__ import annotations


def investigate(question: str, planner) -> tuple[dict, list]:
    """Run one investigation with the given planner."""
    finding, transcript = planner.run(question)
    return finding, transcript
