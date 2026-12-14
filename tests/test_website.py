"""Checks for the website's data files, on a small made-up result."""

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
            COPY (
                SELECT 'Big' AS company, 900 AS closed_complaints, 99.5e0 AS on_time_pct,
                       20.0e0 AS relief_pct
            ) TO '{folder / "mart_company_responses.parquet"}' (FORMAT parquet)
            """
        )
        # One row a month for 10 years, so both ends of the chosen window are tested.
        months = "range(DATE '2017-01-01', DATE '2027-01-01', INTERVAL 1 MONTH) AS m(month)"
        con.execute(
            f"""
            COPY (
                SELECT 'Big' AS company, month::DATE AS month_received, 80 AS complaints,
                       75 AS expected_complaints, true AS is_checked, false AS is_jump,
                       NULL::VARCHAR AS main_product, 0 AS companies_jumping
                FROM {months}
            ) TO '{folder / "mart_company_jumps.parquet"}' (FORMAT parquet)
            """
        )
        con.execute(
            f"""
            COPY (
                SELECT 'Big' AS company, month::DATE AS month_received, product_category, complaints
                FROM {months} CROSS JOIN (VALUES ('Mortgage', 5), ('Credit card', 70))
                    AS p(product_category, complaints)
            ) TO '{folder / "mart_company_monthly.parquet"}' (FORMAT parquet)
            """
        )
    return folder


def test_site_data_is_valid_json_in_rank_order(tmp_path: Path) -> None:
    build_site_data(write_results(tmp_path), tmp_path / "site")
    saved = json.loads((tmp_path / "site" / "summary.json").read_text())
    assert (saved["period_start"], saved["period_end"]) == ("2025-11-01", "2026-10-31")
    assert [row["company"] for row in saved["rankings"]] == ["Small", "Big", "Tiny"]
    assert saved["rankings"][0]["rate_change_pct"] is None
    assert saved["responses"][0]["on_time_pct"] == 99.5


def test_company_history_covers_five_years_and_products_one(tmp_path: Path) -> None:
    build_site_data(write_results(tmp_path), tmp_path / "site")
    big = json.loads((tmp_path / "site" / "companies.json").read_text())["Big"]
    assert [big["history"][i]["month"] for i in (0, -1)] == ["2021-11-01", "2026-10-01"]
    assert len(big["history"]) == 60
    assert big["products"] == [
        {"product": "Credit card", "complaints": 70 * 12},
        {"product": "Mortgage", "complaints": 5 * 12},
    ]


def test_mixed_reporting_periods_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="one reporting period"):
        build_site_data(write_results(tmp_path, periods=2), tmp_path / "site")
