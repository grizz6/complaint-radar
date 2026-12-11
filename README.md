# Complaint Radar

Which banks and lenders have a consumer complaint problem once you account for their size, where is it
getting worse, and how quickly do they respond?

Raw complaint counts are misleading: the largest banks receive the most complaints simply because they have
the most customers. Complaint Radar joins the CFPB Consumer Complaint Database to measures of company size
(FDIC deposits and assets, HMDA mortgage volume) and to state population, so companies and regions can be
compared fairly.

## Status

Phase 0 (environment, data acquisition, validation and profiling) is in progress. See
[docs/progress.md](docs/progress.md).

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
uv run complaint-radar --help
```

## Project layout

| Path | Contents |
|---|---|
| `src/complaint_radar/` | Ingestion, validation, profiling and company matching code |
| `sources.yaml` | Registry of every data source, URL and acquisition method |
| `data/` | Local data (raw, interim and processed are gitignored; samples and reference CSVs are committed) |
| `docs/` | Progress log, data access log, data profile and decisions |
| `infra/`, `dbt/`, `dashboards/` | Placeholders for later phases |

## Built with

Python, DuckDB, uv and pytest, with [Claude Code](https://claude.com/claude-code) and Grok Build as AI
pair programmers.
