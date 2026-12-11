"""Validation checks per source (KICKOFF.md, Section 7).

Each check function takes a DuckDB relation (a SQL FROM clause) plus any reference numbers, so the
same code runs on the full processed data and on the small files in data/samples/ in unit tests.
Only `run()` touches the network (for the CFPB API row count).
"""

from __future__ import annotations

import logging
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb

from complaint_radar.config import PROCESSED_DIR, RAW_DIR, get_source

log = logging.getLogger(__name__)

US_STATE_FIPS = {
    "01",
    "02",
    "04",
    "05",
    "06",
    "08",
    "09",
    "10",
    "11",
    "12",
    "13",
    "15",
    "16",
    "17",
    "18",
    "19",
    "20",
    "21",
    "22",
    "23",
    "24",
    "25",
    "26",
    "27",
    "28",
    "29",
    "30",
    "31",
    "32",
    "33",
    "34",
    "35",
    "36",
    "37",
    "38",
    "39",
    "40",
    "41",
    "42",
    "44",
    "45",
    "46",
    "47",
    "48",
    "49",
    "50",
    "51",
    "53",
    "54",
    "55",
    "56",
}  # fmt: skip  (50 states plus DC; Puerto Rico is 72)


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str


def _one(con: duckdb.DuckDBPyConnection, sql: str) -> tuple:
    return con.execute(sql).fetchone()


def parquet_rel(path: Path) -> str:
    """FROM clause for a Parquet file or a hive-partitioned folder of Parquet files."""
    if path.is_dir():
        return f"read_parquet('{path}/**/*.parquet', hive_partitioning=true)"
    return f"read_parquet('{path}')"


# Source A ---------------------------------------------------------------------------------------


def check_complaints(
    rel: str, today: date, api_total: int | None = None, expect_start: str = "2011-12"
) -> list[CheckResult]:
    con = duckdb.connect()
    rows, distinct_ids, null_ids = _one(
        con,
        f"SELECT count(*), count(DISTINCT complaint_id), count(*) - count(complaint_id) FROM {rel}",
    )
    out = [
        CheckResult(
            "complaint_id_unique",
            rows == distinct_ids and null_ids == 0,
            f"{rows:,} rows, {distinct_ids:,} distinct IDs, {null_ids:,} null IDs",
        )
    ]
    first, last = _one(con, f"SELECT min(date_received), max(date_received) FROM {rel}")
    out.append(
        CheckResult(
            "earliest_date_december_2011",
            first is not None and first.strftime("%Y-%m") == expect_start,
            f"earliest date_received {first}",
        )
    )
    lag = (today - last).days if last else None
    out.append(
        CheckResult(
            "latest_date_within_7_days",
            lag is not None and 0 <= lag <= 7,
            f"latest date_received {last} ({lag} days before {today})",
        )
    )
    if api_total is not None:
        diff = abs(rows - api_total) / api_total if api_total else 1.0
        out.append(
            CheckResult(
                "row_count_within_1pct_of_api",
                diff <= 0.01,
                f"file {rows:,} vs API {api_total:,} for {first} to {last} ({diff:.3%} apart)",
            )
        )
    for col, limit in (("product", 0.01), ("issue", 0.01), ("company", 0.01), ("state", 0.05)):
        nulls = _one(con, f"SELECT count(*) - count(NULLIF(trim({col}), '')) FROM {rel}")[0]
        rate = nulls / rows if rows else 1.0
        out.append(CheckResult(f"null_rate_{col}", rate <= limit, f"{nulls:,} null ({rate:.3%})"))
    values = [
        r[0]
        for r in con.execute(f"SELECT DISTINCT timely_response FROM {rel} ORDER BY 1").fetchall()
    ]
    out.append(
        CheckResult(
            "timely_values_yes_no", set(values) <= {"Yes", "No"}, f"distinct values {values}"
        )
    )
    con.close()
    return out


# Source B ---------------------------------------------------------------------------------------


def check_narrative_zips(zip_paths: list[Path], expected_count: int) -> list[CheckResult]:
    bad = []
    for path in zip_paths:
        try:
            with zipfile.ZipFile(path) as zf:
                if zf.testzip() is not None:
                    bad.append(path.name)
        except zipfile.BadZipFile:
            bad.append(path.name)
    return [
        CheckResult(
            "zip_count",
            len(zip_paths) == expected_count,
            f"{len(zip_paths)} ZIPs found, {expected_count} expected",
        ),
        CheckResult("every_zip_opens", not bad, f"{len(bad)} failed: {bad}" if bad else "all OK"),
    ]


