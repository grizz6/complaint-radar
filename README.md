# Complaint Radar

Which banks and lenders have a consumer complaint problem once you account for their size, where is it
getting worse, and how quickly do they respond?

Raw complaint counts are misleading: the largest banks receive the most complaints simply because they have
the most customers. Complaint Radar joins the CFPB Consumer Complaint Database to measures of company size
(FDIC deposits and assets, HMDA mortgage volume) and to state population, so companies and regions can be
compared fairly.

## Status

Phase 0 (environment, data acquisition, validation and profiling) is complete: five sources
acquired and all 27 validation checks passing. See [docs/progress.md](docs/progress.md),
[docs/data_profile.md](docs/data_profile.md) and [docs/architecture.md](docs/architecture.md).

## Data sources

All sources are free, public US government data.

| Source | Publisher | Used for |
|---|---|---|
| Consumer Complaint Database | CFPB | Complaints, products, issues, company responses |
| Complaint narratives archive | CFPB | Historical complaint text (Dec 2011 to Aug 2026) |
| HMDA Data Browser | FFIEC / CFPB | Mortgage applications and originations per lender |
| BankFind Suite | FDIC | Bank assets, deposits and holding companies |
| American Community Survey | US Census Bureau | State population |

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12 or newer.

```bash
uv sync
git config core.hooksPath .githooks   # once per fresh clone: enables the commit identity guard
uv run pytest
uv run complaint-radar fetch --all      # downloads about 1.7 GB; needs about 20 GB free while converting
uv run complaint-radar validate --all
uv run complaint-radar profile --all    # also writes local samples used by some tests
uv run complaint-radar crosswalk
```

Data files are never committed. Tests that need the local samples skip when they are absent.

## Project layout

| Path | Contents |
|---|---|
| `src/complaint_radar/` | Ingestion, validation, profiling and company matching code |
| `sources.yaml` | Registry of every data source, URL and acquisition method |
| `data/` | Local data, never uploaded except small Parquet samples and the provenance record |
| `infra/` | AWS infrastructure as code (CDK, Python), starting with the cost alarms |
| `docs/` | Progress log, data access log, data profile and decisions |

## Built with

Python, DuckDB, uv and pytest, with [Claude Code](https://claude.com/claude-code) and Grok Build as AI
pair programmers.
