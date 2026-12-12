# GTM Decision Intelligence — v1 Specification

**Status:** Draft for review (Increment 1). Design only. No engine code until this is agreed.
**Owner:** Sola Agagu
**Scope:** One end-to-end investigation of a single revenue-performance change, with a benchmark that proves it beats a naive read.

## 0. What this is, in one line

Dirty multi-source GTM data goes in. A reconciled, decomposed, defensible decision brief comes out, with every number traceable to its source and an honest statement of what the evidence does not prove.

It is an investigation engine, not a dashboard. The value is the reasoning from untrusted data to a decision a leader will act on.

## 1. The hero question

> Leads are up and reported bookings look healthy. Is the business actually fine, or is there a problem the headline is hiding? What does the data support, and what should leadership do?

The shape the demo generates (Q1 baseline vs Q2), and the point of the scenario:

| View | Q1 | Q2 | Change |
| --- | --- | --- | --- |
| Leads | baseline | +18% | up |
| Reported bookings (by close date) | baseline | +6% | up |
| Enterprise lead creation | baseline | -47% | the leading indicator |
| Q2 lead cohort, matured bookings | baseline | -41% | down hard |

The reported numbers look fine, even good. Marketing points at the lead growth and the paid channel. But the Q2 lead cohort is worth far less in future bookings, and about half the "growth" is a reporting-definition change rather than real demand. The question is whether anyone catches the structural problem before it reaches the P&L.

### Why this question is worth building

Reported bookings lag the business by a sales cycle. The large Enterprise deals already in the pipeline keep closing and prop up the current quarter, so a mix shift that guts future bookings stays invisible in the headline for a quarter or two. The naive read celebrates lead growth. A sharp analyst who looks at the lead cohort on a consistent definition sees the mix collapse and the coming cliff. The decision changes completely: pour more budget into the paid channel that is driving low-value volume, or rebalance toward the segments that actually convert and carry value. Same data, opposite decision, and the cost of the wrong one is a booking cliff next quarter.

## 1.5 Who it is for, the decision it changes, and the cost of being wrong

A correct diagnosis is not automatically a product. This section is the test the whole thing has to pass.

**User.** The RevOps or revenue-strategy leader who gets handed "why did bookings fall," the analyst who serves them, or a forward-deployed engineer delivering to them. Today they spend days on ad hoc SQL and arguing about whose number is right before anyone can act.

**The decision it changes.** The three people in the room point at three different fixes, and each is a different budget and a different owner:
- Fix lead quality (marketing spend, a quarter of program work).
- Rebalance targeting and routing (an ops change, fast and cheap).
- Add capacity (headcount).
The engine's job is to say which one the evidence supports, so leadership funds the right one instead of the loudest one.

**Cost of getting it wrong.** Fund a lead-quality program when the real driver is mix, and you spend a quarter and real marketing dollars on the wrong fix, the bookings gap persists, and the forecast keeps missing. The cost of a misattribution is the wasted intervention plus every month the true cause runs unaddressed.

**The bar, stated plainly.** The product earns its place only if a leader reaches a defensible action with *less manual investigation* than the status quo, not just a better-written brief. Speed to a traceable, defensible decision is a feature, ranked alongside accuracy, not below it.

## 1.6 Decision-first, evidence-backed

The product earns trust through its analysis and earns adoption through the decisions it helps people make. Every investigation produces a one-line headline, the call and the single number that forces it, over five backing components:

| Component | Answers |
| --- | --- |
| Decision | What should leadership do, defer, or monitor? Holding, or fixing a data issue first, is a valid decision, not an analytical failure. |
| Business impact | What is at stake, in verified magnitudes only. A conditional exposure is allowed if labeled; never a point forecast. |
| Evidence | Which metrics, comparisons, and records support the finding, each traceable to an analysis run and `data_version`. |
| Confidence | Low, Moderate, or High by a fixed rubric, with the assumptions that matter. |
| Decision trigger | What new information would change course, as a metric and threshold the tool can re-check where possible. |

Confidence and the trigger carry equal weight with the recommendation; they are not footnotes. Decision-first anchors the reader on the call, so the uncertainty has to sit next to it, not beneath it.

Confidence is not a percentage the language model picks. The rubric: **High** when the headline reconciles to source, the effect exceeds the data's noise band, no unresolved anomaly touches the metrics involved, and the claim is an observed change or an established cause; **Moderate** when the link to the decision rests on a plausible rather than an established mechanism, or a known anomaly touches a supporting metric; **Low or insufficient** when a required number does not reconcile, the effect is within the noise band, or the key link is unestablished, in which case the brief names the unresolved decision and what it would take to resolve it.

The deterministic engine emits this structure, with its numbers and its confidence, before the language layer writes a word. The output contract and the language-layer guardrails are in `02-requirements.md` §3.5.

