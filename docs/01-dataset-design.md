# Increment 2: Dataset design and the sealed ground-truth framework

**Status:** Built and tested (14 tests green). A correction pass added a real sales funnel, a validation harness that self-checks the data on every generate, and a single-door loader for the engine. The analytical engine comes next.
**What this delivers:** a realistic synthetic GTM dataset with a genuine funnel, the data contracts that define it, a self-check that fails loudly when the data stops matching the contract, and a wall that keeps the planted causes out of the engine's reach.

This document explains the schema, the entity relationships, the scenario parameters, and the assumptions, so the design can be defended line by line before any analysis is built on top of it.

## 1. Why generate data at all

The whole project has to prove the engine reaches the right answer *without being told it*. That is only credible if the person who built the engine did not also hand it the answer. So the generator knows the true mechanism, writes it to a sealed location, and the engine will see only the business records. The benchmark (a later increment) scores the engine against the sealed truth. This increment builds the first two of those three parts.

## 2. The entity model

Six observable tables, one row per real-world thing, wired by foreign keys.

```mermaid
erDiagram
    ACCOUNTS ||--o{ LEADS : "has"
    ACCOUNTS ||--o{ OPPORTUNITIES : "has"
    LEADS ||--o| OPPORTUNITIES : "converts to"
    OPPORTUNITIES ||--o{ ACTIVITIES : "logged against"
    OPPORTUNITIES ||--o{ OPPORTUNITY_STAGE_HISTORY : "moves through"
    OPPORTUNITIES ||--o| BOOKINGS : "booked as"
    ACCOUNTS {
      string account_id PK
      string segment
      int employee_count
    }
    LEADS {
      string lead_id PK
      string account_id FK
      datetime created_at
      string segment
      string channel
      string lead_type
    }
    OPPORTUNITIES {
      string opportunity_id PK
      string lead_id FK
      string owner_id
      datetime created_at
      string stage
      float amount
      datetime closed_at
      boolean is_won
    }
    ACTIVITIES {
      string activity_id PK
      string opportunity_id FK
      datetime activity_at
      string note
    }
    BOOKINGS {
      string booking_id PK
      string opportunity_id FK
      float booked_amount
      datetime booked_at
    }
    OPPORTUNITY_STAGE_HISTORY {
      string stage_event_id PK
      string opportunity_id FK
      string stage
      datetime entered_at
    }
```

| Table | Source it stands in for | Role in the investigation |
| --- | --- | --- |
| `accounts` | firmographic / CRM | the company and its size band (segment) |
| `leads` | marketing | demand over time, by segment, channel, and lead type |
| `opportunities` | CRM | the funnel: created after the lead is qualified, worked through stages, won or lost, for how much |
| `opportunity_stage_history` | CRM stage history | one row per stage a deal entered, with the date; makes stage conversion, aging, and velocity measurable |
| `activities` | sales engagement | coverage and effort per deal, plus free-text notes for later signal work |
| `bookings` | revenue / finance | recorded won-deal value, the number leadership reports |

Segment and channel are observable attributes. The engine may see that a lead is SMB or Enterprise. What it must *discover* is that the mix across segments shifted between quarters. No column names a cause.

The contract for every column (type, nullability, keys) lives in `generator/schema.py` as machine-readable data, so the tests check integrity without hand-written rules per table.

## 3. Scenario A: the sealed mechanism

The true parameters (in `generator/scenario.py`, mirrored into `_truth/ground_truth.json`):

| Lever | Q1 | Q2 | Note |
| --- | --- | --- | --- |
| Segment mix | SMB .45 / MM .35 / ENT .20 | SMB .62 / MM .28 / ENT .10 | the dominant cause |
| True win rate (lead to win) | SMB .060 / MM .130 / ENT .200 | SMB .060 / MM .128 / ENT .185 | roughly flat; small real ENT dip |
| Deal value (median) | SMB $8k / MM $35k / ENT $140k | ~same | mix, not price, moves bookings |
| Sales cycle (mean days) | SMB 22 / MM 52 / ENT 85 | same | lead to close; drives the reporting lag |
| Qualification lag | SMB ~4 / MM ~10 / ENT ~18 days | same | lead to opp; carved out of the cycle |
| Pipeline stages | Discovery, Proposal, Negotiation, then Closed Won/Lost | same | dated transitions in `opportunity_stage_history` |
| Real demand growth | — | +8% | genuine new demand |
| Lead volume | 3,000/month baseline | — | large enough that measured rates track the true parameters |
| Definition change | — | +900 low-intent leads | `content_syndication`, inflates the count (~half the lead growth) |
| Concealment | — | 8% of Q2 wins booked late | understates the revenue source |
| Win-rate wobble | monthly, sd .006 | same | noise, not signal |

