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
