"""The dbt state list is SQL, so check it against the Python one it came from."""

import re
from pathlib import Path

from complaint_radar.reference import STATE_CODES

MODEL = Path(__file__).resolve().parents[1] / "dbt" / "models" / "staging" / "stg_states.sql"


def test_dbt_state_codes_match_reference() -> None:
    pairs = re.findall(r"\('(\d{2})', '([A-Z]{2})'\)", MODEL.read_text())
    assert dict((code, fips) for fips, code in pairs) == {
        code: fips for code, (fips, _) in STATE_CODES.items()
    }
