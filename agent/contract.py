#!/usr/bin/env python3
"""
The agent's contract: the words it may use, the shape it must emit, and the rule
it must obey. Shared by every planner and identical to what the evaluator scores,
so a model-driven finding and the scripted engine's finding are graded the same
way.
"""
from __future__ import annotations

# Causes the agent may name. Anything outside what the tools support it reports as
# not assessed, never guessed. Identical to the engine and evaluator vocabulary.
DRIVER_VOCABULARY = {
    "segment_mix_shift": "Demand shifted between segments; the blended number moved because the mix did.",
    "within_segment_deal_value": "Average deal value changed inside a segment.",
    "within_segment_conversion": "Win rate or lead-to-opp conversion changed inside a segment (execution).",
    "data_definition_artifact": "A reporting or definition change moved the number, not the business.",
    "booking_recording_gap": "Bookings closed but were recorded late or not at all.",
}

# Keys every finding must carry. The evaluator reads primary_driver, contributing,
# ruled_out and not_assessed as driver codes; the rest is the human brief.
FINDING_SCHEMA = [
    "headline",            # one line: what happened
    "decision",            # what to do about it
    "business_impact",     # verified magnitudes only, no point forecast
    "primary_driver",      # one driver code
    "contributing",        # list of driver codes
    "ruled_out",           # list of driver codes tested and dismissed
    "not_assessed",        # list of labels the tools cannot support
    "forward_read",        # coverage read, with its assumed-target caveat
    "evidence",            # list of {metric, source_model, data_version}
    "confidence",          # {level, reasons}, rule-based not model-chosen
    "decision_trigger",    # what would change the call
    "data_version",        # the manifest version every claim is tagged with
]

# The one rule that makes the output trustworthy.
GROUNDING_RULE = (
    "State only what a tool returned. Every magnitude must trace to a tool result and the data_version "
    "from the manifest. Do not forecast a point number. Confidence is set by rule, from how many "
    "independent checks agree, not by how sure you feel. If the tools cannot support a cause, put it in "
    "not_assessed rather than guessing."
)

# Assembled instructions handed to a model planner. The deterministic planner does
# not read this; it encodes the same rules in code.
SYSTEM_CONTRACT = f"""You are a GTM revenue investigator. You are given a question about why a revenue
number moved. You answer only by calling the tools provided, each of which returns rows from a clean,
reconciled metric layer. You never assume a number you did not read from a tool.

Produce one decision brief as JSON with exactly these keys: {", ".join(FINDING_SCHEMA)}.

Driver codes you may use: {", ".join(DRIVER_VOCABULARY)}.

Rule: {GROUNDING_RULE}

Method: start from the reported number, separate mix from within-segment movement before naming a cause,
confirm or rule out execution with both win rate and stage velocity, and give a forward read from coverage
with its target stated as an assumed input. Name a single primary_driver and list the rest as contributing,
ruled_out, or not_assessed."""
