"""
Validation harness for the synthetic GTM dataset: the generator's self-check.

It runs at the end of every generate() and can also be run standalone against a
data directory. It asserts the invariants the design promises, so a later change
that quietly breaks one fails loudly HERE, with a plain message, instead of
surfacing as a wrong number downstream or in an outside review.

What it guards (and the review problem each one would have caught):
  - the data version is a true fingerprint of the files           (D)
  - every opportunity is created after its lead (a real lag)      (A)
  - every opportunity has an ordered, dated stage history         (A)
  - no cause or answer leaks into the engine-visible data         (C)
  - the manifest's row counts match the files
  - foreign keys hold, except bookings' deliberately planted orphans

Run:  python -m generator.validate [data_dir] [truth_dir]
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

from generator import schema

ROOT = Path(__file__).resolve().parent.parent


class DataContractError(AssertionError):
    """Raised when the generated data violates a promised invariant."""


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise DataContractError(msg)


def dataset_fingerprint(data_dir) -> str:
    """The one definition of the data version: a 12-char hash of the observable
    CSV bytes on disk, in contract order, plus the schema version. The generator
    stamps this into the manifest; the harness recomputes it and compares."""
    data_dir = Path(data_dir)
    h = hashlib.sha1()
    h.update(schema.SCHEMA_VERSION.encode())
    for name in schema.TABLES:
        h.update(name.encode())
        h.update((data_dir / f"{name}.csv").read_bytes())
    return h.hexdigest()[:12]


def validate(data_dir, truth_dir=None) -> dict:
    """Run every check. Raises DataContractError on the first failure; returns a
    small summary on success."""
    data_dir = Path(data_dir)
    frames = {}
    for t in schema.TABLES:
        path = data_dir / f"{t}.csv"
        _require(path.exists(), f"missing table file: {t}.csv")
        frames[t] = pd.read_csv(path)
    _require((data_dir / "manifest.json").exists(), "missing manifest.json")
    manifest = json.loads((data_dir / "manifest.json").read_text())

    _check_columns(frames)
    _check_version(data_dir, manifest)
    _check_row_counts(frames, manifest)
    _check_lead_to_opp_lag(frames)
    _check_stage_history(frames)
    _check_no_cause_leak(frames, manifest)
    _check_referential_integrity(frames, truth_dir)

    return {"ok": True, "data_version": manifest["data_version"],
            "rows": {t: int(len(frames[t])) for t in schema.TABLES}}


def _check_columns(frames: dict) -> None:
    for t in schema.TABLES:
        expected = [c[0] for c in schema.CONTRACT[t]["columns"]]
        actual = list(frames[t].columns)
        _require(actual == expected, f"{t}: columns {actual} do not match the contract {expected}")


def _check_version(data_dir, manifest: dict) -> None:
    recomputed = dataset_fingerprint(data_dir)
    stored = manifest.get("data_version")
    _require(stored == recomputed,
             f"data_version {stored!r} does not match the data on disk ({recomputed!r}); "
             "the version is stale relative to the files")


def _check_row_counts(frames: dict, manifest: dict) -> None:
    for t in schema.TABLES:
        stored = manifest.get("row_counts", {}).get(t)
        _require(stored == len(frames[t]),
                 f"{t}: manifest row_count {stored} does not match the file ({len(frames[t])})")


def _check_lead_to_opp_lag(frames: dict) -> None:
    """A real funnel: an opportunity is worked into existence after the lead
    arrives, never at the same instant."""
    opps = frames["opportunities"]
    leads = frames["leads"][["lead_id", "created_at"]].rename(columns={"created_at": "lead_created_at"})
    m = opps.merge(leads, on="lead_id", how="left")
    _require(m["lead_created_at"].notna().all(), "some opportunities reference a missing lead")
    opp_created = pd.to_datetime(m["created_at"], format="ISO8601")
    lead_created = pd.to_datetime(m["lead_created_at"], format="ISO8601")
    same_or_before = int((opp_created <= lead_created).sum())
    _require(same_or_before == 0,
             f"{same_or_before} opportunities are created at or before their lead; "
             "the lead-to-opportunity lag collapsed")


def _check_stage_history(frames: dict) -> None:
    """A real funnel: every opp moves through dated stages, in time order, and a
    closed opp ends on a terminal stage while an open one does not."""
    opps = frames["opportunities"]
    hist = frames["opportunity_stage_history"].copy()
    _require(len(hist) > 0, "stage history is empty; there is no funnel to investigate")
    _require(hist["stage"].nunique() > 1, "stage history has a single stage; the funnel collapsed")

    opp_ids = set(opps["opportunity_id"])
    hist_ids = set(hist["opportunity_id"])
    _require(hist_ids <= opp_ids, "stage history references an opportunity that does not exist")
    no_history = opp_ids - hist_ids
    _require(not no_history, f"{len(no_history)} opportunities have no stage history")

    hist["entered_at"] = pd.to_datetime(hist["entered_at"], format="ISO8601")
    hist = hist.sort_values(["opportunity_id", "entered_at"])

    # First stage is entered when the opportunity is created.
    first_entry = hist.groupby("opportunity_id")["entered_at"].min()
    opp_created = pd.Series(pd.to_datetime(opps["created_at"], format="ISO8601").values, index=opps["opportunity_id"])
    diff = (first_entry - opp_created.reindex(first_entry.index)).abs()
    bad_first = int((diff > pd.Timedelta(0)).sum())
    _require(bad_first == 0, f"{bad_first} opportunities' first stage is not at opp creation")

    # Last stage: terminal iff the opp is closed.
    last_stage = hist.groupby("opportunity_id")["stage"].last()
    closed = pd.Series(pd.to_datetime(opps["closed_at"], format="ISO8601").values, index=opps["opportunity_id"]).reindex(last_stage.index)
    is_closed = closed.notna()
    terminal = last_stage.isin(schema.TERMINAL_STAGES)
    bad_closed = int((is_closed & ~terminal).sum())
    bad_open = int((~is_closed & terminal).sum())
    _require(bad_closed == 0, f"{bad_closed} closed opportunities do not end on a terminal stage")
    _require(bad_open == 0, f"{bad_open} open opportunities end on a terminal stage")


def _check_no_cause_leak(frames: dict, manifest: dict) -> None:
    """Nothing the engine can read names a cause or the scenario."""
    banned_cols = {"true_win_rate", "scenario", "scenario_id", "planted", "cause",
                   "is_mix_shift", "ground_truth", "mechanism", "narrative", "title"}
    for t in schema.TABLES:
        leaked = set(frames[t].columns) & banned_cols
        _require(not leaked, f"{t}: observable columns leak a cause: {sorted(leaked)}")
    _require("scenario_id" not in manifest, "manifest leaks scenario_id")
    blob = json.dumps(manifest).lower()
    for word in ("scenario", "planted", "mechanism", "mix_shift", "narrative"):
        _require(word not in blob, f"manifest leaks the word {word!r}")


def _check_referential_integrity(frames: dict, truth_dir) -> None:
    accounts = set(frames["accounts"]["account_id"])
    leads = set(frames["leads"]["lead_id"])
    opps = set(frames["opportunities"]["opportunity_id"])

    _require(frames["leads"]["account_id"].isin(accounts).all(), "a lead references a missing account")
    _require(frames["opportunities"]["lead_id"].isin(leads).all(), "an opportunity references a missing lead")
    _require(frames["opportunities"]["account_id"].isin(accounts).all(), "an opportunity references a missing account")
    _require(frames["opportunity_stage_history"]["opportunity_id"].isin(opps).all(),
             "a stage-history row references a missing opportunity")
    _require(frames["activities"]["opportunity_id"].isin(opps).all(), "an activity references a missing opportunity")

    # Bookings may carry deliberately planted orphans; everything else must tie out.
    missing = set(frames["bookings"].loc[~frames["bookings"]["opportunity_id"].isin(opps), "opportunity_id"])
    if truth_dir is not None:
        truth = json.loads((Path(truth_dir) / "ground_truth.json").read_text())
        registered = {a["opportunity_id"] for a in truth["anomaly_registry"] if a["type"] == "orphan_booking"}
        _require(missing == registered,
                 f"orphan bookings {sorted(missing)} do not match the registered orphans {sorted(registered)}")
    else:
        rate = len(missing) / max(1, len(frames["bookings"]))
        _require(rate < 0.02,
                 f"{rate:.1%} of bookings are orphaned; that looks like a broken foreign key, "
                 "not a planted anomaly")

    for t in schema.TABLES:
        meta = schema.CONTRACT[t]
        if meta.get("primary_key_may_duplicate"):
            continue
        pk = meta["primary_key"]
        _require(frames[t][pk].is_unique, f"{t}: primary key {pk} is not unique")


if __name__ == "__main__":
    args = sys.argv[1:]
    data_dir = Path(args[0]) if len(args) > 0 else ROOT / "data"
    if len(args) > 1:
        truth_dir = Path(args[1])
    else:
        sibling = ROOT / "_truth"
        truth_dir = sibling if sibling.exists() else None
    summary = validate(data_dir, truth_dir)
    print(json.dumps(summary, indent=2))
