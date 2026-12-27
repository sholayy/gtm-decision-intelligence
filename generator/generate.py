"""
Synthetic GTM dataset generator.

Writes two things to two separate places:

  data/     the OBSERVABLE business records the engine may read, plus a neutral
            manifest (a data version, dates, row counts). Nothing here names a
            cause, and the manifest does not say which scenario it is.
  _truth/   the SEALED ground truth: the scenario id, the true parameters, the
            planted mechanisms, and a registry of every seeded anomaly. The
            engine must never read this.

The generator models mechanisms, not answers. Each lead's outcome is sampled
from the true per-segment win rate (with a little monthly wobble), deals take a
realistic time to close, and the snapshot is censored at the cutoff date, so
right-censoring and cohort immaturity are real rather than labeled. The
patterns an analyst investigates emerge from the mechanism.

Run:  python -m generator.generate
"""
from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from generator import schema
from generator.scenario import (
    HERO, BASE_LEAD_TYPES, SEGMENTS, Scenario,
    PIPELINE_STAGES, STAGE_WON, STAGE_LOST,
)
from generator.validate import validate, dataset_fingerprint

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
TRUTH_DIR = ROOT / "_truth"
SCHEMA_VERSION = schema.SCHEMA_VERSION

INDUSTRIES = ["SaaS", "Fintech", "Healthcare", "Retail", "Manufacturing", "Logistics", "Media"]
# Within-segment conversion signal. Some verticals genuinely close better than
# others inside the same segment. These multipliers average to 1 across the
# uniform industry draw, so each segment's mean win rate is preserved and the
# mix-versus-execution diagnosis is untouched. What they add is real per-lead
# signal for a lead-scoring model to learn, and they are the same in Q1 and Q2.
INDUSTRY_WIN_MULT = {
    "SaaS": 1.25, "Fintech": 1.35, "Healthcare": 1.10, "Retail": 0.80,
    "Manufacturing": 0.85, "Logistics": 0.90, "Media": 0.75,
}  # sum 7.00 over 7 industries -> mean 1.0
REGIONS = ["NA-East", "NA-West", "EMEA", "APAC"]
REP_POOL = [f"rep_{i:02d}" for i in range(1, 11)]
ACTIVITY_TYPES = ["call", "email", "meeting"]
NOTE_TEMPLATES = [
    "Left voicemail, following up by email.",
    "Demo booked for next week.",
    "Prospect comparing us with an incumbent tool.",
    "Budget not confirmed yet, revisit next quarter.",
    "Champion engaged, needs sign-off from finance.",
    "Pricing sent, awaiting response.",
    "Deal stalled, no reply in two weeks.",
    "Strong fit, moving to proposal.",
]
_EMP_RANGE = {"SMB": (10, 200), "Mid-Market": (200, 2000), "Enterprise": (2000, 50000)}


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def _month_starts(start: date, end: date) -> list[date]:
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(date(y, m, 1))
        m = 1 if m == 12 else m + 1
        y = y + 1 if m == 1 else y
    return out


def _quarter_of(ts) -> str:
    d = pd.Timestamp(ts)
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


def _weighted_choice(rng, options: dict) -> str:
    keys = list(options.keys())
    p = np.array([options[k] for k in keys], dtype=float)
    return keys[int(rng.choice(len(keys), p=p / p.sum()))]


def _rand_day_in_month(rng, month_start: date) -> date:
    nxt = date(month_start.year + 1, 1, 1) if month_start.month == 12 \
        else date(month_start.year, month_start.month + 1, 1)
    return month_start + timedelta(days=int(rng.integers(0, (nxt - month_start).days)))


def _employee_count(rng, segment: str) -> int:
    lo, hi = _EMP_RANGE[segment]
    return int(rng.integers(lo, hi))


def _lognormal(rng, median: float, sigma: float) -> float:
    return float(median * np.exp(sigma * rng.normal()))


def _qualification_lag(rng, sc: Scenario, segment: str, total_cycle: int) -> int:
    """Days from lead created to opportunity created (qualification time).
    Carved out of the lead-to-close cycle and capped so the opportunity still
    has at least a few days of open life left for its stages."""
    mean = sc.qualification_lag_days_mean[segment]
    lag = int(round(rng.normal(mean, mean * sc.qualification_lag_cv)))
    return max(1, min(lag, max(1, total_cycle - 3)))


