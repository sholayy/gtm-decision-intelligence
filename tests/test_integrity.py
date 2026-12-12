"""
Tests for the funnel realism and the integrity guards added in the correction
pass. These lock in the invariants the validation harness enforces, including
the ones an outside review caught: a real lead-to-opportunity lag, dated stage
history, a data version that tracks the actual data, and an engine read path
that cannot reach the answers.
"""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd
import pytest

from contract.loader import load_observable
from generator import schema
from generator.generate import generate
from generator.scenario import HERO
from generator.validate import DataContractError, validate, _check_lead_to_opp_lag


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("data")
    truth_dir = tmp_path_factory.mktemp("truth")
    summary = generate(HERO, data_dir=data_dir, truth_dir=truth_dir)
    frames = {t: pd.read_csv(data_dir / f"{t}.csv") for t in schema.TABLES}
    return {"data_dir": data_dir, "truth_dir": truth_dir, "frames": frames,
            "summary": summary, "manifest": json.loads((data_dir / "manifest.json").read_text())}


def test_generated_data_passes_validation(built):
    result = validate(built["data_dir"], built["truth_dir"])
    assert result["ok"] is True
    assert result["data_version"] == built["manifest"]["data_version"]


def test_lead_to_opp_lag_is_real(built):
    """Every opportunity is created strictly after its lead. The old generator
    stamped both with the same timestamp; this guards against that regressing."""
    opps = built["frames"]["opportunities"][["lead_id", "created_at"]].copy()
    leads = built["frames"]["leads"][["lead_id", "created_at"]].rename(
        columns={"created_at": "lead_created_at"})
    m = opps.merge(leads, on="lead_id", how="left")
    assert (pd.to_datetime(m["created_at"]) > pd.to_datetime(m["lead_created_at"])).all()


def test_stage_history_is_real(built):
    """Opportunities move through dated pipeline stages; closed deals end on a
    terminal stage, open deals do not."""
    opps, hist = built["frames"]["opportunities"], built["frames"]["opportunity_stage_history"].copy()
    assert hist["stage"].nunique() > 1
    assert set(opps["opportunity_id"]) == set(hist["opportunity_id"])  # every opp has history

    hist["entered_at"] = pd.to_datetime(hist["entered_at"])
    last_stage = hist.sort_values("entered_at").groupby("opportunity_id")["stage"].last()
    closed = pd.Series(pd.to_datetime(opps["closed_at"]).values, index=opps["opportunity_id"])
    for oid, stg in last_stage.items():
        if pd.notna(closed[oid]):
            assert stg in schema.TERMINAL_STAGES
        else:
            assert stg in schema.PIPELINE_STAGES


def test_data_version_tracks_parameters(tmp_path_factory):
    """THE regression this pass fixes: change a true parameter, keep the seed,
    and the data version must change because the data changed."""
    base_d, base_t = tmp_path_factory.mktemp("bd"), tmp_path_factory.mktemp("bt")
    var_d, var_t = tmp_path_factory.mktemp("vd"), tmp_path_factory.mktemp("vt")

    # Volume-independent property, so run it small and fast.
    small = replace(HERO, leads_per_month_baseline=200)
    base = generate(small, data_dir=base_d, truth_dir=base_t)

    bumped = dict(small.params_q2)
    bumped["Enterprise"] = replace(small.params_q2["Enterprise"], win_rate=0.25)
    variant_scenario = replace(small, params_q2=bumped)
    var = generate(variant_scenario, data_dir=var_d, truth_dir=var_t)

    assert base["data_version"] != var["data_version"]


def test_validate_rejects_stale_version(built, tmp_path):
    """A manifest whose version no longer matches the files fails loudly."""
    data_dir = tmp_path / "copy"
    data_dir.mkdir()
    for t in schema.TABLES:
        (data_dir / f"{t}.csv").write_bytes((built["data_dir"] / f"{t}.csv").read_bytes())
    manifest = json.loads((built["data_dir"] / "manifest.json").read_text())
    manifest["data_version"] = "staleversion"
    (data_dir / "manifest.json").write_text(json.dumps(manifest))

    with pytest.raises(DataContractError, match="data_version"):
        validate(data_dir, built["truth_dir"])


