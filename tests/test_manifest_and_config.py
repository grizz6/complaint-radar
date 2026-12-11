import json

from complaint_radar.config import _read_dotenv, load_sources
from complaint_radar.manifest import ProvenanceRecord, append_record, schema_fingerprint


def test_schema_fingerprint_is_stable_and_order_sensitive() -> None:
    a = schema_fingerprint([("id", "BIGINT"), ("name", "VARCHAR")])
    assert a == schema_fingerprint([("id", "BIGINT"), ("name", "VARCHAR")])
    assert a != schema_fingerprint([("name", "VARCHAR"), ("id", "BIGINT")])
    assert len(a) == 16


def test_append_record_writes_manifest_and_log(tmp_path) -> None:
    manifest, log = tmp_path / "manifest.json", tmp_path / "log.md"
    record = ProvenanceRecord("fdic", "api", "https://x.test/a", "data/raw/a.json", 1234, "ab" * 32)
    append_record(record, manifest_path=manifest, log_path=log)
    append_record(record, manifest_path=manifest, log_path=log)
    assert len(json.loads(manifest.read_text())) == 2
    assert log.read_text().count("| fdic | api |") == 2


def test_read_dotenv_ignores_comments(tmp_path) -> None:
    env = tmp_path / ".env"
    env.write_text("# comment\nCENSUS_API_KEY='abc'\nEMPTY=\n")
    assert _read_dotenv(env) == {"CENSUS_API_KEY": "abc", "EMPTY": ""}


def test_sources_registry_has_every_source_and_https_urls() -> None:
    sources = load_sources()
    assert set(sources) == {"cfpb_complaints", "cfpb_narratives", "hmda", "fdic", "census"}
    for source in sources.values():
        for method in source["methods"]:
            for key in ("url", "page_url", "expected_url"):
                if key in method:
                    assert method[key].startswith("https://"), (source["id"], key)
