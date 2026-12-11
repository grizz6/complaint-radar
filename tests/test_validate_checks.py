from datetime import date

from conftest import sample_rel

from complaint_radar.validate.checks import (
    check_census,
    check_complaints,
    check_fdic,
    check_hmda,
    check_narratives,
)


def by_name(results):
    return {r.name: r for r in results}


def test_complaint_checks_on_sample(samples) -> None:
    rel = sample_rel(samples / "cfpb_complaints_sample.parquet")
    results = by_name(check_complaints(rel, today=date(2026, 12, 10), api_total=500))
    assert results["complaint_id_unique"].passed
    assert results["timely_values_yes_no"].passed
    assert results["row_count_within_1pct_of_api"].passed
    assert results["null_rate_product"].passed


def test_complaint_row_count_check_fails_when_far_from_api(samples) -> None:
    rel = sample_rel(samples / "cfpb_complaints_sample.parquet")
    results = by_name(check_complaints(rel, today=date(2026, 12, 10), api_total=600))
    assert not results["row_count_within_1pct_of_api"].passed


def test_complaint_duplicate_ids_fail() -> None:
    rel = (
        "(SELECT * FROM (VALUES (1, DATE '2011-12-01', 'P', 'I', 'C', 'MO', 'Yes'), "
        "(1, DATE '2026-12-09', 'P', 'I', 'C', 'MO', 'Maybe')) "
        "t(complaint_id, date_received, product, issue, company, state, timely_response))"
    )
    results = by_name(check_complaints(rel, today=date(2026, 12, 10)))
    assert not results["complaint_id_unique"].passed
    assert not results["timely_values_yes_no"].passed
    assert results["earliest_date_december_2011"].passed
    assert results["latest_date_within_7_days"].passed


def test_narrative_checks_on_sample(samples) -> None:
    rel = sample_rel(samples / "cfpb_narratives_sample.parquet")
    complaints = sample_rel(samples / "cfpb_narratives_sample.parquet")
    results = by_name(check_narratives(rel, complaints_rel=complaints))
    assert results["narrative_non_empty"].passed
    assert results["date_range_matches_page"].passed
    assert results["complaint_id_match_rate_to_source_a"].passed


def test_fdic_checks_on_sample(samples) -> None:
    rel = sample_rel(samples / "fdic_institutions_sample.parquet")
    results = by_name(check_fdic(rel, rel, today=date(2026, 12, 10), count_range=(400, 600)))
    assert results["assets_deposits_non_negative"].passed
    assert results["latest_report_date"].passed


def test_census_checks_detect_missing_state() -> None:
    from complaint_radar.validate.checks import US_STATE_FIPS

    values = ", ".join(f"('{f}', 'S{f}', 1000)" for f in sorted(US_STATE_FIPS))
    rel = f"(SELECT * FROM (VALUES {values}) t(state_fips, state_name, population))"
    assert all(r.passed for r in check_census(rel))
    missing_dc = rel.replace("('11', 'S11', 1000), ", "")
    assert not by_name(check_census(missing_dc))["all_states_dc_present"].passed


def test_hmda_checks_on_sample(samples) -> None:
    filers = sample_rel(samples / "hmda_filers_sample.parquet")
    volumes = sample_rel(samples / "hmda_lender_volumes_sample.parquet")
    results = by_name(check_hmda(filers, volumes, year=2025, published_range=None))
    assert results["lei_length_20"].passed
    assert results["originations_not_above_applications"].passed


def test_census_checks_on_sample(samples) -> None:
    rel = sample_rel(samples / "census_state_population_sample.parquet")
    results = by_name(check_census(rel))
    assert results["all_states_dc_present"].passed
    assert results["no_nulls"].passed
