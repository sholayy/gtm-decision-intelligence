# GTM Decision Intelligence

A revenue-performance investigation tool for RevOps. It answers one hard question for a go-to-market team: the reported numbers look healthy, but is the business actually healthy, or is a problem building that the headline is hiding?

Work in progress, built in increments.

## The problem it solves

A booking is the end of a sale that started one to three months earlier, so this quarter's bookings mostly measure last quarter's selling. A team can post growing bookings while the pipeline it is creating right now quietly gets weaker. By the time the bookings line drops, the fix is a quarter too late.

In the demonstration data: reported bookings are up 9 percent quarter over quarter, so every dashboard is green. But the new pipeline created that quarter is worth 46 percent less, because the lead mix swung from Enterprise to SMB. Win rates inside each segment did not move. Nobody got worse at selling. The business started buying cheaper leads and the report called it growth. This tool surfaces the red number under the green one, with the evidence behind it.

## What it does

- Reconciles the headline numbers to source, so they can be trusted before any conclusion.
- Separates leading indicators (pipeline created, qualified leads, opportunities, stage progression) from lagging results (closed won, bookings), at the right time window.
- Runs a fixed set of checks: pipeline creation, conversion by segment, stage aging, data-quality distortions.
- Decomposes a metric change into volume, mix, conversion, and deal value, and is explicit that a contribution is arithmetic, not a proven cause.
- Produces a one-page decision brief: what changed, what the evidence supports, what it does not, and a recommended next action.
- Says "insufficient evidence" when the data does not support a conclusion, instead of inventing one.

## How it is built

Python for the engine, PostgreSQL and dbt for the metric layer, a synthetic data generator with a sealed ground truth so the engine can be benchmarked honestly: the generator knows the planted cause, the engine never sees it, and a separate evaluator scores one against the other. A later increment adds a Streamlit workspace and a grounded LLM layer that explains findings without ever calculating a number itself.

## Repository layout

- `generator/` the synthetic GTM data generator and the data contract (`schema.py`)
- `data/` the generated, engine-visible dataset
- `_truth/` the sealed ground truth (the engine must never read this)
- `tests/` generator and contract tests
- `docs/` design documents: the spec (`00`), the dataset design (`01`), and the requirements and data contract (`02`)

## Run it

```bash
# Install dependencies
pip install -r requirements.txt

# Generate the dataset (writes data/ and the sealed _truth/)
python3 -m generator.generate

# Run the checks: reproducibility, referential integrity, controlled anomalies,
# ground-truth isolation, and basic realism
python3 -m pytest tests/ -q
```

## A note on the data

The data is synthetic, generated on purpose to be realistically messy (duplicate records, a mid-period reporting-definition change, cohort immaturity). The point is not the data, it is whether the engine can investigate an unfamiliar change correctly, reproducibly, and without overstating what the evidence proves.
