#!/usr/bin/env python3
"""Land the six observable CSVs into Postgres as an all-text `raw` schema.

This is the CSV ingestion path from the spec: raw arrives untyped, exactly as a
CRM/marketing/finance export would, and dbt staging is what types and cleans it.
Connection comes from the standard PG* environment variables so the same script
works against the local Docker Postgres and any deployment.
"""
import csv
import os
from pathlib import Path

import psycopg2

TABLES = ["accounts", "leads", "opportunities",
          "opportunity_stage_history", "activities", "bookings"]
ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("GTM_DATA_DIR", ROOT / "data"))


def main() -> None:
    conn = psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", ""),
        dbname=os.environ.get("PGDATABASE", "gtm"),
    )
    cur = conn.cursor()
    cur.execute("create schema if not exists raw")
    for t in TABLES:
        path = DATA / f"{t}.csv"
        with open(path, newline="") as f:
            header = next(csv.reader(f))
        cols = ", ".join(f'"{c}" text' for c in header)
        cur.execute(f'drop table if exists raw."{t}" cascade')
        cur.execute(f'create table raw."{t}" ({cols})')
        with open(path) as f:
            cur.copy_expert(
                f'copy raw."{t}" from stdin with (format csv, header true)', f)
        cur.execute(f'select count(*) from raw."{t}"')
        print(f"raw.{t}: {cur.fetchone()[0]} rows")
    conn.commit()
    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
