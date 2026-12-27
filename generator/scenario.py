"""
Scenario definitions: the TRUE data-generating parameters.

SEALED GROUND TRUTH. The investigation engine must never import this module,
and must never read the files the generator writes under `_truth/`. Everything
here is the real mechanism behind a scenario: the segment mix per quarter, the
true within-segment win rates and deal values, the sales-cycle timing, and the
planted complications. The engine's job is to estimate these from the
observable records alone and say how confident it is.

A note on honesty of design (reviewer amendment): the world is not a clean
plant. The hero has a genuine mix shift, but within-segment win rates also
wobble a little at random, the Enterprise win rate drifts down slightly for
real, part of the "lead growth" is a reporting-definition artifact rather than
demand, and some Q2 bookings are recorded late so the revenue source understates
them. The engine should find the dominant driver (mix) and be honest about the
rest, not reverse-engineer a tidy answer.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

# The observable pipeline vocabulary lives in the contract (schema); re-exported
# here so the generator can import it alongside the scenario. A deal enters
# Discovery when the opportunity is created, advances through the open stages,
# then lands on a terminal stage. Stage entries are dated, so stage conversion,
# stage aging, and stage velocity are measurable from the data rather than
# asserted. These stage names are observable; they are not answers.
from generator.schema import PIPELINE_STAGES, STAGE_WON, STAGE_LOST  # noqa: F401

SEGMENTS = ("SMB", "Mid-Market", "Enterprise")
CHANNELS = ("inbound", "paid", "outbound", "partner")

# Lead types that exist from the start. The reporting-definition change in Q2
# adds a new, lower-intent type on top of these (see `definition_change`).
BASE_LEAD_TYPES = ("demo_request", "contact_sales", "trial_signup")


@dataclass(frozen=True)
class SegmentParams:
    """True per-segment mechanics. `win_rate` is lead-to-win at full maturity."""
    win_rate: float
    deal_value_median: float   # lognormal median of a won deal, USD
    deal_value_sigma: float    # lognormal shape; spread of deal sizes
    cycle_days_mean: float     # mean days from lead created to deal closed
    cycle_days_sigma: float


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    title: str
    narrative: str
    seed: int

    # Calendar. Warm-up leads exist before the analysis window so Q1 closes are
    # not artificially empty. Cohorts are compared at a fixed maturity, and the
    # data cutoff is late enough that Q2 cohorts are fully mature.
    warmup_start: date
    q1_start: date
    q2_end: date
    data_cutoff: date
    maturity_days: int

    leads_per_month_baseline: int
    q2_real_uplift: float        # genuine demand growth in Q2 (not the artifact)

    segment_mix_q1: dict
    segment_mix_q2: dict         # the planted shift toward low-value SMB
    channel_mix_q1: dict
    channel_mix_q2: dict

    params_q1: dict              # segment -> SegmentParams (Q1 truth)
    params_q2: dict              # segment -> SegmentParams (Q2 truth, mostly flat)

    lost_opp_rate: float         # of non-winning leads, the share that still open an opp (then lose)
    winrate_cohort_noise: float  # sd of random monthly wobble added to each segment win rate

    definition_change: dict      # the Q2 lead-definition artifact
    concealment: dict            # late/﻿missing booking recording in Q2
    anomalies: dict              # counts of controlled operational anomalies

    planted_mechanisms: list = field(default_factory=list)

    # --- Funnel timing (how a lead becomes an opp and moves through stages) ---
    # Qualification lag: mean days from a lead being created to its opportunity
    # being created. This is carved OUT of the lead-to-close cycle, so the total
    # lead-to-close timing (and the maturity math) is unchanged; only the split
    # between "waiting to be worked" and "in the pipeline" is now explicit.
    qualification_lag_days_mean: dict = field(
        default_factory=lambda: {"SMB": 4, "Mid-Market": 10, "Enterprise": 18})
    qualification_lag_cv: float = 0.4          # spread of the lag (coeff. of variation)
    # How the open-pipeline time splits across Discovery, Proposal, Negotiation.
    # Early stages run longer; a little random wobble per deal on top.
    stage_split: tuple = (0.40, 0.35, 0.25)
    # Where losing deals die. Most die mid-funnel, not at first contact.
    lost_death_stage_weights: dict = field(
        default_factory=lambda: {"Discovery": 0.30, "Proposal": 0.40, "Negotiation": 0.30})
    # Warm-up months ramp to baseline. A lower ramp means Q1 closings (fed by
    # warm-up) are modest, so the reported Q2 calendar view (fed by full Q1
    # pipeline, created before the mix shift) reads clearly up: the healthy
    # headline that masks the deteriorating Q2 cohort.
    warmup_ramp: tuple = (0.75, 0.85, 0.95)


# ---------------------------------------------------------------------------
# Scenario A - the hero. Leads up; the reported/calendar view holds up while the
# Q2 lead cohort deteriorates. Dominant true cause: the lead mix shifts toward
# SMB (low win rate, low value) and away from Enterprise, so the cohort's matured
# bookings fall, driven by far fewer high-value Enterprise deals, even though each
# segment's own win rate stays roughly flat. Complications layered on top: a Q2
# reporting-definition change inflates the lead count, Enterprise lead creation
# falls well before reported bookings do (the leading indicator), the recent
# calendar quarter still has deals that close later, within-segment win rates
# wobble, and some Q2 bookings are recorded late.
# ---------------------------------------------------------------------------
HERO = Scenario(
    scenario_id="A",
    title="Reported view lags a deteriorating Q2 cohort",
    narrative=(
        "The reported view holds up far better than the underlying business. Leads "
        "are up, and calendar bookings hold up because large Enterprise deals created "
        "before the shift keep closing in-quarter. But the Q2 lead cohort is "
        "structurally worse: the mix moved toward low-value SMB and away from "
        "Enterprise, so the cohort's matured bookings fall sharply while within-segment "
        "win rates stay roughly flat. About half the lead growth is a "
        "reporting-definition artifact. Enterprise lead creation has already dropped "
        "sharply, a leading indicator that will pull reported bookings down a quarter "
        "or two later."
    ),
    seed=20261205,
    warmup_start=date(2025, 10, 1),
    q1_start=date(2026, 1, 1),
    q2_end=date(2026, 6, 30),
    data_cutoff=date(2026, 12, 31),  # Q2 (through Jun) leads get ~180 days, longer than the longest cycle
    maturity_days=180,
    leads_per_month_baseline=3000,
    warmup_ramp=(0.6, 0.75, 0.9),    # lower warm-up so Q1 closings are modest and Q2 reads up
    q2_real_uplift=0.08,             # real demand up 8%; the rest of the headline +18% is the artifact
    segment_mix_q1={"SMB": 0.45, "Mid-Market": 0.35, "Enterprise": 0.20},
    segment_mix_q2={"SMB": 0.62, "Mid-Market": 0.28, "Enterprise": 0.10},
    channel_mix_q1={"inbound": 0.40, "paid": 0.25, "outbound": 0.20, "partner": 0.15},
    channel_mix_q2={"inbound": 0.30, "paid": 0.42, "outbound": 0.16, "partner": 0.12},
    params_q1={
        "SMB":        SegmentParams(0.060, 8_000,   0.40, 22, 8),
        "Mid-Market": SegmentParams(0.130, 35_000,  0.45, 52, 15),
        "Enterprise": SegmentParams(0.200, 140_000, 0.55, 85, 22),
    },
    params_q2={
        # Deliberately NOT perfectly flat: a small, genuine Enterprise win-rate
        # dip and tiny value drift, so the engine cannot assume "mix explains
        # everything" and must quantify a residual.
        "SMB":        SegmentParams(0.060, 8_000,   0.40, 22, 8),
        "Mid-Market": SegmentParams(0.128, 35_000,  0.45, 52, 15),
        "Enterprise": SegmentParams(0.185, 138_000, 0.55, 85, 22),
    },
    lost_opp_rate=0.55,
    winrate_cohort_noise=0.006,
    definition_change={
        "new_lead_type": "content_syndication",
        "active_from": date(2026, 4, 1),   # Q2 only
        "count": 900,                      # extra low-intent leads that inflate the count (~half the lead growth)
        "win_rate": 0.010,
        "deal_value_median": 6_000,
        "deal_value_sigma": 0.35,
        "segment_weights": {"SMB": 0.8, "Mid-Market": 0.2, "Enterprise": 0.0},
    },
    concealment={
        "booking_delay_fraction": 0.08,    # share of Q2 won deals whose booking is recorded after cutoff or missing
    },
    anomalies={
        "duplicate_leads": 24,             # integration retry re-inserts a lead
        "duplicate_bookings": 12,          # same deal booked twice
        "out_of_order_timestamps": 10,     # closed_at before created_at
        "orphan_bookings": 5,              # booking with no matching opportunity
        "amount_mismatch_bookings": 8,     # booking amount != opportunity amount
    },
    planted_mechanisms=[
        "segment_mix_shift_toward_SMB (dominant cause of the bookings decline)",
        "reporting_definition_change_inflates_Q2_lead_count (content_syndication)",
        "cohort_immaturity_distorts_calendar_quarter_closed_won",
        "small_genuine_enterprise_winrate_dip (secondary, real)",
        "late_booking_recording_understates_Q2_revenue_source (concealment)",
        "random_within_segment_winrate_wobble (noise, not signal)",
    ],
)

# ---------------------------------------------------------------------------
# Scenario B - the control. Same surface symptom (bookings soften) but a
# different true cause: the lead mix holds steady while within-segment win rates
# fall for real in the value segments (Enterprise and Mid-Market). This is an
# execution problem, not a mix problem, and it is the test of whether the engine
# diagnoses by evidence or just reaches for "mix" every time. The same
# complications sit on top at lower intensity so the read is not trivial.
# ---------------------------------------------------------------------------
EXECUTION_DIP = Scenario(
    scenario_id="B",
    title="Win rates fall inside the value segments while mix holds",
    narrative=(
        "The lead mix is steady quarter over quarter, so this is not a mix story. "
        "What changed is execution: Enterprise and Mid-Market win rates dropped "
        "materially in Q2 while SMB held, so the cohort's matured bookings fall even "
        "though volume and mix are flat. A smaller reporting-definition inflation and "
        "some late-recorded bookings sit on top, but the dominant cause is the "
        "within-segment win-rate decline."
    ),
    seed=20261227,
    warmup_start=date(2025, 10, 1),
    q1_start=date(2026, 1, 1),
    q2_end=date(2026, 6, 30),
    data_cutoff=date(2026, 12, 31),
    maturity_days=180,
    leads_per_month_baseline=3000,
    warmup_ramp=(0.6, 0.75, 0.9),
    q2_real_uplift=0.03,
    # Mix held flat: Q2 equals Q1, so the mix effect is ~zero by construction.
    segment_mix_q1={"SMB": 0.45, "Mid-Market": 0.35, "Enterprise": 0.20},
    segment_mix_q2={"SMB": 0.45, "Mid-Market": 0.35, "Enterprise": 0.20},
    channel_mix_q1={"inbound": 0.40, "paid": 0.25, "outbound": 0.20, "partner": 0.15},
    channel_mix_q2={"inbound": 0.38, "paid": 0.27, "outbound": 0.20, "partner": 0.15},
    params_q1={
        "SMB":        SegmentParams(0.060, 8_000,   0.40, 22, 8),
        "Mid-Market": SegmentParams(0.130, 35_000,  0.45, 52, 15),
        "Enterprise": SegmentParams(0.200, 140_000, 0.55, 85, 22),
    },
    params_q2={
        # The real change: a material win-rate drop in the value segments, deal
        # value and cycle unchanged. SMB holds, so this is not across-the-board noise.
        "SMB":        SegmentParams(0.060, 8_000,   0.40, 22, 8),
        "Mid-Market": SegmentParams(0.102, 35_000,  0.45, 52, 15),
        "Enterprise": SegmentParams(0.150, 140_000, 0.55, 85, 22),
    },
    lost_opp_rate=0.55,
    winrate_cohort_noise=0.006,
    definition_change={
        "new_lead_type": "content_syndication",
        "active_from": date(2026, 4, 1),
        "count": 150,                      # minor inflation, not the story
        "win_rate": 0.010,
        "deal_value_median": 6_000,
        "deal_value_sigma": 0.35,
        "segment_weights": {"SMB": 0.8, "Mid-Market": 0.2, "Enterprise": 0.0},
    },
    concealment={
        "booking_delay_fraction": 0.05,
    },
    anomalies={
        "duplicate_leads": 24,
        "duplicate_bookings": 12,
        "out_of_order_timestamps": 10,
        "orphan_bookings": 5,
        "amount_mismatch_bookings": 8,
    },
    planted_mechanisms=[
        "within_segment_winrate_dip_enterprise_midmarket (dominant cause of the bookings decline)",
        "reporting_definition_change_inflates_Q2_lead_count (content_syndication)",
        "late_booking_recording_understates_Q2_revenue_source (concealment)",
        "random_within_segment_winrate_wobble (noise, not signal)",
    ],
)

SCENARIOS = {HERO.scenario_id: HERO, EXECUTION_DIP.scenario_id: EXECUTION_DIP}
