"""
Tests for the synthetic GTM generator and the sealed ground-truth framework.

They cover the five things the design promises: the data is reproducible, it is
referentially sound except where an anomaly is deliberately planted, the planted
anomalies are actually present in the stated counts, the ground truth is isolated
from anything the engine can read, and the dataset is broadly realistic. They do
not assert the hero's exact numbers; those are allowed to move with the random
seed and are checked separately in the design notes.
"""
from __future__ import annotations

import json
from collections import Counter

import pandas as pd
import pytest

from generator import schema
from generator.generate import generate
from generator.scenario import HERO


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("data")
    truth_dir = tmp_path_factory.mktemp("truth")
    summary = generate(HERO, data_dir=data_dir, truth_dir=truth_dir)
    frames = {t: pd.read_csv(data_dir / f"{t}.csv") for t in schema.TABLES}
    return {
        "data_dir": data_dir, "truth_dir": truth_dir, "frames": frames,
        "truth": json.loads((truth_dir / "ground_truth.json").read_text()),
        "manifest": json.loads((data_dir / "manifest.json").read_text()),
        "summary": summary,
    }


def test_reproducible(tmp_path_factory):
    """Same seed, identical observable data. The manifest carries a timestamp,
    so it is excluded; the data files themselves must match byte for byte."""
    d1, t1 = tmp_path_factory.mktemp("d1"), tmp_path_factory.mktemp("t1")
    d2, t2 = tmp_path_factory.mktemp("d2"), tmp_path_factory.mktemp("t2")
    generate(HERO, data_dir=d1, truth_dir=t1)
    generate(HERO, data_dir=d2, truth_dir=t2)
    for t in schema.TABLES:
        assert (d1 / f"{t}.csv").read_bytes() == (d2 / f"{t}.csv").read_bytes()


def test_referential_integrity(built):
    f, truth = built["frames"], built["truth"]
    accounts = set(f["accounts"]["account_id"])
    leads = set(f["leads"]["lead_id"])
    opps = set(f["opportunities"]["opportunity_id"])

    assert f["leads"]["account_id"].isin(accounts).all()
    assert f["opportunities"]["lead_id"].isin(leads).all()
    assert f["opportunities"]["account_id"].isin(accounts).all()

    # Bookings point at a real opportunity EXCEPT the registered orphans.
    registered_orphans = {a["opportunity_id"] for a in truth["anomaly_registry"]
                          if a["type"] == "orphan_booking"}
    missing = set(f["bookings"].loc[~f["bookings"]["opportunity_id"].isin(opps), "opportunity_id"])
    assert missing == registered_orphans

    # Primary keys are unique (duplicates are given distinct ids by design).
    for t in ("accounts", "leads", "opportunities", "activities"):
        assert f[t][schema.CONTRACT[t]["primary_key"]].is_unique
    assert f["bookings"]["booking_id"].is_unique


def test_controlled_anomalies_present(built):
    f, truth, cfg = built["frames"], built["truth"], HERO.anomalies
    counts = Counter(a["type"] for a in truth["anomaly_registry"])
    assert counts["duplicate_lead"] == cfg["duplicate_leads"]
    assert counts["duplicate_booking"] == cfg["duplicate_bookings"]
    assert counts["out_of_order_timestamp"] == cfg["out_of_order_timestamps"]
    assert counts["orphan_booking"] == cfg["orphan_bookings"]
    assert counts["amount_mismatch"] == cfg["amount_mismatch_bookings"]

    # Each registered anomaly is really in the data.
    dup_lead_ids = {a["lead_id"] for a in truth["anomaly_registry"] if a["type"] == "duplicate_lead"}
    assert dup_lead_ids <= set(f["leads"]["lead_id"])

    ooo = {a["opportunity_id"] for a in truth["anomaly_registry"] if a["type"] == "out_of_order_timestamp"}
    sub = f["opportunities"][f["opportunities"]["opportunity_id"].isin(ooo)].copy()
    sub["created_at"] = pd.to_datetime(sub["created_at"])
    sub["closed_at"] = pd.to_datetime(sub["closed_at"])
    assert (sub["closed_at"] < sub["created_at"]).all()


def test_ground_truth_is_isolated(built):
    """Nothing in the engine-visible data names a cause, and no truth file
    leaks into the data directory."""
    data_files = {p.name for p in built["data_dir"].iterdir()}
    assert "ground_truth.json" not in data_files
    assert not any("truth" in n.lower() for n in data_files)

    manifest = built["manifest"]
    blob = json.dumps(manifest).lower()
    assert "scenario_id" not in manifest
    assert HERO.title.lower() not in blob
    assert HERO.narrative.lower() not in blob

    banned = {"true_win_rate", "scenario", "scenario_id", "planted", "cause",
              "is_mix_shift", "ground_truth", "mechanism"}
    for t in schema.TABLES:
        assert set(built["frames"][t].columns).isdisjoint(banned)

    # The truth exists separately and maps back to this exact dataset.
    assert built["truth"]["scenario_id"] == HERO.scenario_id
    assert built["truth"]["data_version"] == manifest["data_version"]


def test_basic_realism(built):
    f, s = built["frames"], built["summary"]
    assert (f["opportunities"]["amount"] > 0).all()
    assert (f["bookings"]["booked_amount"] > 0).all()

    for q in ("q1", "q2"):
        for rate in s["cohort_truth_view"][q]["win_rate_by_segment"].values():
            assert 0.0 <= rate <= 1.0

    # Lead growth is observable, and the new lead type appears only from Q2.
    assert s["observed_headline"]["leads_q2"] > s["observed_headline"]["leads_q1"]
    leads = f["leads"].copy()
    leads["created_at"] = pd.to_datetime(leads["created_at"])
    new_type = leads[leads["lead_type"] == HERO.definition_change["new_lead_type"]]
    assert len(new_type) > 0
    assert (new_type["created_at"] >= pd.Timestamp(2026, 4, 1)).all()

    # Enterprise and Mid-Market convert better than SMB (robust to noise).
    q1 = s["cohort_truth_view"]["q1"]["win_rate_by_segment"]
    assert q1["Enterprise"] > q1["SMB"]
    assert q1["Mid-Market"] > q1["SMB"]
