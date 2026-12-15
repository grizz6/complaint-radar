# Decisions

| Date | Decision | Reason |
|---|---|---|
| 2026-12-10 | Python 3.14 (python.org 3.14.5) pinned via `.python-version`, managed with uv | Griz installed it; avoids the Anaconda interpreter; `requires-python` stays `>=3.12` for compatibility |
| 2026-12-10 | Defer AWS CLI, AWS CDK and DuckDB CLI installs to Phase 1 | Phase 0 needs only the Python `duckdb` package |
| 2026-12-10 | Use `httpx` with `tenacity` for HTTP | Streaming, timeouts and Range requests built in; tenacity gives explicit backoff rules |
| 2026-12-10 | Keep `data/manifest.json` under version control | It is small provenance metadata, not data |
| 2026-12-10 | Convert the complaints CSV to Parquet partitioned by year and month, then delete the 6.0 GB CSV | Parquet holds every row (149.5 MB); the raw ZIP is kept, so the CSV can be rebuilt |
| 2026-12-10 | Read every CSV column as text, then cast dates and complaint ID explicitly | Keeps ZIP codes like 07001 intact and avoids type guessing |
| 2026-12-10 | Downloads are skipped when the server's ETag and size and the local SHA256 all match a sidecar `.meta.json` | Idempotent reruns without re-downloading 377 MB |
| 2026-12-10 | A 200 response with an HTML body counts as a failed download | www2.census.gov returns a "Request Rejected" page with status 200 |
| 2026-12-10 | Census: do not work around the www2.census.gov firewall | Bypassing bot protection is not acceptable; use a free API key or a manual download instead |
| 2026-12-10 | HMDA applications = all LAR records except purchased loans (action 6); originations = action 1 | Purchased loans are not applications to the lender |
| 2026-12-10 | HMDA per-lender aggregations for the top 300 filers by record count each year, plus every crosswalk LEI | One API call per LEI-year; all ~9,700 would take hours at 1 request per second |
| 2026-12-10 | Narratives: one Parquet file, de-duplicated on complaint ID keeping the latest export | No duplicates were found across the 21 exports |
| 2026-12-10 | Crosswalk fuzzy matches auto-accept only with token set ratio >= 92, the same first word, and token sort ratio >= 70; ties broken by first word then token sort ratio | Token set ratio alone scored 100 for unrelated names sharing one generic word |
| 2026-12-10 | Crosswalk normalization also strips BCORP, BANCORPORATION, BANCSHARES, COMPANY, LTD, LP and expands FINL | FDIC holding company names abbreviate these |
| 2026-12-10 | No CSV files in the repository (Griz's rule): state codes live in `complaint_radar/reference.py`; crosswalk CSVs stay local | Griz's rule; CSVs can be very large |
| 2026-12-11 | Test samples are 500-row Parquet files committed in `data/samples/` | Griz approved; CI can run every test without CSV files |
| 2026-12-11 | Removed `.env.example`, `.gitkeep` placeholders and empty later-phase folders | Griz: no unused files in the repository |
| 2026-12-11 | Added FRED (St. Louis Fed, source: U.S. Census Bureau) as a keyless fallback for state population | Keeps the pipeline working if the Census API key is missing |
| 2026-12-11 | Manual crosswalk decisions live in `src/complaint_radar/entity/crosswalk_overrides.yaml` and override automatic matches; every named charter and LEI must exist in the downloaded data | Reviewable in git without CSV files; typos fail loudly instead of silently |
| 2026-12-11 | Excluded companies (not FDIC-insured banks or HMDA lenders) are left out of size comparisons | A bank-size denominator would be meaningless for debt collectors and fintechs |
| 2026-12-11 | Crosswalk normalization expands ASSN to ASSOCIATION | FDIC lists USAA's holding company as UNITED SERVICES AUTOMOBILE ASSN |
| 2026-12-11 | State population from the ACS 5-year API (vintage 2024, B01003_001E) | The method named in the kickoff; official Census source with Puerto Rico included |
| 2026-12-11 | HTTP request logging is silenced and Census errors are redacted | Census API URLs contain the key; it must never reach logs or the access log |
| 2026-12-11 | Athena per-query scan cap of 1 GB | Griz's choice; at $5 per TB a capped query costs at most half a cent |
| 2026-12-12 | AWS region `us-east-2` (Ohio) instead of `us-east-1` | AWS's managed policy limits this account's regional services to its project region; verified with read-only calls |
| 2026-12-12 | Do not activate AWS "advanced features" | Irreversible, needs the paid plan, removes the spend limit, and nothing in the design needs it |
| 2026-12-12 | Budget alarms exclude credits and refunds | Credits would offset every charge, so the alarms would stay silent until the credits ran out |
| 2026-12-12 | The budget stack deploys without `cdk bootstrap` | Keeps the cost alarms ahead of every other resource; the stack uploads no files |
| 2026-12-12 | Athena partition projection instead of a Glue crawler or per-month partition updates | New months are queryable as soon as files arrive, and there is nothing extra to run or pay for |
| 2026-12-12 | CloudFormation deploys with a project-only policy instead of CDK's default `AdministratorAccess` | Least privilege; extended only when a later step adds a service |
| 2026-12-12 | The data bucket is retained and the storage stack has termination protection | A mistaken delete cannot destroy the data |
| 2026-12-12 | Only four tables in the catalog for now (complaints, FDIC institutions, HMDA lender volumes, state population) | These are what size-adjusted comparisons need; others are added when a model uses them |
| 2026-12-12 | The daily job reads the full bulk file instead of the last 7 days from the API | Measured: in two days the CFPB added 11,517 complaints to dates already more than a week old, and 28% of responses were still open at 45 to 59 days. The API also caps exports at 100,000 rows and 2 a minute |
| 2026-12-12 | Replace only months whose fingerprint changed, one Parquet file per month | Each month is swapped in a single request, so readers never see a half-written month; unchanged months cost nothing |
| 2026-12-12 | Save the state file last and never write after a failed check | A run that fails part way is repaired by the next run |
| 2026-12-12 | Do not keep the daily ZIP in S3; removed the unused `raw/` archive rule | It would add about 11 GB a month of data the CFPB already publishes |
| 2026-12-12 | Permissions boundary on every project role | Deployments can create roles but cannot grant them more than the boundary allows |
| 2026-12-12 | The laptop key loses administrator rights after setup; cost alarms and access policies stay outside its reach | A leaked key could not create expensive resources, widen its own access, or silence the warnings |
| 2026-12-12 | Phase 6 becomes a public website instead of the RAG demo | Griz's choice; it brings the data, dashboard and classifier together and is hosted outside AWS so it outlives the Free plan |
| 2026-12-12 | Every historical product name maps to the CFPB's current 11 products | Product names changed in April 2017 and August 2023; monthly counts for the large categories run smoothly through August 2023 after mapping. Approved by Griz |
| 2026-12-12 | dbt has its own Python 3.12 environment and is pinned to 1.11 | dbt 1.11 fails on Python 3.14; 1.12 downloads an experimental add-on at install time |
| 2026-12-12 | One set of SQL models for DuckDB and Athena | Local builds and CI are free and take seconds; the same SQL was checked in Athena |
| 2026-12-12 | Merged companies count as one for the whole comparison, complaints, deposits and loans alike | Otherwise Discover joining Capital One, or Mr. Cooper joining Rocket, looks like a change in complaint rates. Bank mergers come from FDIC records, for absorbed banks above $5 billion in deposits |
| 2026-12-12 | Compare the latest 12 complete months with the 12 before; a month is complete 30 days after it ends | Complaints keep arriving for weeks, so recent months always look better than they are |
| 2026-12-12 | Three size measures: all complaints per $1 billion in deposits, checking and savings complaints per $1 billion in deposits, mortgage complaints per 1,000 loans originated | The first is the headline but mixes business types; the other two compare like with like |
| 2026-12-12 | Nelnet has no deposit rank and Ocwen has no mortgage rank | Their size figures do not describe the business the complaints are about. They stay in the table with the reason |
| 2026-12-12 | Companies with fewer than 100 complaints in the period are shown but not ranked | Small counts swing too much |
| 2026-12-12 | Percentages use `1e2`, not `100.0` | Athena treats `100.0` as a one-decimal number and would round the result |
| 2026-12-12 | The daily Lambda runs the compiled dbt SQL itself, instead of dbt-athena building tables in Athena | The kickoff named dbt-athena. This way needs no new permissions, no AWS keys in GitHub and no Athena spend, and the results stay queryable in Athena. The models are still checked in Athena |
| 2026-12-12 | Results are published only if every dbt data test passes, and rebuilt only when a source file or the SQL changes | Bad data cannot reach the dashboard, and quiet days cost nothing |
| 2026-12-13 | The dashboard reads local data files, not Athena | Tableau Public accepts data files only, and a published snapshot costs nothing to view |
| 2026-12-13 | Credit reporting is left out of the state map at first | It is 91% of the last 12 months of complaints and hides every other product; a switch adds it back |
| 2026-12-13 | The workbook stays out of the repository | It is a binary file that embeds the data; the published dashboard will be the public copy |
| 2026-12-13 | Classifier sets are split by date, with one copy of each letter | A random split would put copies of the same letter in training and test and inflate every score |
| 2026-12-13 | Macro F1 is the main classifier score | Accuracy rewards ignoring the rare products |
| 2026-12-13 | Training is capped at 30,000 complaints per product; tests keep the real mix | Credit reporting would otherwise dominate, and the neural networks can train on the same set on a laptop |
| 2026-12-13 | Keep the baseline settings chosen on validation although the runner-up scored higher on the tests | Choosing by test score would make the test meaningless; both results are reported |
| 2026-12-13 | Text embeddings from `bge-small-en-v1.5`, at a pinned revision | Free, MIT licensed, 134 MB, reads up to 512 word pieces and runs on a laptop; pinning makes results repeatable |
| 2026-12-13 | Neural networks are trained three times per setting and reported as averages | Random starting weights move the score by about 0.01, as much as the gap between models |
| 2026-12-13 | The simple classifier is the final one; DistilBERT was stopped before it finished | Griz's choice. The simple model already leads, trains in minutes, is easy to explain and is light enough for a free website |
| 2026-12-13 | Jumps are found with a SQL rule, not a trained model, so there is nothing to track in MLflow | The middle of the last three months predicts about as well as the best of ten simple methods tried, and anyone can check a flag by hand |
| 2026-12-13 | The jump rule is tested with made-up jumps | No official list of real ones exists |
| 2026-12-14 | A linear SVM replaces logistic regression as the final classifier | Griz's choice. It ties on validation, holds up better in 2026, trains in minutes and gives the same result every time |
| 2026-12-14 | The final classifier is not adjusted to the 2025 product mix | The mix of future complaints is unknown, and every model adjusted to 2025 dropped in 2026 |
| 2026-12-14 | The baseline trains in full precision with a strict stopping rule | The stored column order alone changed where training stopped, which was enough to swap two nearly tied versions |
| 2026-12-14 | Phase 5 studies the August 2023 form change instead of a 2026 one | The 2026 update added one issue, "Debanking"; August 2023 retired three product names and moved several options |
| 2026-12-14 | Study rules were committed before estimating, and every jump is compared with 44 fake dates | It prevents choosing the rule that gives the nicest result, and standard error ranges proved too narrow |
| 2026-12-14 | The website is static pages with small data files; only the classifier will need a server | Pages stay online and fast for free, and a sleeping free server delays only the classifier page |
| 2026-12-15 | The website has white pages with blocks of color, and dark green only behind charts | Griz liked the new colors in Tableau but not on the website, where large flat areas and narrow columns left gaps |
| 2026-12-15 | Asking is a large bar on every page, and the classifier has its own section on the home page | A small floating button hid the most distinctive part of the project. The model's answer now leads to how often banks fix that kind of problem |
| 2026-12-15 | The classifier is woken when someone starts to use it | It sleeps on the free plan. Nothing pings it when nobody is there, and no text is sent until the visitor asks |
| 2026-12-15 | Card complaints can be weighed by card loans (FDIC field LNCRCD) as well as deposits | Deposits made card lenders look worse than they are. The figure is part of the dashboard build, not the daily AWS job, so it changes only when the dashboard is rebuilt |
| 2026-12-15 | Dark green, teal, coral and gold replace blue and white | Griz found blue and white generic. The colors were checked for contrast and color blindness |
| 2026-12-15 | The map draws real state outlines as shapes inside the workbook, not on Tableau's own map | Tableau's map puts Alaska and Hawaii far away and shrinks the rest. Shapes allow the usual insets and an equal-area projection |
| 2026-12-15 | The website shows the dashboard with Tableau's embedding library instead of a plain frame | It loads once, changes page inside itself, passes the chosen bank both ways and fits narrower windows |
| 2026-12-15 | The dashboard has three pages and a few charts, and a click in the main chart moves the others | Griz found 19 charts cluttered and unconnected. Tableau advises two or three views on a dashboard |
| 2026-12-15 | The ask box answers with rules over the site's own numbers, not a language model | Free, instant, works while the server sleeps, and cannot invent a figure. It declines what the data does not hold |
| 2026-12-15 | The classifier has no page of its own; the ask box offers it when a text reads like a complaint | Griz's choice. The text is sent only after the visitor agrees, and the server wakes only when needed |
| 2026-12-15 | The Tableau dashboard and the website share one story, one radar and one set of colors | Griz wants them to correspond. The workbook is generated by a script, so both use the same numbers, headlines and company positions |
| 2026-12-14 | The website will use GitHub Pages, and Render's free plan for the classifier | Both cost nothing. Hugging Face now needs a paid plan for this kind of app |
| 2026-12-15 | The website moves from GitHub Pages to a Render static site | Griz wants both parts in one place. Render serves static sites for free, they never sleep and they use none of the 750 free server hours |
| 2026-12-15 | The classifier server stays on Render's free plan and is allowed to sleep | Another project on the same account stays awake all month and uses about 744 of the 750 shared free hours. The first visitor after a quiet spell waits about a minute |
| 2026-12-15 | GitHub reads the daily results with a key limited to four files | AWS blocks keyless access (an identity provider) on this account type. The key can only read complaint totals built from public data |
| 2026-12-14 | The classifier service has its own environment with scikit-learn fixed at 1.10.0 | The server needs no PyTorch or MLflow, and a saved model opens reliably only with the version that made it |
| 2026-12-14 | Typed complaints travel in the request body and are never stored or logged | People may paste personal details despite the warning, and servers usually log addresses |
| 2026-12-14 | The website's data files and the trained model are attached to a GitHub release, not committed | Keeps data and large files out of the repository. The server checks the model's checksum before opening it |
