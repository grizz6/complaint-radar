"""The results step, running the project's real dbt SQL on the sample files."""

import shutil

import duckdb
import pytest
from conftest import FolderStore
from sql_bundle import build_sql_bundle
from storage_stack import TABLES
from test_infra_storage import ATHENA_TYPES, RESULTS

from complaint_radar.pipeline.daily_refresh import RefreshError
from complaint_radar.pipeline.results import STATE_KEY, build_results

SAMPLES = {
    "complaints": "cfpb_complaints_sample.parquet",
    "fdic_institutions": "fdic_institutions_sample.parquet",
    "fdic_financials": "fdic_financials_sample.parquet",
    "hmda_lender_volumes": "hmda_lender_volumes_sample.parquet",
    "state_population": "census_state_population_sample.parquet",
    "company_members": "company_members.parquet",
}


@pytest.fixture(scope="module")
def bundle() -> dict:
    return build_sql_bundle(data="samples")


@pytest.fixture
def store(samples, tmp_path) -> FolderStore:
    store = FolderStore(tmp_path / "bucket")
    for table, sample in SAMPLES.items():
        folder = store.root / "processed" / table
        folder.mkdir(parents=True)
        shutil.copy(samples / sample, folder / "data.parquet")
    return store


@pytest.fixture
def run(store, bundle, tmp_path):
    runs = []

    def _run(**changes):
        runs.append(tmp_path / f"work{len(runs)}")
        runs[-1].mkdir()
        store.writes.clear()
        return build_results(store, runs[-1], {**bundle, **changes})

    return _run


def test_publishes_every_result_and_saves_state_last(run, store) -> None:
    summary = run()
    assert set(summary["rows"]) == RESULTS
    assert store.writes[-1] == STATE_KEY
    assert set(store.writes[:-1]) == {f"processed/{n}/{n}.parquet" for n in RESULTS}


def test_result_columns_match_the_athena_tables(run, store) -> None:
    run()
    for name in RESULTS:
        path = store.root / f"processed/{name}/{name}.parquet"
        described = duckdb.sql(f"DESCRIBE SELECT * FROM '{path}'").fetchall()
        assert {c: ATHENA_TYPES[kind] for c, kind, *_ in described} == TABLES[name], name


def test_does_nothing_until_a_source_or_the_sql_changes(run, store, bundle) -> None:
    run()
    assert run() == {"status": "unchanged"}
    assert store.writes == []
    assert run(tests=bundle["tests"][:-1])["status"] == "updated"
    path = store.root / "processed" / "state_population" / "data.parquet"
    duckdb.sql(f"SELECT * REPLACE (population + 1 AS population) FROM '{path}'").write_parquet(
        str(path) + ".new"
    )
    shutil.move(str(path) + ".new", path)
    assert run()["status"] == "updated"


def test_a_failed_data_test_publishes_nothing(run, store) -> None:
    folder = store.root / "processed" / "complaints"
    shutil.copy(folder / "data.parquet", folder / "again.parquet")  # every complaint twice
    with pytest.raises(RefreshError, match="unique_stg_complaints_complaint_id"):
        run()
    assert store.writes == []


def test_a_missing_source_is_reported(run, store) -> None:
    shutil.rmtree(store.root / "processed" / "fdic_financials")
    with pytest.raises(RefreshError, match="fdic_financials"):
        run()
