from datetime import date

import duckdb

from complaint_radar.complaints_sql import snake_case
from complaint_radar.ingest.cfpb_complaints import csv_to_parquet
from complaint_radar.ingest.cfpb_narratives import export_number
from complaint_radar.ingest.common import find_links
from complaint_radar.ingest.fdic import card_balances, quarter_ends
from complaint_radar.ingest.hmda import summarize_aggregations

RAW_HEADER = (
    "Date received,Product,Sub-product,Issue,Sub-issue,Company public response,Company,State,"
    "ZIP code,Tags,Submitted via,Date sent to company,Company response to consumer,"
    "Timely response?,Complaint ID\n"
)


def test_snake_case_headers() -> None:
    assert snake_case("Timely response?") == "timely_response"
    assert snake_case("ZIP code") == "zip_code"
    assert snake_case("Sub-product") == "sub_product"


def test_csv_to_parquet_partitions_and_types(tmp_path) -> None:
    csv = tmp_path / "complaints.csv"
    csv.write_text(
        RAW_HEADER
        + "2026-11-30,Mortgage,,Trouble,,,BANK A,MO,63119,,Web,2026-11-30,Closed,Yes,101\n"
        + "2026-12-01,Mortgage,,Trouble,,,BANK B,TX,07001,,Web,2026-12-02,Closed,No,102\n"
    )
    rows, schema = csv_to_parquet(csv, tmp_path / "out")
    assert rows == 2
    types = dict(schema)
    assert types["date_received"] == "DATE"
    assert types["complaint_id"] == "BIGINT"
    assert types["zip_code"] == "VARCHAR"
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["year=2026"]
    zips = duckdb.sql(
        f"SELECT zip_code FROM read_parquet('{tmp_path}/out/**/*.parquet') ORDER BY 1"
    ).fetchall()
    assert zips == [("07001",), ("63119",)]  # leading zero kept


def test_find_links_matches_text_and_resolves_relative() -> None:
    html = (
        '<a href="/ccdb/complaints.csv.zip">Download all complaint data (CSV ZIP)</a>'
        '<a href="other.zip">Other</a>'
    )
    links = find_links(
        html,
        "https://files.example.test/page/",
        lambda href, text: "download all complaint data" in text.lower(),
    )
    assert links == ["https://files.example.test/ccdb/complaints.csv.zip"]


def test_export_number() -> None:
    assert export_number("CCDB_Export_12_July_2025_through_August_2025.zip") == 12
    assert export_number("unexpected.zip") == 0


def test_quarter_ends_crosses_years() -> None:
    assert quarter_ends(date(2026, 9, 30), 4) == ["20260930", "20260630", "20260331", "20251231"]


def test_summarize_hmda_aggregations_from_live_response_shape() -> None:
    # Shape and numbers from the live 2025 response for LEI 1TMVIO1SD0RLIPEIW803.
    aggs = [
        {"count": 199, "sum": 6.0705e7, "actions_taken": "4"},
        {"count": 429, "sum": 4.1625e7, "actions_taken": "3"},
        {"count": 7, "sum": 2.5385e7, "actions_taken": "2"},
        {"count": 1311, "sum": 3.83175e8, "actions_taken": "1"},
        {"count": 1, "sum": 215000.0, "actions_taken": "6"},
        {"count": 7, "sum": 1325000.0, "actions_taken": "5"},
        {"count": 0, "sum": 0.0, "actions_taken": "7"},
        {"count": 0, "sum": 0.0, "actions_taken": "8"},
    ]
    totals = summarize_aggregations(aggs)
    assert totals["lar_records"] == 1954  # equals the filer list's count for this LEI
    assert totals["applications"] == 1953
    assert totals["originations"] == 1311
    assert totals["originated_amount"] == 3.83175e8
    assert totals["purchased_loans"] == 1


def test_parse_fred_series_converts_thousands_and_skips_missing() -> None:
    from complaint_radar.ingest.census import parse_fred_series

    text = "observation_date,MOPOP\n2024-01-01,6243.544\n2025-01-01,6270.541\n2026-01-01,.\n"
    assert parse_fred_series(text, "MOPOP") == [(2024, 6243544), (2025, 6270541)]


def test_redact_removes_api_key() -> None:
    from complaint_radar.ingest.census import redact

    url = "https://api.census.gov/data/2024/acs/acs5?get=NAME&key=abc123"
    assert "abc123" not in redact(f"HTTP 500 for {url}", "abc123")


def test_card_balances_are_in_dollars_with_real_dates() -> None:
    rows = [{"CERT": "27314", "REPDTE": "20260930", "LNCRCD": 92215000, "ID": "27314_20260930"}]
    frame = card_balances(rows)
    assert frame.columns == ["cert", "quarter", "card_balances"]
    assert frame.row(0) == (27314, date(2026, 9, 30), 92_215_000_000.0)