def _stage_offsets(rng, open_duration: int, split: tuple) -> list[int]:
    """Day offsets, from opportunity creation, at which each open pipeline stage
    is entered. Discovery is always offset 0; the rest divide the open duration
    by `split` with a little per-deal wobble. Strictly increasing, all strictly
    inside the open duration so the terminal stage lands last."""
    dur = max(len(PIPELINE_STAGES), int(open_duration))
    weights = rng.dirichlet([max(1.0, f * 12) for f in split])  # noisy split, sums to 1
    cum, offsets, acc = 0.0, [], 0
    for i in range(len(PIPELINE_STAGES)):
        offsets.append(int(round(cum * dur)))
        cum += weights[i]
    # Enforce 0, then strictly increasing, then strictly below `dur`.
    offsets[0] = 0
    for i in range(1, len(offsets)):
        offsets[i] = min(max(offsets[i], offsets[i - 1] + 1), dur - (len(offsets) - i))
    return offsets


def _monthly_plan(sc: Scenario) -> list[dict]:
    """Leads to create per month and the mix to draw from. Warm-up ramps up to
    the baseline so Q1 closes have prior pipeline behind them."""
    plan = []
    last_warmup = date(sc.q1_start.year - 1, 12, 1)
    ramp = list(sc.warmup_ramp)
    for i, ms in enumerate(_month_starts(sc.warmup_start, last_warmup)):
        plan.append({"month": ms, "period": "warmup",
                     "n": int(round(sc.leads_per_month_baseline * ramp[min(i, 2)])),
                     "segment_mix": sc.segment_mix_q1, "channel_mix": sc.channel_mix_q1})
    for ms in _month_starts(sc.q1_start, date(sc.q1_start.year, 3, 31)):
        plan.append({"month": ms, "period": "Q1", "n": sc.leads_per_month_baseline,
                     "segment_mix": sc.segment_mix_q1, "channel_mix": sc.channel_mix_q1})
    q2_n = int(round(sc.leads_per_month_baseline * (1 + sc.q2_real_uplift)))
    for ms in _month_starts(date(sc.q2_end.year, 4, 1), sc.q2_end):
        plan.append({"month": ms, "period": "Q2", "n": q2_n,
                     "segment_mix": sc.segment_mix_q2, "channel_mix": sc.channel_mix_q2})
    return plan


