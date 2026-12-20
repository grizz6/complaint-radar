# Complaint Radar

Which banks and lenders have a consumer complaint problem once you account for their size, where is it
getting worse, and how quickly do they respond?

Raw complaint counts are misleading: the largest banks receive the most complaints simply because they have
the most customers. Complaint Radar joins the CFPB Consumer Complaint Database to measures of company size
(FDIC deposits and assets, HMDA mortgage volume) and to state population, so companies and regions can be
compared fairly.

## See it

[![The radar page of the dashboard: companies closer to the center have more complaints for their size](docs/images/dashboard.png)](https://complaint-radar-site.onrender.com)

**[Open the website](https://complaint-radar-site.onrender.com)** or the
**[Tableau dashboard](https://public.tableau.com/views/ComplaintRadar_17972048001850/Theradar)**. JPMorgan
Chase receives the second most complaints of any ranked company, but falls to 20th of 23 once deposits are taken into
account. The [dashboard guide](docs/dashboard.md) explains every chart and where it can mislead.

## Status

| Phase | What it delivers | Status |
|---|---|---|
| 0 | Five data sources acquired, validated and profiled | Done |
| 1 | Daily pipeline on AWS (S3, Lambda, Glue, Athena) with cost and failure alerts | Live |
| 2 | Tested SQL models in dbt: clean tables, company matching, size-adjusted results | Live, rebuilt daily |
| 3 | Tableau dashboard | [Live](https://public.tableau.com/views/ComplaintRadar_17972048001850/Theradar) |
| 4 | [Complaint classifier](docs/classifier.md) and [unusual jumps in complaints](docs/jumps.md) per company | Done |
| 5 | [Statistical study](docs/form_change.md): did the new complaint form in August 2023 shift the numbers? | Done |
| 6 | Public website with bank lookup, an ask box and a live classifier | [Live](https://complaint-radar-site.onrender.com); numbers refreshed by hand until the daily copy is switched on |

Details: [progress](docs/progress.md), [architecture](docs/architecture.md),
[decisions](docs/decisions.md), [data profile](docs/data_profile.md),
[dashboard guide](docs/dashboard.md).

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

To build and test the SQL models on the small samples in the repository:

```bash
cd dbt && mkdir -p target && DBT_DATA=samples uv run dbt build --profiles-dir .
```

To see the website, build the SQL models on the full data, then:

```bash
uv run complaint-radar website-data
cd website && npm ci && npm run dev
```

Reading a pasted complaint in the ask box also needs the trained model (see the [classifier report](docs/classifier.md#reproducing-it)) and its
service, in a second terminal:

```bash
cd api && uv run uvicorn service:app --port 8000
```

Data files are never committed. Tests that need the local samples skip when they are absent.

## Project layout

| Path | Contents |
|---|---|
| `src/complaint_radar/` | Ingestion, validation, profiling and company matching code |
| `sources.yaml` | Registry of every data source, URL and acquisition method |
| `data/` | Local data, never uploaded except small Parquet samples and the provenance record |
| `infra/` | AWS infrastructure as code (CDK, Python): cost alarms, access, storage and the daily job |
| `dbt/` | SQL models and their tests, with their own Python environment |
| `dashboards/` | Builds the Tableau dashboard from the result tables |
| `website/` | The public website (React), with its own packages |
| `api/` | The classifier service behind the website (FastAPI), with its own environment |
| `.github/workflows/` | Checks on every change, and the daily copy of results to the website |
| `render.yaml` | Setup of the website and the free server that runs the classifier service, both on Render |
| `docs/` | Progress log, data access log, data profile and decisions |

## Built with

Python, DuckDB, scikit-learn, statsmodels, PyTorch, dbt, AWS CDK, Tableau, React, FastAPI, uv and pytest, with [Claude Code](https://claude.com/claude-code) and Grok Build as AI
pair programmers.