def check_narratives(
    rel: str, complaints_rel: str | None = None, start: str = "2011-12-01", end: str = "2026-08-14"
) -> list[CheckResult]:
    con = duckdb.connect()
    has_text = "NULLIF(trim(consumer_complaint_narrative), '') IS NOT NULL"
    rows, with_text, first, last, first_text, last_text = _one(
        con,
        f"""
        SELECT count(*), count(*) FILTER ({has_text}),
               min(date_received), max(date_received),
               min(date_received) FILTER ({has_text}), max(date_received) FILTER ({has_text})
        FROM {rel}
        """,
    )
    out = [
        CheckResult(
            "date_range_matches_page",
            str(first_text) >= start and str(last_text) <= end,
            f"rows with narrative span {first_text} to {last_text} (page says {start} to "
            f"{end}); all rows span {first} to {last}",
        ),
        CheckResult(
            "narrative_non_empty",
            with_text > 0,
            f"{with_text:,} of {rows:,} rows have narrative text ({with_text / rows:.1%})",
        ),
    ]
    if complaints_rel:
        matched = _one(
            con,
            f"""
            SELECT count(*) FROM (SELECT DISTINCT CAST(complaint_id AS BIGINT) AS id FROM {rel}
                                  WHERE {has_text}) n
            SEMI JOIN (SELECT complaint_id AS id FROM {complaints_rel}) c USING (id)
            """,
        )[0]
        rate = matched / with_text if with_text else 0.0
        out.append(
            CheckResult(
                "complaint_id_match_rate_to_source_a",
                rate >= 0.95,
                f"{matched:,} of {with_text:,} narrative complaint IDs found in Source A "
                f"({rate:.2%})",
            )
        )
    con.close()
    return out


# Source C ---------------------------------------------------------------------------------------


def check_hmda(
    filers_rel: str,
    volumes_rel: str,
    year: int = 2025,
    published_range: tuple[int, int] | None = (4700, 4800),
) -> list[CheckResult]:
    con = duckdb.connect()
    filers = _one(con, f"SELECT count(DISTINCT lei) FROM {filers_rel} WHERE year = {year}")[0]
    bad_lei = _one(
        con,
        f"SELECT count(*) FROM (SELECT lei FROM {filers_rel} UNION ALL "
        f"SELECT lei FROM {volumes_rel}) WHERE length(lei) <> 20",
    )[0]
    over, negative, lenders, orig, amount = _one(
        con,
        f"""
        SELECT count(*) FILTER (WHERE originations > applications),
               count(*) FILTER (WHERE originations < 0 OR originated_amount < 0),
               count(*), sum(originations), sum(originated_amount)
        FROM {volumes_rel} WHERE year = {year}
        """,
    )
    mismatch = _one(
        con,
        f"""
        SELECT count(*) FROM {volumes_rel} v JOIN {filers_rel} f USING (lei, year)
        WHERE v.lar_records <> f.lar_records
        """,
    )[0]
    con.close()
    return [
        CheckResult(
            "filer_count_near_published",
            published_range is None or published_range[0] <= filers <= published_range[1],
            f"{filers:,} filers for {year}; "
            + (
                f"published figure about {published_range[0]:,} to {published_range[1]:,}"
                if published_range
                else "no published figure to compare against"
            ),
        ),
        CheckResult("lei_length_20", bad_lei == 0, f"{bad_lei} LEIs not 20 characters"),
        CheckResult(
            "originations_not_above_applications",
            over == 0,
            f"{over} lender-years with more originations than applications",
        ),
        CheckResult(
            "totals_plausible",
            negative == 0 and mismatch == 0 and lenders > 0,
            f"{lenders} lenders aggregated for {year}: {orig:,} originations, "
            f"${amount / 1e9:,.1f}B originated; {negative} negative values; {mismatch} lenders "
            "whose action totals differ from their filer record count",
        ),
    ]


# Source D ---------------------------------------------------------------------------------------