# --------------------------------------------------------------------------
# The generator
# --------------------------------------------------------------------------
def generate(sc: Scenario = HERO, data_dir: Path = DATA_DIR, truth_dir: Path = TRUTH_DIR) -> dict:
    rng = np.random.default_rng(sc.seed)
    # Funnel timing (qualification lag, stage splits, where losers die) draws
    # from its own stream, so the economic draws above it stay byte-identical
    # to the calibrated run. Stage shape is independent noise, not a cause.
    rng_funnel = np.random.default_rng(sc.seed ^ 0x9E3779B9)
    cutoff = pd.Timestamp(sc.data_cutoff)

    accounts, leads, opps, activities, bookings = [], [], [], [], []
    stage_events: list[dict] = []
    anomalies: list[dict] = []
    ids = {"acc": 0, "lead": 0, "opp": 0, "act": 0, "bk": 0, "stg": 0}

    def next_id(kind: str, prefix: str) -> str:
        ids[kind] += 1
        return f"{prefix}-{ids[kind]:06d}"

    def realize_lead(created: date, segment: str, channel: str, lead_type: str,
                     win_rate: float, value_median: float, value_sigma: float,
                     cyc_mean: float, cyc_sigma: float):
        """Create one account+lead and its downstream opp/booking/activities,
        censored at the cutoff. Appends rows; returns nothing."""
        aid = next_id("acc", "ACC")
        acct_created = pd.Timestamp(created) - pd.Timedelta(days=int(rng.integers(0, 120)))
        industry = INDUSTRIES[int(rng.integers(0, len(INDUSTRIES)))]
        accounts.append({"account_id": aid, "segment": segment,
                         "industry": industry,
                         "region": REGIONS[int(rng.integers(0, len(REGIONS)))],
                         "employee_count": _employee_count(rng, segment),
                         "created_at": acct_created})
        lid = next_id("lead", "LEAD")
        created_ts = pd.Timestamp(created)
        leads.append({"lead_id": lid, "account_id": aid, "created_at": created_ts,
                      "segment": segment, "channel": channel, "lead_type": lead_type})

        # Industry modulates the segment win rate within the segment. The
        # multipliers average to 1, so the segment mean is preserved; the spread
        # is the per-lead signal a scorer can learn from.
        true_won = rng.random() < max(0.001, min(0.95, win_rate * INDUSTRY_WIN_MULT[industry]))
        make_opp = true_won or (rng.random() < sc.lost_opp_rate)
        if not make_opp:
            return

        oid = next_id("opp", "OPP")
        owner = REP_POOL[int(rng.integers(0, len(REP_POOL)))]
        amount = round(_lognormal(rng, value_median, value_sigma), 2)
        cycle = max(1, int(rng.normal(cyc_mean, cyc_sigma)))

        # The lead sits before it is worked, then the opportunity is created.
        # The lead-to-close total stays `cycle`; qualification is carved out of
        # it, so maturity and cohort timing are unchanged.
        qual_lag = _qualification_lag(rng_funnel, sc, segment, cycle)
        opp_created = created_ts + pd.Timedelta(days=qual_lag)

        def _log_stage(stage_name: str, entered: pd.Timestamp):
            stage_events.append({"stage_event_id": next_id("stg", "STG"),
                                 "opportunity_id": oid, "stage": stage_name,
                                 "entered_at": entered})

        if true_won:
            open_duration = max(len(PIPELINE_STAGES), cycle - qual_lag)
            offsets = _stage_offsets(rng_funnel, open_duration, sc.stage_split)
            terminal_at = opp_created + pd.Timedelta(days=open_duration)
            if terminal_at <= cutoff:
                # Full path: every open stage, then Closed Won.
                for stg_name, off in zip(PIPELINE_STAGES, offsets):
                    _log_stage(stg_name, opp_created + pd.Timedelta(days=off))
                _log_stage(STAGE_WON, terminal_at)
                stage, is_won, closed_at = STAGE_WON, True, terminal_at
            else:
                # Right-censored: only the stages entered on or before cutoff.
                current = None
                for stg_name, off in zip(PIPELINE_STAGES, offsets):
                    entered = opp_created + pd.Timedelta(days=off)
                    if entered <= cutoff:
                        _log_stage(stg_name, entered)
                        current = stg_name
                stage, is_won, closed_at = current or PIPELINE_STAGES[0], False, pd.NaT
        else:
            # Losing deals close faster and die at a weighted mid-funnel stage.
            lost_duration = max(len(PIPELINE_STAGES), int(cycle * 0.6) - qual_lag)
            offsets = _stage_offsets(rng_funnel, lost_duration, sc.stage_split)
            death = _weighted_choice(rng_funnel, sc.lost_death_stage_weights)
            death_idx = PIPELINE_STAGES.index(death)
            terminal_at = opp_created + pd.Timedelta(days=lost_duration)
            if terminal_at <= cutoff:
                current = None
                for i in range(death_idx + 1):
                    entered = opp_created + pd.Timedelta(days=offsets[i])
                    if entered <= cutoff:
                        _log_stage(PIPELINE_STAGES[i], entered)
                        current = PIPELINE_STAGES[i]
                if terminal_at <= cutoff and current is not None:
                    _log_stage(STAGE_LOST, terminal_at)
                    stage, is_won, closed_at = STAGE_LOST, False, terminal_at
                else:
                    stage, is_won, closed_at = current or PIPELINE_STAGES[0], False, pd.NaT
            else:
                current = None
                for i in range(death_idx + 1):
                    entered = opp_created + pd.Timedelta(days=offsets[i])
                    if entered <= cutoff:
                        _log_stage(PIPELINE_STAGES[i], entered)
                        current = PIPELINE_STAGES[i]
                stage, is_won, closed_at = current or PIPELINE_STAGES[0], False, pd.NaT

        opps.append({"opportunity_id": oid, "lead_id": lid, "account_id": aid,
                     "segment": segment, "channel": channel, "owner_id": owner,
                     "created_at": opp_created, "stage": stage, "amount": amount,
                     "closed_at": closed_at, "is_won": is_won})

        # Activities: a few touches between opp creation and close (or cutoff).
        end = closed_at if pd.notna(closed_at) else cutoff
        span = max(1, (end - opp_created).days)
        for _ in range(int(rng.integers(1, 5))):
            at = opp_created + pd.Timedelta(days=int(rng.integers(0, span)))
            activities.append({"activity_id": next_id("act", "ACT"),
                               "opportunity_id": oid, "owner_id": owner, "activity_at": at,
                               "activity_type": ACTIVITY_TYPES[int(rng.integers(0, 3))],
                               "note": NOTE_TEMPLATES[int(rng.integers(0, len(NOTE_TEMPLATES)))]})

        # Booking for an observed win. Concealment: some Q2 wins recorded late,
        # so booked_at is missing and a date-filtered revenue sum understates Q2.
        if stage == STAGE_WON:
            period_q2 = _quarter_of(opp_created) == f"{sc.q2_end.year}-Q2"
            concealed = period_q2 and (rng.random() < sc.concealment["booking_delay_fraction"])
            bookings.append({"booking_id": next_id("bk", "BK"), "opportunity_id": oid,
                             "account_id": aid, "booked_amount": amount,
                             "booked_at": pd.NaT if concealed else closed_at, "currency": "USD"})

    # --- Pass 1: the planned lead stream ----------------------------------
    for row in _monthly_plan(sc):
        params = sc.params_q2 if row["period"] == "Q2" else sc.params_q1
        wobble = {s: float(rng.normal(0, sc.winrate_cohort_noise)) for s in SEGMENTS}
        for _ in range(row["n"]):
            seg = _weighted_choice(rng, row["segment_mix"])
            ch = _weighted_choice(rng, row["channel_mix"])
            sp = params[seg]
            realize_lead(_rand_day_in_month(rng, row["month"]), seg, ch,
                         BASE_LEAD_TYPES[int(rng.integers(0, len(BASE_LEAD_TYPES)))],
                         sp.win_rate + wobble[seg], sp.deal_value_median, sp.deal_value_sigma,
                         sp.cycle_days_mean, sp.cycle_days_sigma)

    # --- The reporting-definition change: extra low-intent Q2 leads --------
    dc = sc.definition_change
    q2_months = _month_starts(date(sc.q2_end.year, 4, 1), sc.q2_end)
    for _ in range(dc["count"]):
        seg = _weighted_choice(rng, dc["segment_weights"])
        month = q2_months[int(rng.integers(0, len(q2_months)))]
        sp = sc.params_q2[seg]
        realize_lead(_rand_day_in_month(rng, month), seg,
                     _weighted_choice(rng, sc.channel_mix_q2), dc["new_lead_type"],
                     dc["win_rate"], dc["deal_value_median"], dc["deal_value_sigma"],
                     sp.cycle_days_mean, sp.cycle_days_sigma)

    # --- Controlled operational anomalies ---------------------------------
    _inject_anomalies(sc, rng, leads, opps, bookings, anomalies, next_id)

    # --- Frames, dtypes, and output ---------------------------------------
    frames = {
        "accounts": pd.DataFrame(accounts), "leads": pd.DataFrame(leads),
        "opportunities": pd.DataFrame(opps),
        "opportunity_stage_history": pd.DataFrame(stage_events),
        "activities": pd.DataFrame(activities), "bookings": pd.DataFrame(bookings),
    }
    for name, df in frames.items():
        frames[name] = _coerce(df, name)

    # Write the observable CSVs first, then derive the version from the bytes on
    # disk. Any parameter change that moves a single row changes those bytes and
    # so changes the version, which is what makes a finding traceable to its
    # exact dataset. The self-check recomputes the same fingerprint and compares.
    _prepare_dirs(data_dir, truth_dir)
    _write_csvs(frames, data_dir)
    data_version = dataset_fingerprint(data_dir)
    _write_manifest_and_truth(sc, frames, data_version, data_dir, truth_dir, anomalies)

    validate(data_dir, truth_dir)  # self-check; raises if an invariant broke

    return _observed_summary(sc, frames, data_version)


