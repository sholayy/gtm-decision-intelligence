"""
The single door the investigation engine reads through.

The engine is handed a data directory and nothing else. It calls load_observable,
which validates the files against the contract and returns typed frames. This
module imports only the contract (schema) and the data-only half of the
validation harness. It has no path to the scenario parameters or the sealed
ground truth, so the engine cannot read the answers even by accident.

This is the doorway, not the whole wall: the full runtime lock (a process that
can see the data directory and nothing else) lands when the engine itself lands.
Today the guarantee is structural: every read the engine makes goes through
here, and here cannot reach the truth.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from generator import schema
from generator.validate import validate


def load_observable(data_dir) -> dict:
    """Validate a data directory against the contract and return typed frames.

    Raises DataContractError (from the harness) if the data does not meet the
    contract. `truth_dir` is deliberately not a parameter: the engine's read
    path never consults the answers.
    """
    data_dir = Path(data_dir)
    validate(data_dir, truth_dir=None)

    frames = {}
    for table in schema.TABLES:
        df = pd.read_csv(data_dir / f"{table}.csv")
        for name, dtype, _nullable in schema.CONTRACT[table]["columns"]:
            if dtype.startswith("datetime"):
                df[name] = pd.to_datetime(df[name], format="ISO8601")
        frames[table] = df
    return frames