**Illustrative** (the engine will fill this from the hero's real figures): reported bookings are up 6% while Enterprise pipeline creation has fallen 47%. **Decision:** review Enterprise coverage before approving more acquisition spend. **Confidence:** Moderate, the creation drop is observed but its effect on future bookings is not yet established. **Trigger:** evidence that existing Enterprise pipeline already covers the target. The brief does not tell Marketing to cut SMB spend; that needs segment economics and acquisition costs we do not yet have.

## 2. The planted truth for the hero (sealed from the engine)

The data generator knows this. The engine never sees it. The evaluator checks the engine's findings against it.

- **Primary cause: a lead mix shift.** Low-value, low-converting SMB leads grew; Enterprise shrank. Within each segment, win rate and deal value are roughly flat period over period. The booking decline is mostly mix, not deterioration.
- **Trap 1, a reporting-definition change.** In Q2 the lead definition broadened (a lower-intent source started counting as a lead). This inflates the Q2 lead count and depresses blended conversion on its own, a measurement artifact, not a real decline.
- **Trap 2, cohort immaturity.** Recent-cohort leads have had less time to convert, so a reporting-period conversion comparison understates Q2. A naive analyst reads this as a drop.

A correct brief concludes: the booking decline is mostly a mix shift, partly a measurement artifact from the definition change, and within-segment performance is stable. Recommended action: rebalance targeting and routing toward the higher-value segment and fix the lead definition. Lead quality and capacity are not supported by the evidence.

## 3. Architecture principle: the three-way wall

This is the integrity backbone. Three separate modules, and the wall between them is enforced in code, not by good intentions.

- **Generator.** Produces the synthetic data and writes the hidden ground truth (planted causes, true segment parameters) to a sealed file.
- **Engine.** Reads only the business data. It must not import the ground truth or any scenario label. If it can see the answer, it is an answer key, not an investigation.
- **Evaluator.** Reads both the engine's findings and the sealed ground truth, and scores one against the other.

Enforcement: the ground truth lives in a path the engine has no reference to, and a test asserts the engine package does not import the generator's truth module.

## 4. Metric dictionary

Every metric gets an unambiguous grain, denominator, time window, and source. Conclusions come after this is fixed, never before.

| Metric | Grain | Definition | Window | Source |
| --- | --- | --- | --- | --- |
| Lead | one lead record | A prospect record under a **consistent** definition reconstructed across both periods, so the Q2 definition change does not inflate the count | created in period | marketing/leads |
| Lead cohort | month | Leads grouped by creation month, for maturity-aware conversion | n/a | derived |
| Opportunity | one opp | An opp created from a lead | created in period | CRM |
| Closed Won | one opp | Opp reaching the won stage | won date | CRM |
| Win rate (lead to win) | cohort x segment | Won deals divided by leads, measured at a **fixed maturity** (e.g. 90 days after lead creation) so cohorts are comparable | fixed maturity | derived |
| Average deal value | cohort x segment | Mean Closed Won amount | at win | CRM revenue |
| Bookings | cohort x segment | Leads x win rate x average deal value | attributed to lead cohort | derived |
| Segment | — | Company-size band (SMB, Mid-Market, Enterprise), primary. Channel (inbound, paid, outbound, partner), secondary | — | CRM/firmographic |

Two views, on purpose:
- **Reporting-period view**, what leadership sees: deals won in the quarter. It conflates cohorts and maturity, which is how the naive read goes wrong.
- **Cohort view**, what the analysis uses: leads created in a period and their outcomes at a fixed maturity. This is the honest basis for comparison and for the decomposition. The engine reconciles the two and explains the difference.

## 5. The decomposition (the technical core)

Bookings for a segment `s`:

```
Bookings_s = Leads_s  x  WinRate_s  x  AvgDealValue_s
```

Total bookings, written to separate volume from mix:

```
Bookings = TotalLeads  x  SUM_s ( mix_s x WinRate_s x AvgDealValue_s )
           where mix_s = Leads_s / TotalLeads   (shares sum to 1)
```

The change from Q1 to Q2 breaks into four drivers:

1. **Volume** — total leads changed.
2. **Mix** — the share of leads across segments changed (shares, with within-segment rates held fixed). This is the hero's real driver.
3. **Within-segment conversion** — each segment's win rate changed.
4. **Deal value** — each segment's average value changed.

Requirement: the four contributions must reconcile to the total change exactly, with any residual named, not hidden. Method decision to confirm in the build increment: a Shapley-style decomposition (average each driver's marginal effect across all orderings) gives an exact, symmetric split with no leftover and is the most defensible to explain in an interview. LMDI is the alternative and a good cross-check. Conversion is always measured on mature cohorts so a maturity artifact cannot masquerade as a conversion drop.

This is the part you will be able to derive and defend by hand, not just run.

## 6. Dataset design

A realistic synthetic company, roughly 12 months, a few thousand leads across ~500 customers, four sources: marketing leads, CRM opportunities, sales activity, and revenue/bookings.

Realistic mess, on purpose:
- Duplicate leads and duplicate opportunities (integration retries).
- Invalid or out-of-order timestamps.
- The Q2 lead-definition change (Trap 1).
- Immature recent cohorts (Trap 2).
- A handful of free-text sales notes, for the later LLM signal step. Treated as hypotheses, never facts.

The generator writes a sealed ground-truth ledger: the true segment parameters, the planted causes, and the labels for every seeded anomaly.

## 7. The benchmark

Five scenarios, each with a known cause, run through the same engine. The engine is tailored to none of them.

| Scenario | Underlying truth |
| --- | --- |
| A | Conversion falls because lead mix shifts (the hero) |
| B | Sales capacity drops and pipeline progression slows |
| C | Reporting appears to decline because of a data-quality or definition problem |
| D | Deal values fall while win volume holds |
| E | No material change, normal variation |

Baseline: a competent analyst's SQL, lead growth, Closed Won, blended conversion, bookings, and basic segment cuts. Credible, not a strawman. The engine earns its keep only by handling what the baseline misses: cohort maturity, mix, definition changes, and uncertainty.

Scored on:

| Measure | What it proves |
| --- | --- |
| Numerical accuracy | Reported metrics are correct |
| Ground-truth identification | It found the planted driver |
| Unsupported claims | It did not assert explanations the data does not support |
| Data-quality sensitivity | Corrupted records did not change the conclusion |
| Reproducibility | Another analyst can trace every number |
| Decision usefulness | The brief names a defensible next action, its owner, and how to measure it |
| Investigation effort | Steps and wall-clock time to a defensible answer, engine vs the manual baseline |

Explicit bar: saying "insufficient evidence" on scenario E counts as a win. Inventing a root cause there is a failure.

Effort is a first-class result, not a footnote. The benchmark records how much manual work the engine removes: the number of analysis steps and the time to a defensible conclusion, engine versus the baseline manual path. A correct answer that still takes a leader two days of SQL is not yet a product. The target is minutes to a traceable decision, with the brief naming the action, the owner, and the measure of success, so the leader acts instead of reopening the investigation.

## 8. Stack, interface, and the LLM boundary

- PostgreSQL for raw and modeled data.
- dbt for transformations, metric definitions, and tests (a deliberate skill target).
- Python for the diagnostic engine and the decomposition.
- Streamlit for a thin investigation workspace, two or three views, built last, only after the engine's results are trustworthy. No FastAPI, no React, no intervention tracker in v1; those are product-stage, not proof-of-concept.
- One source of truth. The deterministic pipeline emits a single machine-readable findings artifact (metrics, comparisons, evidence references, limitations, candidate actions). The brief and the dashboard both read that artifact and nothing else. The dashboard never recalculates a metric, so it can never contradict the brief. This is the rule that lets the dashboard interrogate the evidence (section 1.5) without becoming a second, conflicting analysis.
- The LLM narration layer is added only after the deterministic pipeline works, and it only turns the findings artifact into prose. It never calculates a number or sources a cause, and its output is checked against the artifact for invented figures. Sales-note signals are hypotheses the deterministic analysis must confirm.

## 9. What you will be able to do after each increment

The software deliverable and the learning deliverable carry equal weight.

1. **Spec (this doc).** Explain the question, the metric definitions, and why the cohort view is the honest one.
2. **Dataset + ground truth.** Explain how the data is generated, where the wall is, and why the engine cannot cheat.
3. **Metric layer (Postgres + dbt).** Write the core SQL for the metrics yourself and reconcile each to source.
4. **Decomposition.** Derive the four-driver split by hand and defend the method and the residual.
5. **Hypothesis tests.** Say which claims the data supports, which it does not, and why correlation is not cause.
6. **Brief + benchmark.** Produce the one-page decision brief and show it beats the baseline on the five scenarios, on accuracy and on effort.
7. **Investigation workspace (Streamlit).** Build the two-to-three view dashboard over the findings artifact: the headline with the decomposition, a drill from any driver into the contributing records and the reconciliation behind them, and the decision brief. It reads the validated findings only, never recalculates. One what-if (exclude the largest deal) is a stretch, not core; everything else is viewing evidence, not new computation.
8. **LLM narration.** Add grounded narration and prove it invents nothing.

## 10. Success criterion

A skeptical RevOps director asks "why did bookings fall," and gets an analytically rigorous, traceable, decision-useful answer. A skeptical analytics engineer reproduces every number behind it. And when nothing really changed, the engine says so.