def _inject_anomalies(sc, rng, leads, opps, bookings, anomalies, next_id):
    n = sc.anomalies

    # Duplicate leads: same account re-inserted under a new lead_id (a dedup trap).
    # The new id continues the normal sequence, so the duplicate is invisible by id
    # and must be caught by content. The registry records whatever id was assigned.
    for src in rng.choice(len(leads), size=n["duplicate_leads"], replace=False):
        orig = leads[int(src)]
        dup_id = next_id("lead", "LEAD")
        dup = dict(orig); dup["lead_id"] = dup_id
        dup["created_at"] = orig["created_at"] + pd.Timedelta(minutes=int(rng.integers(1, 90)))
        leads.append(dup)
        anomalies.append({"type": "duplicate_lead", "lead_id": dup_id,
                          "duplicate_of": orig["lead_id"], "account_id": orig["account_id"]})

    won = [o for o in opps if o["stage"] == "Closed Won"]

    # Out-of-order timestamps: closed_at before created_at on a few opps.
    for o in rng.choice(len(won), size=min(n["out_of_order_timestamps"], len(won)), replace=False):
        op = won[int(o)]
        op["closed_at"] = op["created_at"] - pd.Timedelta(days=int(rng.integers(1, 10)))
        anomalies.append({"type": "out_of_order_timestamp", "opportunity_id": op["opportunity_id"]})

    bk_by_opp = {b["opportunity_id"]: b for b in bookings}

    # Duplicate bookings: same deal booked twice (integration retry).
    dup_targets = rng.choice(len(bookings), size=n["duplicate_bookings"], replace=False)
    for i, src in enumerate(dup_targets, 1):
        orig = bookings[int(src)]
        dup = dict(orig); dup["booking_id"] = next_id("bk", "BK")
        bookings.append(dup)
        anomalies.append({"type": "duplicate_booking", "booking_id": dup["booking_id"],
                          "duplicate_of": orig["booking_id"], "opportunity_id": orig["opportunity_id"]})

    # Amount mismatches: booking amount drifts from the opportunity amount.
    for i, src in enumerate(rng.choice(len(bookings), size=n["amount_mismatch_bookings"], replace=False), 1):
        b = bookings[int(src)]
        factor = float(rng.choice([0.85, 0.9, 1.1, 1.15]))
        b["booked_amount"] = round(b["booked_amount"] * factor, 2)
        anomalies.append({"type": "amount_mismatch", "booking_id": b["booking_id"],
                          "opportunity_id": b["opportunity_id"], "factor": factor})

    # Orphan bookings: a booking that points at no real opportunity.
    for i in range(1, n["orphan_bookings"] + 1):
        ghost = next_id("opp", "OPP")   # a normal-looking opp id that is never added to opps
        bid = next_id("bk", "BK")
        bookings.append({"booking_id": bid, "opportunity_id": ghost,
                         "account_id": leads[int(rng.integers(0, len(leads)))]["account_id"],
                         "booked_amount": round(_lognormal(rng, 20000, 0.5), 2),
                         "booked_at": pd.Timestamp(sc.q2_end), "currency": "USD"})
        anomalies.append({"type": "orphan_booking", "booking_id": bid, "opportunity_id": ghost})


