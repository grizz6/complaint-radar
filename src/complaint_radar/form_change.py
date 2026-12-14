"""Measure whether the CFPB's August 2023 complaint form shifted complaints between products.

The rules were set in docs/form_change.md before any estimate was made.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests

from complaint_radar.config import REPO_ROOT

log = logging.getLogger(__name__)

RESULTS_DB = REPO_ROOT / "dbt" / "target" / "complaint_radar.duckdb"
# The CFPB gives August 24, but all except 5 complaints that day still used the old product names.
CHANGE = date(2023, 8, 25)
WEEKS_BEFORE, WEEKS_AFTER = 104, 52
OTHER_WINDOWS = ((104, 26), (156, 52))
# The previous form change was in April 2017, so every fake window starts after it.
FAKE_DATES = [CHANGE - timedelta(weeks=w) for w in range(52, 226, 4)]
NEARBY_WEEKS = 8


def weekly_counts(database: Path = RESULTS_DB) -> dict[str, dict[date, int]]:
    """Complaints per product and week. Every week starts on the weekday of the change."""
    with duckdb.connect() as con:
        # dbt's views point at the Parquet files by a path relative to the dbt folder.
        con.execute(f"SET file_search_path = '{REPO_ROOT / 'dbt'}'")
        con.execute(f"ATTACH '{database}' AS results (READ_ONLY)")
        con.execute("USE results")
        rows = con.execute(
            """
            SELECT
                product_category,
                CAST(? AS DATE) + 7 * CAST(
                    floor(date_diff('day', CAST(? AS DATE), date_received) / 7) AS INTEGER
                ) AS week,
                count(*)
            FROM stg_complaints
            GROUP BY ALL
            """,
            [CHANGE, CHANGE],
        ).fetchall()
    counts: dict[str, dict[date, int]] = {}
    for product, week, complaints in rows:
        counts.setdefault(product, {})[week] = complaints
    return counts


def design(before: int, after: int) -> np.ndarray:
    """Columns: constant, trend, jump, change in trend, and a yearly pattern of two waves."""
    week = np.arange(-before, after, dtype=float)
    is_after = (week >= 0).astype(float)
    year = 2 * np.pi * week / (365.25 / 7)
    waves = [f(k * year) for k in (1, 2) for f in (np.sin, np.cos)]
    return np.column_stack([np.ones_like(week), week / 52, is_after, is_after * week / 52, *waves])


def estimate(
    counts: dict[date, int],
    change: date = CHANGE,
    before: int = WEEKS_BEFORE,
    after: int = WEEKS_AFTER,
) -> dict[str, float]:
    """The jump at the change, as a share of the level expected without it."""
    y = np.array([counts.get(change + timedelta(weeks=w), 0) for w in range(-before, after)])
    fit = sm.GLM(y, design(before, after), family=sm.families.Poisson()).fit(
        cov_type="HAC", cov_kwds={"maxlags": NEARBY_WEEKS}
    )
    low, high = fit.conf_int()[2]
    return {
        "jump": float(np.expm1(fit.params[2])),
        "low": float(np.expm1(low)),
        "high": float(np.expm1(high)),
        "p_value": float(fit.pvalues[2]),
        "size": float(abs(fit.params[2])),
    }


def study(counts: dict[str, dict[date, int]]) -> dict[str, dict[str, Any]]:
    """Apply every rule except the last one, which needs judgment about outside events."""
    products = sorted(counts)
    results: dict[str, dict[str, Any]] = {p: dict(estimate(counts[p])) for p in products}
    corrected = multipletests([results[p]["p_value"] for p in products], method="holm")[1]
    for product, p_value in zip(products, corrected, strict=True):
        result = results[product]
        fakes = [estimate(counts[product], change) for change in FAKE_DATES]
        others = [
            estimate(counts[product], before=before, after=after)["jump"]
            for before, after in OTHER_WINDOWS
        ]
        result["p_corrected"] = float(p_value)
        result["fakes_smaller"] = float(np.mean([f["size"] < result["size"] for f in fakes]))
        # How often the 95% range wrongly excludes zero when nothing happened.
        result["false_alarms"] = float(np.mean([f["p_value"] < 0.05 for f in fakes]))
        result["fake_jumps"] = [f["jump"] for f in fakes]
        result["other_windows"] = others
        result["passes"] = bool(
            p_value < 0.05
            and result["fakes_smaller"] >= 0.95
            and all(np.sign(o) == np.sign(result["jump"]) for o in others)
        )
        log.info(
            "%s: %+.0f%% (%+.0f%% to %+.0f%%), corrected p %.3f, larger than %.0f%% of fakes: %s",
            product,
            100 * result["jump"],
            100 * result["low"],
            100 * result["high"],
            p_value,
            100 * result["fakes_smaller"],
            "passes" if result["passes"] else "does not pass",
        )
    return results
