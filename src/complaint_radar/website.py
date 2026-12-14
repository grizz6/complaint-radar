"""Turn the result tables into the small data files the website reads."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import duckdb

from complaint_radar.config import REPO_ROOT

log = logging.getLogger(__name__)

RESULTS_DB = REPO_ROOT / "dbt" / "target" / "complaint_radar.duckdb"
OUTPUT_DIR = REPO_ROOT / "website" / "public" / "data"

RANKINGS = """
    SELECT company, measure, complaints, prior_complaints, size_units, complaint_rate,
           rate_change_pct, has_spike_month, rank_highest_rate AS rank, not_ranked_reason
    FROM {rankings}
    ORDER BY measure, rank NULLS LAST, company
"""
RESPONSES = """
    SELECT company, closed_complaints, on_time_pct, relief_pct FROM {responses} ORDER BY company
"""
PERIOD = "SELECT DISTINCT period_start, period_end FROM {rankings}"
# Five years: the 12 months of the rankings and the 48 before them.
HISTORY = """
    SELECT company, month_received AS month, complaints, expected_complaints AS expected,
           is_jump, main_product, companies_jumping
    FROM {jumps}
    WHERE month_received BETWEEN CAST(? AS DATE) - INTERVAL 48 MONTH AND ?
    ORDER BY company, month
"""
PRODUCTS = """
    SELECT company, product_category AS product, CAST(sum(complaints) AS BIGINT) AS complaints
    FROM {monthly}
    WHERE month_received BETWEEN ? AND ?
    GROUP BY company, product_category
    ORDER BY company, complaints DESC, product
"""


def build_site_data(source: Path = RESULTS_DB, output_dir: Path = OUTPUT_DIR) -> dict[str, Any]:
    """Write the files from dbt's database, or from a folder of published Parquet files."""
    names = {k: f"mart_company_{k}" for k in ("rankings", "responses", "jumps", "monthly")}
    if source.is_dir():
        database = ":memory:"
        tables = {k: f"read_parquet('{source / f'{v}.parquet'}')" for k, v in names.items()}
    else:
        database, tables = str(source), names
    with duckdb.connect(database, read_only=not source.is_dir()) as con:
        periods = con.execute(PERIOD.format(**tables)).fetchall()
        if len(periods) != 1:
            raise ValueError(f"Expected one reporting period in the rankings, found {len(periods)}")
        summary = {
            "period_start": _clean(periods[0][0]),
            "period_end": _clean(periods[0][1]),
            "rankings": _rows(con, RANKINGS.format(**tables)),
            "responses": _rows(con, RESPONSES.format(**tables)),
        }
        companies: dict[str, dict[str, Any]] = {}
        for part, sql in (("history", HISTORY), ("products", PRODUCTS)):
            for row in _rows(con, sql.format(**tables), periods[0]):
                company = companies.setdefault(row.pop("company"), {"history": [], "products": []})
                company[part].append(row)
    _write(output_dir / "summary.json", summary)
    _write(output_dir / "companies.json", companies)
    return summary


def _write(path: Path, content: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, separators=(",", ":"), allow_nan=False))
    log.info("%s: %s bytes", path.name, f"{path.stat().st_size:,}")


def _rows(
    con: duckdb.DuckDBPyConnection, sql: str, values: Sequence[Any] = ()
) -> list[dict[str, Any]]:
    result = con.execute(sql, list(values))
    columns = [column[0] for column in result.description]
    return [dict(zip(columns, map(_clean, row), strict=True)) for row in result.fetchall()]


def _clean(value: Any) -> Any:
    """Dates become text, and numbers keep only the digits a reader could use."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return round(value, 4) if math.isfinite(value) else None
    return value
