# Increment 1: Requirements and data contract

**Status:** Draft for review. This is the Forward Deployed Engineering front of the project: who the customer is, what decision we serve, what the first release must do, and the exact data it runs on. Everything here is an assumption until a real RevOps practitioner validates it. It is written to be reusable: one representative customer, so the same engine points at any B2B SaaS company's data.

## 1. The customer (representative, not real)

A mid-market B2B SaaS company. Roughly 200 to 2,000 employees, selling to other businesses, a few hundred new customers a year. It runs Salesforce for CRM, a marketing automation tool for leads, a BI tool for reporting, and Finance in a separate system. This is deliberately a stand-in for a whole class of companies, not any one firm, so the result works in an interview, a consultancy pitch, or a real deployment without rework.

## 2. The user and the job to be done

**User:** the VP of Revenue, or the RevOps lead who serves them.

**The recurring problem, in their words:** "Our bookings look good, but I do not trust what I am seeing in pipeline creation. Are we building enough quality pipeline to sustain our targets?"

**The decision it informs:** where to intervene before a soft quarter becomes a missed one. Concretely, whether to keep funding the acquisition motion that is bringing the current lead volume, or rebalance toward segments and channels that actually convert and carry value, or fix a reporting or routing problem that is distorting the picture.

**The cost of getting it wrong:** a quarter and real budget spent on the wrong fix while the true problem runs unaddressed, and a target missed one or two quarters later when the weak pipeline matures into weak bookings.

## 3. What the first release must do

One investigation, end to end, done well. When the user asks "is our pipeline healthy enough," the tool must:

- Reconcile the headline numbers to source, so the user trusts them before reading any conclusion.
- Separate leading indicators (pipeline created, qualified leads, opportunities created, stage progression, coverage) from lagging results (closed won, bookings, win rate), and show both at the right time window.
- Run a fixed set of checks: pipeline creation trend, conversion by segment, stage aging, and data-quality distortions.
- Decompose a change in a chosen metric into volume, mix, conversion, and deal value, and say plainly that a contribution is arithmetic, not a proven cause.
- Produce a decision-first brief (the output contract in 3.5): a one-line call and the number that forces it, over decision, business impact, evidence, confidence, and a decision trigger.
- Let the user drill from any finding into the actual records behind it.
- Say "insufficient evidence" when the data does not support a conclusion, rather than inventing one.

## 3.5 The decision brief (output contract) and LLM guardrails

The output of every investigation is a decision brief, the counterpart to the data contract: a fixed structure the engine must emit, defined by the design principle in `00-specification.md` §1.6. Required components, produced by the deterministic engine and not the language layer:

- One-line headline: the call and the single number that forces it.
- Decision: do, defer, or monitor. Holding, or fixing a data issue first, is a valid decision.
- Business impact: verified magnitudes only. A conditional exposure is allowed if explicitly labeled; a point forecast of future bookings is not, unless a validated model produced it.
- Evidence: the metrics, comparisons, and records behind the finding, each carrying its analysis-run id and `data_version`.
- Confidence: Low, Moderate, or High by the fixed rubric in §1.6, with the assumptions that matter. Never a percentage chosen by the language model.
- Decision trigger: the new information that would change course, as a metric and threshold the tool can re-check where possible.

The deterministic engine emits this whole structure, with its numbers and confidence, before the language layer writes anything. The language layer then:

- Explains the findings and may request approved analytical calculations; it never invents a metric, a confidence, a cause, or a dollar benefit.
- Distinguishes an observed change, a plausible explanation, and an established cause, and never promotes one to the next without the evidence.
- Carries the analysis-run id and `data_version` on every quantitative claim.
- Says "insufficient evidence" when the data does not support a conclusion, and names the decision left open.
- Renders only the engine's structured findings; it may not add a number, a confidence, or a causal claim the engine did not produce.

## 4. The data contract

This is the heart of reuse. A customer feeds the tool by providing six tables, as CSV files to start. The canonical, machine-readable version of this contract already exists in `generator/schema.py`; this section is the business-readable version. A later read-only Salesforce connector must produce these same tables, so CSV and API are two ways to satisfy one contract.

