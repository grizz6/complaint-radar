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

from complaint_radar.config import DOCS_DIR, REPO_ROOT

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


def fit(
    counts: dict[date, int], change: date, before: int, after: int
) -> tuple[np.ndarray, np.ndarray, Any]:
    """Fit the model and return the weekly counts, the model's columns and the fitted result."""
    y = np.array([counts.get(change + timedelta(weeks=w), 0) for w in range(-before, after)])
    x = design(before, after)
    result = sm.GLM(y, x, family=sm.families.Poisson()).fit(
        cov_type="HAC", cov_kwds={"maxlags": NEARBY_WEEKS}
    )
    return y, x, result


def estimate(
    counts: dict[date, int],
    change: date = CHANGE,
    before: int = WEEKS_BEFORE,
    after: int = WEEKS_AFTER,
) -> dict[str, float]:
    """The jump at the change, as a share of the level expected without it."""
    _, _, result = fit(counts, change, before, after)
    low, high = result.conf_int()[2]
    return {
        "jump": float(np.expm1(result.params[2])),
        "low": float(np.expm1(low)),
        "high": float(np.expm1(high)),
        "p_value": float(result.pvalues[2]),
        "size": float(abs(result.params[2])),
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


def draw_charts(
    counts: dict[str, dict[date, int]],
    results: dict[str, dict[str, Any]],
    folder: Path = DOCS_DIR / "images",
) -> None:
    """Save the two charts in the report."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, muted, grid, blue = "#191919", "#666666", "#e4e4e4", "#257de0"
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 10, "text.color": ink})

    product = "Debt or credit management"
    y, x, result = fit(counts[product], CHANGE, WEEKS_BEFORE, WEEKS_AFTER)
    weeks = [CHANGE + timedelta(weeks=w) for w in range(-WEEKS_BEFORE, WEEKS_AFTER)]
    without = x.copy()
    without[:, 2:4] = 0
    figure, axis = plt.subplots(figsize=(8, 4.2), dpi=160)
    axis.plot(weeks, y, color="#b5b5b5", linewidth=1, label="Complaints each week")
    axis.plot(weeks[:WEEKS_BEFORE], result.fittedvalues[:WEEKS_BEFORE], color=blue, linewidth=2)
    axis.plot(
        weeks[WEEKS_BEFORE:],
        result.fittedvalues[WEEKS_BEFORE:],
        color=blue,
        linewidth=2,
        label="Model",
    )
    axis.plot(
        weeks[WEEKS_BEFORE:],
        result.predict(without)[WEEKS_BEFORE:],
        color=blue,
        linewidth=2,
        linestyle=(0, (2, 2)),
        label="Model, if the form had not changed",
    )
    axis.axvline(CHANGE, color=muted, linewidth=1.5, linestyle=(0, (6, 4)))
    axis.set_ylim(0, None)
    top = axis.get_ylim()[1]
    axis.text(CHANGE - timedelta(days=8), top * 0.97, "New form", color=muted, ha="right", va="top")
    axis.set_title(
        f"{product} complaints dropped when the form changed",
        loc="left",
        fontweight="bold",
        pad=34,
    )
    axis.legend(loc="lower left", bbox_to_anchor=(0, 1), ncols=3, frameon=False, borderaxespad=0.3)
    axis.grid(axis="y", color=grid, linewidth=0.8)
    _finish(figure, axis, muted, folder / "form_change_debt_management.png")

    order = sorted(results, key=lambda p: results[p]["jump"])
    figure, axis = plt.subplots(figsize=(8, 5), dpi=160)
    for row, name in enumerate(order):
        low, high = np.percentile(results[name]["fake_jumps"], [2.5, 97.5]) * 100
        axis.plot([low, high], [row, row], color="#d4d4d4", linewidth=9, solid_capstyle="round")
        jump = results[name]["jump"] * 100
        axis.plot(jump, row, "o", color=blue, markersize=9, markeredgecolor="white")
        axis.annotate(
            f"{jump:+.0f}%", (jump, row), (0, 8), textcoords="offset points", ha="center", size=9
        )
    axis.plot([], [], color="#d4d4d4", linewidth=9, label="Usual range on dates with no change")
    axis.plot([], [], "o", color=blue, markersize=9, label="Jump when the form changed")
    axis.axvline(0, color=muted, linewidth=1)
    axis.set_yticks(range(len(order)), order)
    axis.set_ylim(-0.6, len(order) - 0.3)
    axis.xaxis.set_major_formatter(lambda value, _: f"{value:+.0f}%" if value else "0%")
    axis.set_title(
        "Most jumps are no larger than on ordinary dates", loc="left", fontweight="bold", pad=34
    )
    axis.legend(loc="lower left", bbox_to_anchor=(0, 1), ncols=2, frameon=False, borderaxespad=0.3)
    axis.grid(axis="x", color=grid, linewidth=0.8)
    _finish(figure, axis, muted, folder / "form_change_all_products.png")


def _finish(figure: Any, axis: Any, muted: str, path: Path) -> None:
    axis.set_axisbelow(True)
    axis.spines[["top", "right", "left", "bottom"]].set_visible(False)
    axis.tick_params(colors=muted, length=0)
    figure.savefig(path, bbox_inches="tight", facecolor="white")
    log.info("Saved %s", path.name)