Plus controlled operational anomalies in known counts: 24 duplicate leads, 12 duplicate bookings, 10 out-of-order timestamps, 5 orphan bookings, 8 amount mismatches. Every one is logged in the anomaly registry.

Deliberately not a clean plant: within-segment win rates wobble, Enterprise has a small *genuine* dip on top of the mix effect, and the concealment hides part of the revenue. The engine must find the dominant driver and be honest about the residual, not recover every parameter exactly.

## 4. How the hero reads (what this data actually shows)

From the generated data (`data_version f61e51804362`):

| View | Q1 | Q2 | Change |
| --- | --- | --- | --- |
| Leads | 9,009 | 10,626 | +18% |
| Leads on a consistent definition | 9,009 | 9,726 | +8% (the rest is the definition change) |
| Reported bookings (by close date) | $65.3M | $69.5M | **+6%, up** |
| Closed Won count (by close date) | 919 | 1,060 | up |
| Enterprise lead creation | 1,821 | 963 | **-47%, the leading indicator** |
| Q2 lead cohort, matured bookings | $74.0M | $43.8M | **-41%, down hard** |
| Blended cohort win rate | 11.2% | 9.6% | **-14%, down** |
| Within-segment win rate | SMB 6.9% / MM 12.4% / ENT 18.6% | SMB 6.2% / MM 13.5% / ENT 18.5% | roughly flat |

The reported line is up because big Enterprise deals already in the pipeline keep closing. The cohort line is down because the Q2 lead mix collapsed toward low-value SMB while within-segment win rates barely moved: the damage is mix, not execution. Enterprise lead creation has already halved, the earliest signal of all. The engine's job is to surface the lower rows before they become the top ones, and to tell this apart from a genuinely healthy quarter.

## 5. Assumptions and limitations

- New business only: one account per lead, no expansion or renewal.
- Deal values are lognormal around a segment median; cycles are normal around a segment mean. No seasonality beyond the planted effects.
- The snapshot is censored at the cutoff: a deal that closes after the cutoff shows as still open at its current stage. Cohorts are compared at 180-day maturity, longer than the longest sales cycle (85 days), so the comparison is not biased by clipping.
- Single currency (USD). One geography mix. These are out of scope for v1 and would be the first realism upgrades.
- Warm-up leads (Oct–Dec 2025) exist so Q1 closes have prior pipeline; they are context, not part of the Q1-vs-Q2 comparison.

## 6. The wall: ground-truth isolation

- The generator writes observable data to `data/` and the sealed truth to `_truth/`. Two directories, never crossed.
- The `data/manifest.json` carries a neutral `data_version` and row counts. It does not name the scenario or any cause. The scenario id lives only in `_truth/`.
- No observable column encodes a cause (no `true_win_rate`, no `scenario`, no `is_mix_shift`).
- A test fails if any cause word leaks into an engine-visible column or the manifest, and the validation harness re-checks this on every generate.
- The engine reads through one door, `contract/loader.py`, which imports only the contract and has no code path to the scenario parameters or `_truth/`; a test asserts its imports stay clean. The full runtime lock (a process that can see only the data directory) lands with the engine.
- `data_version` is the same in the manifest and the truth, so the evaluator can map a dataset back to its answer; the engine cannot. The version is a hash of the actual data files, so any change to a parameter that moves a row changes it.

## 7. Reproduce and verify

```bash
# From the project root. Writes data/ (observable) and _truth/ (sealed).
python3 -m generator.generate

# Validate a data directory on its own (the same self-check the generator runs).
python3 -m generator.validate

# Run the full suite: generator and contract checks, plus the integrity and
# hero-story tests added in the correction pass.
python3 -m pytest tests/ -q
```

Expect the generator to print a summary (the tables in sections 3–4) and the tests to report `14 passed`. The same seed always produces the same data, and the generator self-checks its output before returning.

## 8. What's next

Increment 3: the metric layer. Load `data/` into PostgreSQL, build the dbt models and tests that define leads, cohorts, win rate, and bookings on both the reporting-period and the fixed-maturity cohort basis, and reconcile every metric to source. No conclusions until the metrics are trustworthy.
