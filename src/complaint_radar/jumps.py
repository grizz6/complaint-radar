"""Back-test the complaint jump rule in dbt's mart_company_jumps on past months."""

from __future__ import annotations

from pathlib import Path

import duckdb

from complaint_radar.config import REPO_ROOT

RESULTS_DB = REPO_ROOT / "dbt" / "target" / "complaint_radar.duckdb"
# The rule was chosen on the first period; the second shows how it does on later months.
PERIODS = {"2017 to 2022": (2017, 2022), "2023 to 2026": (2023, 2026)}
SIZES = (1.5, 2, 3)


def backtest(database: Path = RESULTS_DB) -> dict[str, dict[str, float]]:
    """Measure the usual error, the share of months flagged and the made-up jumps caught.

    Real jumps have no official list to compare with. Instead every ordinary month is multiplied by
    a known size, and the rule has to notice.
    """
    caught = ", ".join(
        f"""avg(CASE WHEN complaints * {size} >= 1.5 * expected_complaints
                 AND complaints * {size} - expected_complaints >= 50 THEN 1 ELSE 0 END)
            FILTER (NOT is_jump)"""
        for size in SIZES
    )
    results = {}
    with duckdb.connect(str(database), read_only=True) as con:
        for name, years in PERIODS.items():
            row = con.execute(
                f"""
                WITH history AS (
                    SELECT *, lag(complaints, 12) OVER (
                        PARTITION BY company ORDER BY month_received
                    ) AS year_ago
                    FROM mart_company_jumps
                )
                SELECT
                    count(*),
                    count(*) FILTER (is_jump),
                    median(abs(complaints / expected_complaints - 1)),
                    median(abs(complaints / year_ago - 1)) FILTER (year_ago > 0),
                    {caught}
                FROM history
                WHERE is_checked AND year(month_received) BETWEEN ? AND ?
                """,
                years,
            ).fetchone()
            keys = ["months", "jumps", "usual_error", "usual_error_year_ago"]
            keys += [f"caught_x{size}" for size in SIZES]
            results[name] = dict(zip(keys, row, strict=True))
    return results
