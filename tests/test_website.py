"""Checks for the website's data file, on a small made-up result."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from complaint_radar.website import build_site_data


def write_results(folder: Path, periods: int = 1) -> Path:
    with duckdb.connect() as con:
        con.execute(
            f"""
            COPY (
                SELECT * FROM (VALUES
                    ('Big', 'all', 900, 800, 1e3, 9e-1, 12.5e0, false, 2, NULL),
                    ('Small', 'all', 100, 0, 1e1, 1e1, 'nan'::DOUBLE, true, 1, NULL),
                    ('Tiny', 'all', 5, 4, 1e0, 5e0, NULL, false, NULL, 'Too few')
                ) AS t(company, measure, complaints, prior_complaints, size_units, complaint_rate,
                       rate_change_pct, has_spike_month, rank_highest_rate, not_ranked_reason)
                CROSS JOIN (
                    SELECT DATE '2025-11-01' + i::INTEGER AS period_start,
                           DATE '2026-10-31' AS period_end
                    FROM range({periods}) AS r(i)
                )
            ) TO '{folder / "mart_company_rankings.parquet"}' (FORMAT parquet)
            """
        )
        con.execute(
            f"""
            COPY (SELECT 'Big' AS company, 900 AS closed_complaints, 99.5e0 AS on_time_pct)
            TO '{folder / "mart_company_responses.parquet"}' (FORMAT parquet)
            """
        )
    return folder


def test_site_data_is_valid_json_in_rank_order(tmp_path: Path) -> None:
    build_site_data(write_results(tmp_path), tmp_path / "site")
    saved = json.loads((tmp_path / "site" / "summary.json").read_text())
    assert (saved["period_start"], saved["period_end"]) == ("2025-11-01", "2026-10-31")
    assert [row["company"] for row in saved["rankings"]] == ["Small", "Big", "Tiny"]
    assert saved["rankings"][0]["rate_change_pct"] is None
    assert saved["responses"] == [{"company": "Big", "closed_complaints": 900, "on_time_pct": 99.5}]


def test_mixed_reporting_periods_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="one reporting period"):
        build_site_data(write_results(tmp_path, periods=2), tmp_path / "site")
