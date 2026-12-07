"""
load_to_db.py
-------------
Loads the CSV files in `data/` into the PostgreSQL database created in
step 2 (`sql/01_schema.sql`).

How it works
  1. Reads the connection settings from environment variables (so no
     password is ever written in the code or committed to GitHub).
  2. In ONE transaction: empties the tables, loads each CSV with
     PostgreSQL's COPY command, and realigns the SERIAL sequences.
     If anything fails, nothing is changed (rollback).
  3. Checks that every table has as many rows as its CSV file.

The script can be run as many times as you like: it always rebuilds
the data from scratch.

Environment variables
  DB_PASSWORD   (required)  password of the PostgreSQL user
  DB_USER       (optional)  default: postgres
  DB_HOST       (optional)  default: localhost
  DB_PORT       (optional)  default: 5432
  DB_NAME       (optional)  default: construction_analytics

Usage (from the project root, with the virtual environment active):
    python src/load_to_db.py
"""

from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

import psycopg2

DATA_DIR = Path(__file__).resolve().parents[1] / "data"

# Order matters: parent tables first, so foreign keys are always satisfied.
# (table name, SERIAL column or None)
LOAD_ORDER = [
    ("contractors", "contractor_id"),
    ("projects", "project_id"),
    ("project_contractors", None),
    ("milestones", "milestone_id"),
    ("costs", "cost_id"),
    ("risks", "risk_id"),
]


def connect() -> "psycopg2.extensions.connection":
    password = os.environ.get("DB_PASSWORD")
    if not password:
        sys.exit(
            "DB_PASSWORD is not set.\n"
            "  PowerShell:  $env:DB_PASSWORD = 'your_password'\n"
            "  Mac/Linux:   export DB_PASSWORD='your_password'"
        )
    return psycopg2.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        port=int(os.environ.get("DB_PORT", "5432")),
        dbname=os.environ.get("DB_NAME", "construction_analytics"),
        user=os.environ.get("DB_USER", "postgres"),
        password=password,
    )


def csv_info(table: str) -> tuple[list[str], int]:
    """Returns (column names, number of data rows) of a table's CSV file."""
    path = DATA_DIR / f"{table}.csv"
    if not path.exists():
        sys.exit(f"Missing file: {path}\nRun `python src/generate_data.py` first.")
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        columns = next(reader)
        n_rows = sum(1 for _ in reader)
    return columns, n_rows


def load_table(cur, table: str, columns: list[str]) -> None:
    """COPY one CSV file into its table. Empty CSV fields become NULL."""
    column_list = ", ".join(columns)
    sql = f"COPY {table} ({column_list}) FROM STDIN WITH (FORMAT csv, HEADER true)"
    with (DATA_DIR / f"{table}.csv").open("r", encoding="utf-8") as f:
        cur.copy_expert(sql, f)


def main() -> None:
    expected = {table: csv_info(table) for table, _ in LOAD_ORDER}

    conn = connect()
    try:
        with conn:                       # commits on success, rolls back on error
            with conn.cursor() as cur:
                # 1) start from a clean slate
                all_tables = ", ".join(table for table, _ in LOAD_ORDER)
                cur.execute(f"TRUNCATE TABLE {all_tables} RESTART IDENTITY CASCADE")

                # 2) load every CSV
                for table, _ in LOAD_ORDER:
                    columns, _n = expected[table]
                    load_table(cur, table, columns)
                    print(f"loaded {table}")

                # 3) the CSVs brought their own IDs, so move each SERIAL
                #    sequence past the largest ID (otherwise future INSERTs
                #    that rely on the default would collide with existing rows)
                for table, serial_col in LOAD_ORDER:
                    if serial_col:
                        cur.execute(
                            f"SELECT setval(pg_get_serial_sequence('{table}', '{serial_col}'), "
                            f"(SELECT MAX({serial_col}) FROM {table}))"
                        )

        # 4) verify (separate, read-only step)
        print("\nVerification (rows in database vs rows in CSV):")
        ok = True
        with conn.cursor() as cur:
            for table, _ in LOAD_ORDER:
                cur.execute(f"SELECT COUNT(*) FROM {table}")
                in_db = cur.fetchone()[0]
                in_csv = expected[table][1]
                flag = "OK" if in_db == in_csv else "MISMATCH"
                ok &= in_db == in_csv
                print(f"  {table:<22}{in_db:>7} / {in_csv:<7} {flag}")
        conn.rollback()                  # nothing to keep from the read-only step
        if not ok:
            sys.exit("\nRow counts do not match. Please check the messages above.")
        print("\nDone. The database is ready for analysis.")
    except psycopg2.Error as err:
        sys.exit(f"\nDatabase error: {err}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()