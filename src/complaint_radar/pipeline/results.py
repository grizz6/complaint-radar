"""Rebuilds the result tables from the published source data, using the project's dbt models.

dbt compiles its models and tests to plain SQL when the job is packaged. This module runs that SQL
with DuckDB, in the same order dbt would, and publishes the result tables only if every data test
passes. Nothing happens when neither the source files nor the SQL have changed.
"""

from __future__ import annotations

import hashlib
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from complaint_radar.pipeline.daily_refresh import RefreshError, Store

log = logging.getLogger(__name__)

STATE_KEY = "state/results.json"
# The source tables dbt reads; each is a folder of Parquet files under processed/.
SOURCES = (
    "complaints",
    "fdic_institutions",
    "fdic_financials",
    "hmda_lender_volumes",
    "state_population",
    "company_members",
)
DOWNLOAD_THREADS = 8


def list_sources(store: Store) -> dict[str, dict[str, str]]:
    """The published files behind every source table. Fails if a table has none."""
    files = {name: store.list_files(f"processed/{name}/") for name in SOURCES}
    missing = [name for name, found in files.items() if not found]
    if missing:
        raise RefreshError(f"No published files for: {missing}")
    return files


def fingerprint(files: dict[str, dict[str, str]], bundle: dict[str, Any]) -> str:
    content = json.dumps([files, bundle], sort_keys=True).encode()
    return hashlib.sha256(content).hexdigest()


def download_sources(store: Store, files: dict[str, dict[str, str]], root: Path) -> None:
    targets = []
    for found in files.values():
        for key in found:
            path = root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            targets.append((key, path))
    with ThreadPoolExecutor(DOWNLOAD_THREADS) as pool:
        list(pool.map(lambda target: store.download(*target), targets))


def create_source_views(con: duckdb.DuckDBPyConnection, root: Path) -> None:
    con.execute("CREATE SCHEMA raw")
    for name in SOURCES:
        con.execute(
            f"CREATE VIEW raw.{name} AS SELECT * FROM read_parquet("
            f"'{root}/processed/{name}/**/*.parquet', hive_partitioning = {name == 'complaints'})"
        )


def run_models(con: duckdb.DuckDBPyConnection, bundle: dict[str, Any]) -> None:
    for model in bundle["models"]:
        kind = "TABLE" if model["is_result"] else "VIEW"
        con.execute(f"CREATE {kind} {model['name']} AS {model['sql']}")


def run_tests(con: duckdb.DuckDBPyConnection, bundle: dict[str, Any]) -> None:
    """Every test selects the rows that break a rule, so any row is a failure."""
    failures = []
    for test in bundle["tests"]:
        broken = con.execute(f"SELECT count(*) FROM ({test['sql']}) AS broken").fetchone()[0]
        if broken:
            failures.append(f"{test['name']} ({broken:,})")
    if failures:
        raise RefreshError("Results not published, data tests failed: " + "; ".join(failures))


def build_results(
    store: Store,
    work_dir: Path,
    bundle: dict[str, Any],
    *,
    memory_limit: str = "1500MB",
    threads: int = 2,
) -> dict[str, Any]:
    """Rebuild and publish the result tables if anything they depend on has changed."""
    files = list_sources(store)
    current = fingerprint(files, bundle)
    state = store.read_json(STATE_KEY) or {}
    if state.get("fingerprint") == current:
        log.info("Results are already up to date")
        return {"status": "unchanged"}

    download_sources(store, files, work_dir)
    # The compiled SQL names its database, so the file name has to match the dbt project's.
    con = duckdb.connect(str(work_dir / f"{bundle['database']}.duckdb"))
    try:
        con.execute(f"SET memory_limit = '{memory_limit}'")
        con.execute(f"SET threads = {int(threads)}")
        con.execute(f"SET temp_directory = '{work_dir / 'results_tmp'}'")
        create_source_views(con, work_dir)
        run_models(con, bundle)
        run_tests(con, bundle)
        rows = {}
        for model in bundle["models"]:
            if not model["is_result"]:
                continue
            name = model["name"]
            rows[name] = con.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            path = work_dir / f"{name}.parquet"
            con.execute(f"COPY {name} TO '{path}' (FORMAT parquet, COMPRESSION zstd)")
            store.upload(path, f"processed/{name}/{name}.parquet")
    finally:
        con.close()

    summary = {"status": "updated", "rows": rows, "tests_passed": len(bundle["tests"])}
    finished = datetime.now(UTC).isoformat(timespec="seconds")
    store.write_json(STATE_KEY, {"fingerprint": current, **summary, "finished_at": finished})
    return summary
