# Metric layer (PostgreSQL + dbt)

Turns the six observable tables into trusted business metrics. It starts by
reproducing the reported numbers from source, so a leader believes them before
reading any conclusion, then builds the leading indicators on top.

## Run it

```bash
# 1. Generate the data (writes ../data and the sealed ../_truth)
python -m generator.generate

# 2. Start the warehouse
cd warehouse && docker compose up -d

# 3. Point your shell at it
export PGHOST=localhost PGPORT=5432 PGUSER=gtm PGPASSWORD=gtm PGDATABASE=gtm

# 4. Land the CSVs into the raw schema (untyped, as exported)
python load_csv.py

# 5. Build and test every model
cd dbt && dbt build --profiles-dir .
```

`dbt build` fails if any test fails, including the reconciliation test, so a
green build means every number ties back to source.

## Layout

- **raw**: the six CSVs landed as-is, all columns text.
- **staging** (`stg_*`): one cleaned, typed view per raw table. No business logic.
- **marts** (`fct_*`): the business metrics. The first, `fct_bookings_reconciliation`,
  reproduces reported bookings and reconciles the finance and CRM views of them.
