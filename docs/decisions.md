# Decisions

| Date | Decision | Reason |
|---|---|---|
| 2026-12-10 | Python 3.14 (python.org 3.14.5) pinned via `.python-version`, managed with uv | Griz installed it; avoids the Anaconda interpreter; `requires-python` stays `>=3.12` for compatibility |
| 2026-12-10 | Defer AWS CLI, AWS CDK and DuckDB CLI installs to Phase 1 | Phase 0 needs only the Python `duckdb` package |
| 2026-12-10 | Use `httpx` with `tenacity` for HTTP | Streaming, timeouts and Range requests built in; tenacity gives explicit backoff rules |
| 2026-12-10 | Keep `data/manifest.json` under version control | It is small provenance metadata, not data |
