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

Python for the engine, PostgreSQL and dbt for the metric layer, a synthetic data generator with a sealed ground truth so the engine can be benchmarked honestly: the generator knows the planted cause, the engine never sees it, and a separate evaluator scores one against the other. The generator validates its own output on every run (`generator/validate.py`), and the engine reads through a single door (`contract/loader.py`) that has no path to the answers. A later increment adds a Streamlit workspace and a grounded LLM layer that explains findings without ever calculating a number itself.

## Repository layout

- `generator/` the synthetic GTM data generator, the data contract (`schema.py`), and the validation harness (`validate.py`)
- `contract/` the single read path the engine uses (`loader.py`): validates against the contract, cannot reach the answers
- `warehouse/` the metric layer, PostgreSQL and dbt: a CSV loader, typed staging models, and the marts that reconcile reported numbers to source
- `data/` the generated, engine-visible dataset (six tables: accounts, leads, opportunities, opportunity_stage_history, activities, bookings)
- `_truth/` the sealed ground truth (the engine must never read this)
- `engine/` the investigation engine: reads the marts and emits a structured decision-brief finding, with no path to the truth
- `evaluator/` scores a finding against the sealed truth, the only component allowed to read it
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

## A note on the data

The data is synthetic, generated on purpose to be realistically messy (duplicate records, a mid-period reporting-definition change, late-recorded bookings, and a sales cycle that makes reported revenue lag the business). The point is not the data, it is whether the engine can investigate an unfamiliar change correctly, reproducibly, and without overstating what the evidence proves.
