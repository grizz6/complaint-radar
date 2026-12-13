# /// script
# requires-python = ">=3.12"
# dependencies = ["tableauhyperapi>=0.0.27579"]
# ///
"""Turn the published result tables into Tableau data files, with readable names.

Reads data/tableau/mart_*.parquet (copied from the S3 bucket) and writes
one .hyper file per table next to them. Run with: uv run dashboards/build_extract.py
"""

from __future__ import annotations

from pathlib import Path

from tableauhyperapi import Connection, CreateMode, HyperProcess, Telemetry, escape_string_literal

DATA = Path(__file__).resolve().parents[1] / "data" / "tableau"

TABLES = {
    "Company rankings": (
        "mart_company_rankings",
        """
        company AS "Company",
        CASE measure
            WHEN 'all_per_billion_deposits' THEN 'All complaints per $1B in deposits'
            WHEN 'checking_per_billion_deposits' THEN 'Checking complaints per $1B in deposits'
            WHEN 'mortgage_per_1000_loans' THEN 'Mortgage complaints per 1,000 loans made'
        END AS "Measure",
        complaints AS "Complaints",
        prior_complaints AS "Complaints year before",
        size_units AS "Company size",
        complaint_rate AS "Complaint rate",
        prior_complaint_rate AS "Complaint rate year before",
        rate_change_pct / 100 AS "Change in rate",
        rank_highest_rate AS "Rank",
        not_ranked_reason AS "Why not ranked",
        CASE WHEN has_spike_month THEN 'One unusual month drives this change' END AS "Trend note",
        period_start AS "Period start",
        period_end AS "Period end"
        """,
    ),
    "Company responses": (
        "mart_company_responses",
        """
        company AS "Company",
        complaints AS "Complaints",
        closed_complaints AS "Closed complaints",
        on_time_pct / 100 AS "Answered on time",
        relief_pct / 100 AS "Closed with relief"
        """,
    ),
    "Company months": (
        "mart_company_monthly",
        """
        company AS "Company",
        month_received AS "Month",
        product_category AS "Product",
        complaints AS "Complaints",
        closed_complaints AS "Closed complaints",
        closed_on_time AS "Closed on time",
        closed_with_relief AS "Closed with relief",
        deposits_usd AS "Deposits"
        """,
    ),
    "State rates": (
        "mart_state_rates",
        """
        state_name AS "State",
        state_code AS "State code",
        population AS "Population",
        product_category AS "Product",
        complaints AS "Complaints",
        prior_complaints AS "Complaints year before"
        """,
    ),
}


def main() -> None:
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU) as hyper:
        for table, (source, columns) in TABLES.items():
            output = DATA / f"{table}.hyper"
            with Connection(hyper.endpoint, output, CreateMode.CREATE_AND_REPLACE) as connection:
                path = escape_string_literal(str(DATA / f"{source}.parquet"))
                connection.execute_command('CREATE SCHEMA "Extract"')
                connection.execute_command(
                    f'CREATE TABLE "Extract"."Extract" AS (SELECT {columns} FROM external({path}))'
                )
                rows, complaints = connection.execute_list_query(
                    'SELECT count(*), sum("Complaints") FROM "Extract"."Extract"'
                )[0]
            print(f"{table}: {rows:,} rows, {complaints:,} complaints")


if __name__ == "__main__":
    main()
