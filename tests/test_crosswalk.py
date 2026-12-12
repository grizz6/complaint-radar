from complaint_radar.entity.crosswalk import best_match, normalize


def test_normalize_strips_suffixes_and_punctuation() -> None:
    assert normalize("BANK OF AMERICA, NATIONAL ASSOCIATION") == "BANK OF AMERICA"
    assert normalize("JPMORGAN CHASE & CO.") == "JPMORGAN CHASE"
    assert normalize("Citibank, N.A.") == "CITIBANK"
    assert normalize("U.S. BANCORP") == "US"
    assert normalize("The Huntington National Bank") == "HUNTINGTON NATIONAL BANK"
    assert normalize(None) == ""


def test_best_match_exact() -> None:
    match = best_match("WELLS FARGO", ["WELLS FARGO", "WELLS FARGO BANK"])
    assert match is not None and match.method == "exact" and not match.needs_review


def test_best_match_fuzzy_candidate() -> None:
    match = best_match("CAPITAL ONE FINANCIAL", ["CAPITAL ONE FINANCIAL CORP X"])
    assert match is not None and match.score >= 92 and not match.needs_review


def test_best_match_subset_guard_sends_short_names_to_review() -> None:
    match = best_match("DISCOVER", ["DISCOVER FINANCIAL SERVICES BANK OF DELAWARE"])
    assert match is not None and match.score == 100 and match.needs_review


def test_best_match_unmatched_below_85() -> None:
    assert best_match("EQUIFAX", ["WELLS FARGO BANK", "CITIBANK"]) is None


def test_state_codes_cover_50_states_dc_and_pr() -> None:
    from complaint_radar.reference import STATE_CODES
    from complaint_radar.validate.checks import US_STATE_FIPS

    fips = {code for code, _ in STATE_CODES.values()}
    assert fips == US_STATE_FIPS | {"72"}


def test_normalize_joins_split_initials() -> None:
    assert normalize("U S BANCORP") == normalize("U.S. BANCORP") == "US"
    assert normalize("M&T BANK CORP") == "MT BANK"


def test_fuzzy_requires_same_first_word() -> None:
    match = best_match("CCS FINANCIAL SERVICES", ["CB FINANCIAL SERVICES"])
    assert match is not None and match.needs_review


def test_ties_prefer_closer_full_name() -> None:
    match = best_match("CAPITAL ONE FINANCIAL", ["CAPITAL", "CAPITAL ONE"])
    assert match is not None and match.target == "CAPITAL ONE"


def test_fdic_abbreviations_normalize_like_full_words() -> None:
    assert normalize("U S BCORP") == normalize("U.S. BANCORP")
    assert normalize("PNC FINL SERVICES GROUP INC") == "PNC FINANCIAL SERVICES GROUP"


def test_very_short_exact_match_goes_to_review() -> None:
    match = best_match(normalize("HW Holding, Inc"), [normalize("H&W HOLDING CO")])
    assert match is not None and match.method == "exact" and match.needs_review


def test_ties_prefer_same_first_word() -> None:
    match = best_match("TD BANK US", ["US BANK", "TD BANK"])
    assert match is not None and match.target == "TD BANK"


def test_assn_abbreviation_expands() -> None:
    assert normalize("UNITED SERVICES AUTOMOBILE ASSN") == normalize(
        "UNITED SERVICES AUTOMOBILE ASSOCIATION"
    )


def test_overrides_file_is_valid() -> None:
    from complaint_radar.entity.crosswalk import load_overrides

    overrides = load_overrides()
    assert overrides["U.S. BANCORP"]["fdic_certs"] == ["6548"]
    assert overrides["CBC Companies, Inc."]["action"] == "exclude"
    assert all(len(lei) == 20 for o in overrides.values() for lei in o["hmda_leis"])


GROUPS = {
    "HC1": {
        "holding": "U S BCORP",
        "certs": ["6548"],
        "banks": ["U.S. Bank"],
        "asset": 10,
        "dep": 5,
    }
}
HMDA = {"US BANK": {"6BYL5QZYBDK8S7L73M02"}}
ROW = {
    "cfpb_company": "U.S. BANCORP",
    "complaints_24m": 3,
    "match_method": "x",
    "needs_review": True,
}


def test_apply_override_match_rolls_up_and_clears_review() -> None:
    from complaint_radar.entity.crosswalk import apply_override

    row = apply_override(
        ROW, {"action": "match", "fdic_certs": ["6548"], "hmda_leis": []}, GROUPS, HMDA
    )
    assert row["fdic_holding_company"] == "U S BCORP"
    assert row["hmda_leis"] == "6BYL5QZYBDK8S7L73M02"  # found through the bank name
    assert row["match_method"] == "fdic:override;hmda:override"
    assert row["needs_review"] is False


def test_apply_override_exclude_and_unknown_ids() -> None:
    import pytest

    from complaint_radar.entity.crosswalk import apply_override

    row = apply_override(ROW, {"action": "exclude"}, GROUPS, HMDA)
    assert row["match_method"] == "excluded" and row["fdic_certs"] == ""
    with pytest.raises(ValueError, match="unknown IDs"):
        apply_override(
            ROW, {"action": "match", "fdic_certs": ["999"], "hmda_leis": []}, GROUPS, HMDA
        )


def _matched(name: str, certs: str = "", leis: str = "", method: str = "fdic:exact") -> dict:
    return {
        "cfpb_company": name,
        "fdic_certs": certs,
        "hmda_leis": leis,
        "match_method": method,
        "needs_review": False,
    }


def test_members_fold_a_merged_bank_into_its_new_owner() -> None:
    from complaint_radar.entity.crosswalk import company_members

    rows = [
        _matched("CAPITAL", "1;2"),
        _matched("DISCOVER", leis="LEI1", method="hmda:exact"),
        _matched("COLLECTOR", method="excluded"),
    ]
    mergers = [{"cfpb_company": "DISCOVER", "fdic_cert": 9, "into": "CAPITAL"}]
    members = company_members(rows, mergers, {"CAPITAL": "Capital"})
    assert {m["company"] for m in members} == {"Capital"}
    assert {(m["member_type"], m["member_id"]) for m in members} == {
        ("cfpb_company", "CAPITAL"),
        ("cfpb_company", "DISCOVER"),
        ("fdic_cert", "1"),
        ("fdic_cert", "2"),
        ("fdic_cert", "9"),
        ("hmda_lei", "LEI1"),
    }


def test_members_reject_shared_charters_and_missing_names() -> None:
    import pytest

    from complaint_radar.entity.crosswalk import company_members

    with pytest.raises(ValueError, match="belongs to two companies"):
        company_members([_matched("A", "1"), _matched("B", "1")], [], {"A": "A", "B": "B"})
    with pytest.raises(ValueError, match="display names"):
        company_members([_matched("A", "1")], [], {})