def _coerce(df: pd.DataFrame, table: str) -> pd.DataFrame:
    cols = schema.CONTRACT[table]["columns"]
    df = df.reindex(columns=[c[0] for c in cols])
    for name, dtype, _nullable in cols:
        if dtype.startswith("datetime"):
            df[name] = pd.to_datetime(df[name])
        else:
            df[name] = df[name].astype(dtype)
    return df


def _prepare_dirs(data_dir, truth_dir):
    for d in (data_dir, truth_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)


def _write_csvs(frames, data_dir):
    # Force one timestamp format for every datetime value. Otherwise pandas
    # writes midnight as a bare date and timed values (the near-duplicate lead
    # anomaly) with a clock, leaving the column mixed-format and flaky to parse.
    for name in schema.TABLES:
        frames[name].to_csv(data_dir / f"{name}.csv", index=False,
                            date_format="%Y-%m-%d %H:%M:%S")


def _write_manifest_and_truth(sc, frames, data_version, data_dir, truth_dir, anomalies):
    created = frames["leads"]["created_at"]
    manifest = {  # OBSERVABLE: no scenario id, no cause.
        "data_version": data_version,
        "schema_version": SCHEMA_VERSION,
        "generated_at": pd.Timestamp.now("UTC").isoformat(),
        "lead_created_range": [created.min().date().isoformat(), created.max().date().isoformat()],
        "observation_cutoff": sc.data_cutoff.isoformat(),
        "row_counts": {name: int(len(df)) for name, df in frames.items()},
        "tables": list(frames.keys()),
    }
    (data_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))

    truth = {  # SEALED: never read by the engine.
        "scenario_id": sc.scenario_id,
        "title": sc.title,
        "narrative": sc.narrative,
        "data_version": data_version,
        "seed": sc.seed,
        "maturity_days": sc.maturity_days,
        "segment_mix_q1": sc.segment_mix_q1,
        "segment_mix_q2": sc.segment_mix_q2,
        "params_q1": {s: asdict(p) for s, p in sc.params_q1.items()},
        "params_q2": {s: asdict(p) for s, p in sc.params_q2.items()},
        "definition_change": {**sc.definition_change,
                              "active_from": sc.definition_change["active_from"].isoformat()},
        "concealment": sc.concealment,
        "planted_mechanisms": sc.planted_mechanisms,
        "anomaly_registry": anomalies,
    }
    (truth_dir / "ground_truth.json").write_text(json.dumps(truth, indent=2, default=str))
    (truth_dir / "README.md").write_text(
        "# SEALED GROUND TRUTH\n\n"
        "The investigation engine must never read this directory. It holds the "
        "planted causes and true parameters. Only the evaluator may open it.\n")