def check_fdic(
    institutions_rel: str, financials_rel: str, today: date, count_range=(3500, 5000)
) -> list[CheckResult]:
    con = duckdb.connect()
    active, latest, neg = _one(
        con,
        f"""
        SELECT count(*), max(REPDTE),
               count(*) FILTER (WHERE ASSET < 0 OR DEP < 0)
        FROM {institutions_rel}
        """,
    )
    fin_neg, quarters, fin_latest = _one(
        con,
        f"""
        SELECT count(*) FILTER (WHERE ASSET < 0 OR DEP < 0), count(DISTINCT REPDTE), max(REPDTE)
        FROM {financials_rel}
        """,
    )
    con.close()
    lo, hi = count_range
    age = (today - latest).days
    return [
        CheckResult(
            "active_count_plausible", lo <= active <= hi, f"{active:,} active institutions"
        ),
        CheckResult(
            "latest_report_date",
            age <= 135 and latest == fin_latest,
            f"institutions REPDTE {latest} ({age} days old); financials latest {fin_latest}, "
            f"{quarters} quarters",
        ),
        CheckResult(
            "assets_deposits_non_negative",
            neg == 0 and fin_neg == 0,
            f"{neg} negative in institutions, {fin_neg} negative in financials",
        ),
    ]


# Source E ---------------------------------------------------------------------------------------


def check_census(rel: str) -> list[CheckResult]:
    con = duckdb.connect()
    fips = {r[0] for r in con.execute(f"SELECT state_fips FROM {rel}").fetchall()}
    nulls = _one(
        con,
        f"SELECT count(*) FILTER (WHERE population IS NULL OR state_name IS NULL) FROM {rel}",
    )[0]
    con.close()
    missing = sorted(US_STATE_FIPS - fips)
    return [
        CheckResult(
            "all_states_dc_present",
            not missing,
            f"{len(fips)} rows; missing FIPS {missing}; Puerto Rico "
            f"{'present' if '72' in fips else 'absent'}",
        ),
        CheckResult("no_nulls", nulls == 0, f"{nulls} rows with nulls"),
    ]


# Runner -----------------------------------------------------------------------------------------


def run(source_id: str, today: date | None = None) -> list[CheckResult]:
    """Run every check for a source against the processed data."""
    today = today or date.today()
    complaints = PROCESSED_DIR / "cfpb_complaints"
    if source_id == "cfpb_complaints":
        from complaint_radar.http_client import PoliteClient
        from complaint_radar.ingest.cfpb_complaints import api_count

        rel = parquet_rel(complaints)
        con = duckdb.connect()
        first, last = _one(con, f"SELECT min(date_received), max(date_received) FROM {rel}")
        con.close()
        with PoliteClient() as client:
            total = api_count(client, str(first), str(last))
        return check_complaints(rel, today, api_total=total)
    if source_id == "cfpb_narratives":
        zips = sorted((RAW_DIR / source_id).glob("*.zip"))
        method = get_source(source_id)["methods"][0]
        results = check_narrative_zips(zips, int(method["expected_link_count"]))
        path = PROCESSED_DIR / source_id / "narratives.parquet"
        if not path.exists():
            return [*results, CheckResult("processed_file_exists", False, f"{path} missing")]
        return results + check_narratives(parquet_rel(path), parquet_rel(complaints))
    if source_id == "hmda":
        base = PROCESSED_DIR / "hmda"
        results = []
        for year, published in ((2025, (4700, 4800)), (2024, None)):
            for r in check_hmda(
                parquet_rel(base / "filers.parquet"),
                parquet_rel(base / "lender_volumes.parquet"),
                year=year,
                published_range=published,
            ):
                results.append(CheckResult(f"{r.name}_{year}", r.passed, r.detail))
        return results
    if source_id == "fdic":
        base = PROCESSED_DIR / "fdic"
        return check_fdic(
            parquet_rel(base / "institutions.parquet"),
            parquet_rel(base / "financials.parquet"),
            today,
        )
    if source_id == "census":
        path = PROCESSED_DIR / "census" / "state_population.parquet"
        if not path.exists():
            return [CheckResult("processed_file_exists", False, "BLOCKED: no Census data yet")]
        return check_census(parquet_rel(path))
    raise KeyError(source_id)
