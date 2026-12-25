#!/usr/bin/env python3
"""
Planners: the swappable brain of the agent.

ReferencePlanner is deterministic. It calls every tool once and reasons with the
shared build_finding. It needs no model and no key, so the loop, the tools, and
the evaluator run and get graded for free. It is the known-good baseline the model
planner is measured against.

ModelPlanner hands the same tools to a model and lets it choose what to read and
write the finding itself, under the shared contract. It reads ANTHROPIC_API_KEY
from the environment and runs on the user's machine; the key is never hardcoded
and never passes through this code's author. Both return the same shape, so the
evaluator grades them identically.
"""
from __future__ import annotations

import json
import os
import re

from agent.contract import SYSTEM_CONTRACT
from agent.tools import TOOLS, run_tool
from engine.reason import build_finding


class ReferencePlanner:
    """Deterministic baseline: read everything, then reason with build_finding."""

    def __init__(self, q1: str = "2026-01-01", q2: str = "2026-04-01"):
        self.q1, self.q2 = q1, q2

    def run(self, question: str) -> tuple[dict, list]:
        transcript = []
        results = {}
        for tool in TOOLS:
            result = run_tool(tool["name"])
            results[tool["name"]] = result
            transcript.append({"tool": tool["name"], "result": result})
        finding = build_finding(results, self.q1, self.q2)
        return finding, transcript


def _extract_json(text: str) -> dict:
    """Pull the JSON finding out of the model's final message, tolerating a
    ```json fence or surrounding prose."""
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    blob = fence.group(1) if fence else text[text.index("{"): text.rindex("}") + 1]
    return json.loads(blob)


class ModelPlanner:
    """Model-driven planner using Anthropic tool use. Runs on the user's machine
    with their ANTHROPIC_API_KEY. Set the model with AGENT_MODEL or pass model=."""

    def __init__(self, model: str | None = None, max_steps: int = 20):
        import anthropic  # requires the SDK installed and ANTHROPIC_API_KEY set

        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env
        self.model = model or os.environ.get("AGENT_MODEL")
        if not self.model:
            raise ValueError("Set AGENT_MODEL (or pass model=) to the model id you have access to.")
        self.max_steps = max_steps

    def run(self, question: str) -> tuple[dict, list]:
        tools = [
            {"name": t["name"], "description": t["description"],
             "input_schema": {"type": "object", "properties": {}}}
            for t in TOOLS
        ]
        messages = [{"role": "user", "content": question}]
        transcript = []
        for _ in range(self.max_steps):
            resp = self.client.messages.create(
                model=self.model, max_tokens=4096,
                system=SYSTEM_CONTRACT, messages=messages, tools=tools,
            )
            if resp.stop_reason == "tool_use":
                messages.append({"role": "assistant", "content": resp.content})
                results_blocks = []
                for block in resp.content:
                    if getattr(block, "type", None) == "tool_use":
                        result = run_tool(block.name)
                        transcript.append({"tool": block.name, "result": result})
                        results_blocks.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": json.dumps(result, default=str),
                        })
                messages.append({"role": "user", "content": results_blocks})
                continue
            text = "".join(getattr(b, "text", "") for b in resp.content)
            return _extract_json(text), transcript
        raise RuntimeError("model planner exceeded its step budget without answering")