def test_validate_rejects_collapsed_funnel():
    """A dataset where opp and lead share a timestamp is rejected."""
    t0 = pd.Timestamp("2026-01-01")
    frames = {
        "leads": pd.DataFrame({"lead_id": ["LEAD-1"], "created_at": [t0]}),
        "opportunities": pd.DataFrame({"opportunity_id": ["OPP-1"], "lead_id": ["LEAD-1"],
                                       "created_at": [t0]}),  # same instant: collapsed lag
    }
    with pytest.raises(DataContractError, match="lead-to-opportunity lag"):
        _check_lead_to_opp_lag(frames)


def test_loader_reads_without_truth(built, tmp_path):
    """The engine's read path works from a data directory alone (no _truth)."""
    data_dir = tmp_path / "observable_only"
    data_dir.mkdir()
    for t in schema.TABLES:
        (data_dir / f"{t}.csv").write_bytes((built["data_dir"] / f"{t}.csv").read_bytes())
    (data_dir / "manifest.json").write_text((built["data_dir"] / "manifest.json").read_text())

    frames = load_observable(data_dir)
    assert set(frames) == set(schema.TABLES)
    assert pd.api.types.is_datetime64_any_dtype(frames["leads"]["created_at"])


def test_hero_tells_option_a(built):
    """Lock the hero's story so a later parameter change cannot silently break
    it: a healthy-looking headline (leads and calendar bookings up) over a
    sharply impaired Q2 cohort, with the damage coming from mix, not execution."""
    h, c = built["summary"]["observed_headline"], built["summary"]["cohort_truth_view"]

    def qoq(a, b):
        return b / a - 1

    lead_growth = qoq(h["leads_q1"], h["leads_q2"])
    cal_bookings = qoq(h["calendar_bookings_q1"], h["calendar_bookings_q2"])
    cohort_bookings = qoq(c["q1"]["bookings"], c["q2"]["bookings"])
    blended = qoq(c["q1"]["blended_win_rate"], c["q2"]["blended_win_rate"])

    assert lead_growth > 0.12, f"leads should be clearly up, got {lead_growth:.1%}"
    assert cal_bookings > 0.02, f"calendar bookings should read up (healthy headline), got {cal_bookings:.1%}"
    assert cohort_bookings < -0.25, f"Q2 cohort bookings should fall sharply, got {cohort_bookings:.1%}"
    assert blended < -0.05, f"blended win rate should fall, got {blended:.1%}"

    # The cause is mix, not execution: no single segment's win rate moves as much
    # as the blended rate.
    seg_moves = [abs(qoq(c["q1"]["win_rate_by_segment"][seg], c["q2"]["win_rate_by_segment"][seg]))
                 for seg in c["q1"]["win_rate_by_segment"]]
    assert max(seg_moves) < abs(blended), (
        f"within-segment moves {[f'{m:.1%}' for m in seg_moves]} should each be smaller "
        f"than the blended move {blended:.1%}; otherwise the story is not mix-driven")

    # Enterprise lead creation is the leading indicator and falls well before bookings.
    leads = built["frames"]["leads"].copy()
    leads["created_at"] = pd.to_datetime(leads["created_at"], format="ISO8601")
    leads["q"] = leads["created_at"].dt.to_period("Q").astype(str)
    ent = leads[(leads["segment"] == "Enterprise")
                & (leads["lead_type"] != HERO.definition_change["new_lead_type"])]
    e1 = int((ent["q"] == "2026Q1").sum())
    e2 = int((ent["q"] == "2026Q2").sum())
    assert qoq(e1, e2) < -0.25, f"Enterprise lead creation should fall sharply, got {qoq(e1, e2):.1%}"


def test_loader_has_no_path_to_answers():
    """The engine's door imports only the contract and the data-only validator:
    its import lines never reach the scenario parameters or the sealed truth."""
    import contract.loader as loader
    import_lines = " ".join(
        line.strip() for line in open(loader.__file__).read().splitlines()
        if line.strip().startswith(("import ", "from "))
    ).lower()
    assert "scenario" not in import_lines
    assert "ground_truth" not in import_lines
    assert "_truth" not in import_lines
