# GTM Decision Intelligence

A revenue-performance investigation tool for RevOps. It answers one hard question for a go-to-market team: the reported numbers look healthy, but is the business actually healthy, or is a problem building that the headline is hiding?

Work in progress, built in increments.

## The problem it solves

A booking is the end of a sale that started one to three months earlier, so this quarter's bookings mostly measure last quarter's selling. A team can post growing bookings while the pipeline it is creating right now quietly gets weaker. By the time the bookings line drops, the fix is a quarter too late.

In the demonstration data every reported number looks healthy: leads are up about 18 percent and calendar bookings are up, because large Enterprise deals created before the shift are still closing in-quarter. The forward book tells the opposite story. The lead mix swung from Enterprise toward SMB, so the Q2 lead cohort matures to roughly 40 percent less revenue and Enterprise lead creation has nearly halved, well before any of it reaches the bookings line. Win rates inside each segment barely move, so nobody got worse at selling. The business started buying cheaper leads and the headline has not caught up. This tool surfaces the leading indicator under the lagging one, with the evidence behind it. (Calendar bookings, cohort bookings, and pipeline created are three different measures; see `docs/03-metrics-glossary.md`.)

## What it does

- Reconciles the headline numbers to source, so they can be trusted before any conclusion.
- Separates leading indicators (pipeline created, qualified leads, opportunities, stage progression) from lagging results (closed won, bookings), at the right time window.
- Runs a fixed set of checks: pipeline creation, conversion by segment, stage aging, data-quality distortions.
- Decomposes a metric change into volume, mix, conversion, and deal value, and is explicit that a contribution is arithmetic, not a proven cause.
- Produces a one-page decision brief: what changed, what the evidence supports, what it does not, and a recommended next action.
- Says "insufficient evidence" when the data does not support a conclusion, instead of inventing one.

## How it is built

Python for the engine, PostgreSQL and dbt for the metric layer, a synthetic data generator with a sealed ground truth that benchmarks the engine honestly: the generator knows the planted cause, the engine never sees it, and a separate evaluator scores one against the other. The generator validates its own output on every run (`generator/validate.py`), and the engine reads through a single door (`contract/loader.py`) that has no path to the answers. The engine's reasoning sits behind a planner interface: a deterministic reference planner reproduces it exactly and needs no API key, and a model planner hands the same tools to an LLM. Both emit the same decision brief, and the same evaluator scores both, so the model earns its result the way the reference planner does. An integrity layer quarantines data-quality anomalies (orphan, duplicate, out-of-order, and mismatched records) before any metric touches them, and a second evaluator grades that catch against a sealed anomaly registry. A later increment adds a Streamlit workspace.

## Repository layout

- `generator/` the synthetic GTM data generator, the data contract (`schema.py`), and the validation harness (`validate.py`)
- `contract/` the single read path the engine uses (`loader.py`): validates against the contract, cannot reach the answers
- `warehouse/` the metric layer, PostgreSQL and dbt: a CSV loader, typed staging models, and the marts that reconcile reported numbers to source
- `data/` the generated, engine-visible dataset (six tables: accounts, leads, opportunities, opportunity_stage_history, activities, bookings)
- `_truth/` the sealed ground truth (the engine must never read this)
- `engine/` the investigation engine: the shared reasoning (`reason.py`) and the scripted path that reads the marts and emits a structured decision-brief finding, with no path to the truth
- `agent/` the same investigation as an agent: a tool catalog over the marts, a shared contract, the loop, and two planners (a deterministic reference planner that needs no key, and an optional model planner)
- `evaluator/` scores a finding against the sealed truth, and grades the integrity layer's catch against the sealed anomaly registry; the only component allowed to read the truth
- `forecast/` maturation-curve forecasting: learns the close-time curve from a matured cohort and forecasts a young one, with a backtest
- `scoring/` the per-lead propensity model and its expected-value reallocation output
- `decision/` the decision economics (value per lead, the priced mix or execution effect) and its chart
- `tests/` generator, contract, integrity, and engine/evaluator tests
- `docs/` design documents: the spec (`00`), the dataset design (`01`), the requirements and data contract (`02`), and the metrics glossary (`03`)

## Run it

All commands run from the repository root.

```bash
# 1. Install dependencies
pip3 install -r requirements.txt

# 2. Generate the dataset (writes data/ and the sealed _truth/)
python3 -m generator.generate

# 3. Start the local warehouse (Postgres on 5432, user and password gtm)
docker compose -f warehouse/docker-compose.yml up -d

# 4. Load the CSVs, then build and test every model
python3 -m warehouse.load_csv
cd warehouse/dbt && dbt build --profiles-dir . && cd ../..

# 5. Investigate. The reference planner is deterministic and needs no API key.
python3 -m agent.run

# 6. Optional: let a model do the reasoning (set your own key first)
export ANTHROPIC_API_KEY=...          # your key from console.anthropic.com
export AGENT_MODEL=claude-sonnet-5-5
python3 -m agent.run --planner model --runs 20

# Tests only
python3 -m pytest tests/ -q
```

## The agent, and why it runs free

The investigation runs two ways, behind one loop and one contract:

- The reference planner is deterministic. It reads every tool and reasons with the shared `build_finding`, so it needs no API key, costs nothing, and runs in CI. It is the known-good baseline that proves the pipeline is correct: `python3 -m agent.run` scores a perfect run against the sealed truth.
- The model planner hands the same tools to an LLM and lets it choose what to read and write the brief itself, under the same grounding rule. It is opt-in and uses your own key (`--planner model --runs N`). The harness then reports how often the model names the real cause and how often it stays free of unsupported claims across the runs.

The same sealed-truth evaluator scores both planners, the paid path stays optional, and the system's correctness never depends on spending money.

## Scoring leads by expected value

The diagnosis says the mix shifted; the scoring layer says what to do about it. A logistic model trained on the closed Q1 cohort predicts each lead's win probability from its observable attributes (segment, industry, channel, lead type, size), and multiplying by the segment's average deal value gives an expected value per lead. Ranked that way, the top decile of Q2 leads is worth about 90x the bottom, and the top fifth holds roughly three quarters of the expected value. The reallocation call is concrete: fund the profiles above the line (Fintech and SaaS Enterprise), starve the ones below it (Media SMB).

The model edges a segment-only baseline on ranking (AUC 0.64 against 0.63), which is the within-segment signal it found beyond the obvious segment split. One honest limit: the generator builds wins from segment and industry, so on this synthetic data the model recovers that structure rather than discovering a real-world driver. It proves the method and the calibration, not a real-world lift; on real lead data the same pipeline would learn the true signal. Run `python3 -m scoring.propensity` for the numbers and `python3 -m scoring.plot` for the chart.

## A note on the data

The data is synthetic. The generator makes it realistically messy on purpose: duplicate records, a mid-period reporting-definition change, late-recorded bookings, and a sales cycle that makes reported revenue lag the business. The data is only a means to the real test, whether the engine can investigate an unfamiliar change correctly, reproducibly, and without overstating what the evidence proves.
