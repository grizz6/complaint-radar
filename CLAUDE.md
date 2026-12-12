# Complaint Radar: rules for every session

Complaint Radar answers one question: which banks and lenders have a consumer complaint problem once you
account for their size, where is it getting worse, and how quickly do they respond? Complaints come from the
CFPB; size comes from FDIC BankFind and HMDA; population comes from the Census Bureau.

The full brief, roadmap and phase steps are in `KICKOFF.md`. Progress is logged in `docs/progress.md` and
decisions in `docs/decisions.md`. Only start a new phase when Griz says so.

## 1. Ask before anything big or irreversible

Stop and ask, with a short explanation and the exact command, before you:
- install anything system-wide (Homebrew packages, Node.js, AWS CLI, AWS CDK, global npm or pip packages);
- download more than 5 GB in total, or any single file over 2 GB;
- create, change or delete anything in AWS (`cdk deploy`, `aws s3 mb`, IAM changes, anything billable);
- install or add any MCP server;
- create a GitHub repository or change repository visibility;
- delete files outside the `data/` folder;
- make any architectural decision not already described in `KICKOFF.md`.

Small, reversible work inside the project folder (files, tests, project-local packages via `uv`) can go
ahead; say what you did afterwards.

## 2. Budget is $0 out of pocket

- About $100 of AWS credit exists as an emergency buffer, not a spending budget.
- Free public data and free tools only. Never call paid APIs.
- Never use Bedrock, SageMaker endpoints, OpenSearch, Redshift, Glue Spark jobs, NAT gateways, or anything
  billed by the hour.
- Heavy one-time processing (unzipping, Parquet conversion, profiling, embeddings) runs locally with DuckDB
  and Python, not in AWS.

## 3. Git and the contribution graph

1. **Author identity:** every commit is authored as
   `Grishma Gajurel <100827517+grizz6@users.noreply.github.com>`. Never any other name, email, tool or bot.
2. **Identity guard:** `.githooks/pre-commit` enforces this; `core.hooksPath` is `.githooks`. If it blocks a
   commit, fix the identity. Never use `--no-verify`.
3. **Repository:** `grizz6/complaint-radar`, public, not a fork, created only with Griz's approval.
4. **Default branch:** work on feature branches, open a PR, merge with "Create a merge commit" (not squash),
   delete merged branches. Never leave finished work on an unmerged branch.
5. **Push every commit (Griz, 2026-12-11):** after each commit on a feature branch, push it right away.
   Never push directly to `main`; it changes only through merged pull requests.
6. **Honest history:** small logical commits, no empty commits, no backdating, never rewrite or force-push
   `main`.

AI credit is welcome: keep Claude Code's default `Co-Authored-By` trailer and its PR description line. Other
AI tools (Grok Build, Cursor, Google Antigravity) may be credited the same way. AI tools are always
co-authors, never the author. No session links.

Other git rules:
- Imperative, descriptive commit messages ("Add CFPB bulk download with checksum verification").
- Branch names: `feature/...`, `fix/...`, `docs/...`.
- **No CSV files in the repository, ever (Griz, 2026-12-10).** Test samples are small Parquet files (under
  1,000 rows) in `data/samples/`; small fixed reference tables live in code (`complaint_radar/reference.py`).
- Never commit raw or processed data, credentials, `.env`, or any file over 5 MB.
- **No unused files (Griz, 2026-12-11):** no templates such as `.env.example`, no `.gitkeep` placeholders, no
  empty folders for later phases. Add a file or folder only when code or CI uses it.

## 4. Writing

- Never use the em dash character anywhere: files, comments, docstrings, commits, messages. Use commas,
  periods, colons or parentheses.
- README and docs: plain, professional English for a recruiter or hiring manager.
- Reports to Griz: short sections and tables; explain every terminal command in one plain sentence; anything
  she must run goes in one copy-paste block with a one-line explanation.

## 5. Honesty and provenance

- Never invent numbers, row counts, URLs or field names. Every number in docs comes from code run on real data.
- Verify every URL live before relying on it. If live behavior and docs disagree, trust live behavior and log
  the difference in `docs/data_access_log.md`.
- Every downloaded file gets a provenance record in `data/manifest.json` and `docs/data_access_log.md`.
- Say plainly when something is uncertain.

## 6. Secrets and security

- Never ask for secret keys in chat. AWS credentials are set by Griz with
  `aws configure --profile complaint-radar`.
- No secrets in code, `sources.yaml`, `.mcp.json` or any committed file. Secrets go in `.env` at the project
  root, which `.gitignore` keeps off GitHub. Griz types keys into it herself.
- Named AWS profile `complaint-radar`, never the root user.
- No browser agent ever logs in to the AWS console.

## 7. Engineering conventions

- Python 3.14 (pinned in `.python-version`), managed with `uv`. `dbt/` has its own Python 3.12 environment,
  because dbt's Athena adapter does not support 3.14 yet. Type hints everywhere, `logging` not `print`.
- All source URLs live in `sources.yaml`; ingestion code reads them from there.
- Be polite to government servers: about 1 request per second, descriptive User-Agent, retries with backoff,
  idempotent downloads (skip when the checksum matches).
- Every parser and validator has a pytest using the Parquet samples in `data/samples/`. Unit tests never
  hit the network.
- CI runs `ruff check`, `ruff format --check` and `pytest`.