| Table | One row is | Fields that must be present | Business meaning |
| --- | --- | --- | --- |
| `accounts` | a prospective or current customer company | account_id, segment, employee_count, created_at | the company and its size band |
| `leads` | one marketing lead | lead_id, account_id, created_at, segment, channel, lead_type | demand over time, by segment, channel, and how the lead was defined |
| `opportunities` | one sales opportunity | opportunity_id, lead_id, account_id, segment, owner_id, created_at, stage, amount, closed_at, is_won | the funnel: created after the lead is qualified, worked through stages, won or lost, for how much |
| `opportunity_stage_history` | one stage an opportunity entered | stage_event_id, opportunity_id, stage, entered_at | when each deal moved through each stage, so stage conversion, aging, and velocity are measurable |
| `activities` | one sales touch | activity_id, opportunity_id, owner_id, activity_at, activity_type | coverage and effort per deal |
| `bookings` | one recorded won-deal booking | booking_id, opportunity_id, account_id, booked_amount, booked_at | the revenue number Finance reports |

Rules the contract enforces, checked on ingestion: keys resolve (every opportunity points at a real lead and account), dates are sane, and the file is rejected with a clear message rather than analyzed when it is not. Incomplete or stale extracts are flagged, never presented as a complete current picture.

## 4.5 The metric layer contract

The data contract above defines the input. This defines the output of the metric layer: every metric is pinned down before its SQL is written, so the same engine runs at another company without silently changing its business logic.

Each metric is specified by: definition (the business meaning in one line), grain (what one row is), source (which staged tables), date field (which timestamp places it in a period), population (the rows it counts), numerator and denominator (for any rate), observation window (for example matured within 180 days, or as of a date), exclusions (for example the `content_syndication` definition artifact), and validation checks (the tests that must pass, starting with reconciliation to source).

The layer produces the six leading signals plus the lagging outcome anchors they are read against. The outcomes are calendar bookings and Closed Won, by close date, reconciled to source. The leading signals are pipeline created, segment mix, conversion (lead-to-opportunity and stage-to-stage), velocity and stage aging, coverage, and data-integrity flags. Coverage starts unweighted, open pipeline against remaining target; probability-weighted coverage is added only once the probabilities are validated against actual outcomes, because CRM stage probabilities usually are not.

A metric earns its place if it drives a decision, distinguishes a cause, or validates another metric. It does not need its own separate executive action.

The engine's answer space is open, not a menu of four. Fix lead quality, rebalance mix and routing, add capacity, and fix a data problem are the initial hypotheses it checks. It must also be able to return a different explanation the evidence supports, several contributing factors, no material problem, or insufficient evidence. And it diagnoses only what these six tables support: with no discount, loss-reason, or quota data, it cannot speak to pricing, competitive losses, or an unrealistic target, and for those it says "not assessed, no data" rather than forcing the finding into a category it can measure.

Build order follows the dependencies: bookings and opportunity creation first (the anchors), then mix, conversion, velocity, coverage, and data-quality reporting. The implementation lives in `warehouse/` (PostgreSQL and dbt). The first model, `fct_bookings_reconciliation`, reproduces reported bookings from source and ties the finance and CRM views together, with a test that fails if the number does not reconcile.

## 5. Definitions that belong to the customer

These differ company to company and must not be hardcoded. For v1 we fix one representative set and document it; making them configurable per customer is a later increment.

- What counts as a qualified lead.
- When an opportunity is considered created.
- The stage names and their order.
- Typical sales cycle by segment (this sets the maturity window; in our data it is about 85 days for Enterprise, so the cohort window is 180 days).
- Which segments exist (here: SMB, Mid-Market, Enterprise).

## 6. Deployment and operations (v1 minimum)

What makes it "a tool someone else can run," not a script on a laptop:

- One-command setup with Docker Compose, and a documented environment.
- CSV ingestion as the first data path; one read-only Salesforce API connector later, satisfying the same contract.
- A log of every analysis run, with the data version and the definitions used, so any number can be traced back.
- An operator guide: how to load data, run the analysis, and read the output.
- A hosted demonstration on synthetic data.
- Security basics: no secrets in the repository, read-only access to any real source.

## 7. Acceptance criteria

The release is done when a RevOps leader who has never seen the internals can:

1. Point the tool at a data export in the contract's shape.
2. Run the analysis and get reconciled, trusted numbers.
3. Reach the finding that current results look healthy while the newer pipeline is weaker, with the evidence shown.
4. Challenge it (for example, exclude the largest deal) and get a fresh, traceable answer.
5. Leave with a defensible next action, without the developer operating the tool.

And we measure how long that took against doing the same investigation by hand.

## 8. Out of scope for v1 (later increments, not cut)

Multi-customer configuration of the definitions in section 5, the read-only Salesforce connector, the heavy enterprise security, formal user trials, and any forecasting model. Each is planned and sequenced. One investigation ships all the way through first.
