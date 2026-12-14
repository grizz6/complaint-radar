"""Checks for the complaint form study, on made-up weekly counts."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from complaint_radar.form_change import CHANGE, FAKE_DATES, estimate, study


def made_up(jump: float, seed: int = 0) -> dict[date, int]:
    """A rising, seasonal series of about 400 complaints a week that jumps at the change."""
    week = np.arange(-332, 52)
    level = 400 * np.exp(0.1 * week / 52 + 0.1 * np.sin(2 * np.pi * week / 52.18))
    level *= np.where(week >= 0, 1 + jump, 1)
    counts = np.random.default_rng(seed).poisson(level)
    return {CHANGE + timedelta(weeks=int(w)): int(n) for w, n in zip(week, counts, strict=True)}


def test_a_known_jump_is_measured() -> None:
    result = estimate(made_up(0.3))
    assert result["jump"] == pytest.approx(0.3, abs=0.04)
    assert result["low"] < 0.3 < result["high"]


def test_only_the_product_with_a_jump_passes() -> None:
    results = study({"Jumped": made_up(-0.4), "Steady": made_up(0, seed=1)})
    assert results["Jumped"]["passes"]
    assert results["Jumped"]["jump"] < 0
    assert not results["Steady"]["passes"]


def test_fake_windows_stay_between_the_two_real_form_changes() -> None:
    assert max(FAKE_DATES) + timedelta(weeks=52) <= CHANGE
    assert min(FAKE_DATES) - timedelta(weeks=104) >= date(2017, 4, 24)
