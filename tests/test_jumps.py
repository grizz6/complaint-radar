"""Checks for the jump back-test, on a small made-up table."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from complaint_radar.jumps import backtest


def test_backtest_counts_jumps_and_made_up_jumps(tmp_path: Path) -> None:
    database = tmp_path / "results.duckdb"
    with duckdb.connect(str(database)) as con:
        con.execute(
            """
            CREATE TABLE mart_company_jumps AS
            SELECT * FROM (VALUES
                ('A', DATE '2023-01-01', 100, 100, true, false),
                ('A', DATE '2023-02-01', 300, 100, true, true),
                -- Doubling 40 adds only 40, so the rule misses it; tripling adds 80.
                ('B', DATE '2023-01-01', 40, 40, true, false),
                ('C', DATE '2023-01-01', 5, 5, false, false)
            ) AS t(company, month_received, complaints, expected_complaints, is_checked, is_jump)
            """
        )
    results = backtest(database)["2023 to 2026"]
    assert results["months"] == 3
    assert results["jumps"] == 1
    assert results["caught_x1.5"] == pytest.approx(0.5)
    assert results["caught_x2"] == pytest.approx(0.5)
    assert results["caught_x3"] == pytest.approx(1)
