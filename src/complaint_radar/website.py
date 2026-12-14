"""Turn the result tables into the small data file the website reads."""

from __future__ import annotations

import json
import logging
import math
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
RESPONSES = "SELECT company, closed_complaints, on_time_pct FROM {responses} ORDER BY company"
PERIOD = "SELECT DISTINCT period_start, period_end FROM {rankings}"


def build_site_data(source: Path = RESULTS_DB, output_dir: Path = OUTPUT_DIR) -> dict[str, Any]:
    """Write summary.json from dbt's database, or from a folder of published Parquet files."""
    names = {"rankings": "mart_company_rankings", "responses": "mart_company_responses"}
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
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "summary.json"
    path.write_text(json.dumps(summary, separators=(",", ":"), allow_nan=False))
    log.info("Website data: %s rankings, %s bytes", len(summary["rankings"]), path.stat().st_size)
    return summary


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    result = con.execute(sql)
    columns = [column[0] for column in result.description]
    return [dict(zip(columns, map(_clean, row), strict=True)) for row in result.fetchall()]


def _clean(value: Any) -> Any:
    """Dates become text, and numbers keep only the digits a reader could use."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return round(value, 4) if math.isfinite(value) else None
    return value
