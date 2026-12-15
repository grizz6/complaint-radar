"""Command line entry point: `uv run complaint-radar --help`."""

from __future__ import annotations

import importlib
import logging
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.logging import RichHandler

SOURCES = {
    "cfpb_complaints": "complaint_radar.ingest.cfpb_complaints",
    "fdic": "complaint_radar.ingest.fdic",
    "hmda": "complaint_radar.ingest.hmda",
    "census": "complaint_radar.ingest.census",
    "cfpb_narratives": "complaint_radar.ingest.cfpb_narratives",
}

app = typer.Typer(help="Complaint Radar data acquisition, validation and profiling.")
log = logging.getLogger("complaint_radar")


@app.callback()
def main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(message)s",
        handlers=[RichHandler(show_path=False)],
    )
    # httpx logs every request URL at INFO level; some URLs carry API keys, so keep it quiet.
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _selected(source: str | None, all_sources: bool) -> list[str]:
    if all_sources:
        return list(SOURCES)
    if not source:
        raise typer.BadParameter("Pass --source NAME or --all.")
    if source not in SOURCES:
        raise typer.BadParameter(f"Unknown source. Choose from: {', '.join(SOURCES)}")
    return [source]


SourceOpt = Annotated[str | None, typer.Option("--source", "-s", help="Source id")]
AllOpt = Annotated[bool, typer.Option("--all", help="Run every source in order")]


@app.command()
def fetch(source: SourceOpt = None, all_sources: AllOpt = False) -> None:
    """Download a source with the fallback loop and record provenance."""
    from complaint_radar.ingest.common import SourceBlockedError

    blocked = []
    for name in _selected(source, all_sources):
        try:
            importlib.import_module(SOURCES[name]).fetch()
        except SourceBlockedError as exc:
            log.error("%s", exc)
            blocked.append(name)
    if blocked:
        log.error("Blocked sources: %s (see docs/data_access_log.md)", ", ".join(blocked))
        raise typer.Exit(code=1)


@app.command()
def card_balances() -> None:
    """Download the credit card loans each bank holds, for the dashboard."""
    from complaint_radar.ingest.fdic import fetch_card_balances

    fetch_card_balances()


@app.command()
def validate(source: SourceOpt = None, all_sources: AllOpt = False) -> None:
    """Run the validation checks for a source."""
    from complaint_radar.validate import checks

    failed = False
    for name in _selected(source, all_sources):
        for result in checks.run(name):
            log.info("%s %s: %s", "PASS" if result.passed else "FAIL", result.name, result.detail)
            failed |= not result.passed
    if failed:
        raise typer.Exit(code=1)


@app.command()
def profile(source: SourceOpt = None, all_sources: AllOpt = False) -> None:
    """Profile a source and update docs/data_profile.md."""
    from complaint_radar.profile import profile_data

    profile_data.run([*_selected(source, all_sources)])


@app.command()
def crosswalk() -> None:
    """Build the first-pass CFPB to FDIC/HMDA company crosswalk."""
    from complaint_radar.entity import crosswalk as cw

    cw.run()


@app.command()
def classifier_data() -> None:
    """Build the training and test sets for the complaint classifier."""
    from complaint_radar.classifier.dataset import build_dataset

    build_dataset()


@app.command()
def classifier_baseline() -> None:
    """Train and score the simple complaint classifier."""
    from complaint_radar.classifier.baseline import train_baseline

    _log_scores(train_baseline())


@app.command()
def classifier_embed() -> None:
    """Turn every complaint text into numbers (about half an hour on a laptop)."""
    from complaint_radar.classifier.embed import embed_splits

    embed_splits()


@app.command()
def classifier_network() -> None:
    """Train and score the small neural network."""
    from complaint_radar.classifier.network import train_network

    _log_scores(train_network())


@app.command()
def classifier_svm() -> None:
    """Train and score the final complaint classifier."""
    from complaint_radar.classifier.svm import train_svm

    _log_scores(train_svm())


@app.command()
def classifier_alternatives() -> None:
    """Train and score Naive Bayes and gradient boosting (run embed first)."""
    from complaint_radar.classifier.alternatives import train_alternatives

    for name, results in train_alternatives().items():
        log.info("%s", name)
        _log_scores(results)


@app.command()
def jump_backtest() -> None:
    """Check how well the complaint jump rule works on past months."""
    from complaint_radar.jumps import backtest

    for period, results in backtest().items():
        log.info("%s: %s", period, ", ".join(f"{k} {v:.3g}" for k, v in results.items()))


@app.command()
def form_change() -> None:
    """Estimate how the August 2023 complaint form shifted complaints, and draw the charts."""
    from complaint_radar.form_change import draw_charts, study, weekly_counts

    counts = weekly_counts()
    draw_charts(counts, study(counts))


@app.command()
def website_data(
    source: Annotated[
        Path | None, typer.Option(help="Folder of published Parquet files (default: dbt results)")
    ] = None,
) -> None:
    """Write the data files the website reads."""
    from complaint_radar.website import RESULTS_DB, build_site_data

    build_site_data(source or RESULTS_DB)


def _log_scores(results: dict[str, Any]) -> None:
    for split in ("test", "test_2026"):
        scores = results[split]
        log.info("%s: macro F1 %.3f, accuracy %.3f", split, scores["macro_f1"], scores["accuracy"])


if __name__ == "__main__":
    app()
