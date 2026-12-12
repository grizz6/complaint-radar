"""How raw CFPB complaint columns become typed columns.

Shared by the local ingest and the daily AWS job, so both write identical files. Standard library
only, to keep the AWS package small.
"""

from __future__ import annotations

import re

DATE_COLUMNS = ("date_received", "date_sent_to_company")


def snake_case(name: str) -> str:
    """Convert a CSV header to snake_case, e.g. 'Date received' becomes 'date_received'."""
    return re.sub(r"[^0-9a-z]+", "_", name.strip().lower()).strip("_")


def typed_select(csv_columns: list[str]) -> str:
    """SELECT list that renames every text column and casts the dates and the complaint ID."""
    selects = []
    for column in csv_columns:
        name = snake_case(column)
        quoted = '"' + column.replace('"', '""') + '"'
        if name in DATE_COLUMNS:
            # trim() keeps DuckDB from moving a plain cast into its CSV reader, where one malformed
            # date would abort the whole load instead of becoming NULL.
            selects.append(f"TRY_CAST(trim({quoted}) AS DATE) AS {name}")
        elif name == "complaint_id":
            selects.append(f"CAST({quoted} AS BIGINT) AS {name}")
        else:
            selects.append(f"{quoted} AS {name}")
    return ", ".join(selects)
