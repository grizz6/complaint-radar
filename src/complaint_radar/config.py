"""Project paths, settings and the source registry loader."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
INBOX_DIR = DATA_DIR / "inbox"
RAW_DIR = DATA_DIR / "raw"
INTERIM_DIR = DATA_DIR / "interim"
PROCESSED_DIR = DATA_DIR / "processed"
SAMPLES_DIR = DATA_DIR / "samples"
REFERENCE_DIR = DATA_DIR / "reference"
DOCS_DIR = REPO_ROOT / "docs"
MANIFEST_PATH = DATA_DIR / "manifest.json"
ACCESS_LOG_PATH = DOCS_DIR / "data_access_log.md"
SOURCES_PATH = REPO_ROOT / "sources.yaml"

USER_AGENT = (
    "complaint-radar/0.1 (portfolio data project; https://github.com/grizz6/complaint-radar)"
)


@dataclass(frozen=True)
class Settings:
    """Runtime settings read from the environment (and an optional .env file)."""

    census_api_key: str | None = None
    alert_email: str | None = None
    min_request_interval_s: float = 1.0


def _read_dotenv(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE .env file. Lines starting with # are ignored."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_settings(env_file: Path | None = None) -> Settings:
    """Build settings from process environment, falling back to the repo .env file."""
    file_values = _read_dotenv(env_file or REPO_ROOT / ".env")

    def get(key: str) -> str | None:
        value = os.environ.get(key) or file_values.get(key)
        return value or None

    return Settings(census_api_key=get("CENSUS_API_KEY"), alert_email=get("ALERT_EMAIL"))


@lru_cache(maxsize=1)
def load_sources(path: Path = SOURCES_PATH) -> dict[str, dict[str, Any]]:
    """Load sources.yaml and return a mapping of source id to its record."""
    with path.open() as fh:
        doc = yaml.safe_load(fh)
    return {src["id"]: src for src in doc["sources"]}


def get_source(source_id: str) -> dict[str, Any]:
    """Return one source record, raising KeyError with the known ids if missing."""
    sources = load_sources()
    if source_id not in sources:
        known = ", ".join(sorted(sources))
        raise KeyError(f"Unknown source '{source_id}'. Known sources: {known}")
    return sources[source_id]