def _observed_summary(sc, frames, data_version) -> dict:
    """Headline metrics an analyst would see, plus the honest cohort view. For
    verification only; not written into the observable data."""
    leads, opps, bk = frames["leads"], frames["opportunities"], frames["bookings"]
    leads = leads.assign(created_q=leads["created_at"].map(_quarter_of))
    q1, q2 = f"{sc.q1_start.year}-Q1", f"{sc.q2_end.year}-Q2"

    def leads_in(q, consistent=False):
        m = leads["created_q"] == q
        if consistent:
            m &= leads["lead_type"] != sc.definition_change["new_lead_type"]
        return int(m.sum())

    won = opps[opps["is_won"]].copy()
    won["closed_q"] = won["closed_at"].map(_quarter_of)
    bk2 = bk.assign(booked_q=bk["booked_at"].map(lambda x: _quarter_of(x) if pd.notna(x) else None))

    # Cohort view: leads created in the quarter, won within maturity_days.
    won_leads = won.merge(leads[["lead_id", "created_q", "created_at"]], on="lead_id",
                          suffixes=("", "_lead"))
    won_leads["days_to_close"] = (won_leads["closed_at"] - won_leads["created_at"]).dt.days
    mature = won_leads[won_leads["days_to_close"] <= sc.maturity_days]

    def cohort(q):
        n_leads = leads_in(q, consistent=True)
        seg_rates = {}
        for s in SEGMENTS:
            ls = int(((leads["created_q"] == q) & (leads["segment"] == s)
                      & (leads["lead_type"] != sc.definition_change["new_lead_type"])).sum())
            wn = int(((mature["created_q"] == q) & (mature["segment"] == s)).sum())
            seg_rates[s] = round(wn / ls, 4) if ls else None
        wins = int((mature["created_q"] == q).sum())
        book = float(mature.loc[mature["created_q"] == q, "amount"].sum())
        return {"leads_consistent": n_leads, "wins": wins,
                "blended_win_rate": round(wins / n_leads, 4) if n_leads else None,
                "bookings": round(book, 2), "win_rate_by_segment": seg_rates}

    return {
        "data_version": data_version,
        "observed_headline": {
            "leads_q1": leads_in(q1), "leads_q2": leads_in(q2),
            "lead_growth_pct": round(100 * (leads_in(q2) / leads_in(q1) - 1), 1),
            "leads_q2_consistent_defn": leads_in(q2, consistent=True),
            "calendar_closed_won_q1": int((won["closed_q"] == q1).sum()),
            "calendar_closed_won_q2": int((won["closed_q"] == q2).sum()),
            "calendar_bookings_q1": round(float(bk2.loc[bk2["booked_q"] == q1, "booked_amount"].sum()), 2),
            "calendar_bookings_q2": round(float(bk2.loc[bk2["booked_q"] == q2, "booked_amount"].sum()), 2),
        },
        "cohort_truth_view": {"q1": cohort(q1), "q2": cohort(q2)},
        "row_counts": {name: int(len(df)) for name, df in frames.items()},
    }


if __name__ == "__main__":
    import sys
    from generator.scenario import SCENARIOS

    sc_id = sys.argv[1].upper() if len(sys.argv) > 1 else "A"
    if sc_id not in SCENARIOS:
        raise SystemExit(f"unknown scenario {sc_id!r}; choose from {sorted(SCENARIOS)}")
    summary = generate(SCENARIOS[sc_id])
    print(json.dumps(summary, indent=2, default=str))
