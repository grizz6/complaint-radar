# Progress log

## Phase 0

- **Step 0.1 (2026-12-10):** Environment checked on macOS 27.2.1, arm64 (M3 Pro). Present: Homebrew 7.0.12,
  git 2.50.1, Python 3.14.5, uv 0.13.7, Node 26.0.0, gh 2.92.0 (logged in as grizz6). Missing: AWS CLI,
  AWS CDK, DuckDB CLI (none needed for Phase 0). 46 GiB free disk. No project MCP servers.
- **Step 0.2 (2026-12-10):** Repository scaffolded with uv on Python 3.14.5. Identity guard hook installed;
  a commit with a wrong email was blocked and a normal commit passed.
- **Step 0.3 (2026-12-10):** MCP scouting written to `docs/mcp_scouting.md`. Nothing installed; three AWS Labs
  servers recommended for Phase 1. No official CFPB, FDIC or FFIEC MCP servers exist.
- **Step 0.4 (2026-12-10):** `sources.yaml` written with every endpoint verified live, including two
  differences from the docs (Census API now needs a key; HMDA nationwide aggregations ignore the LEI filter).
- **Step 0.5 (2026-12-10):** Acquired A (19,778,669 complaints), D (4,197 active banks, 35,404 quarterly
  rows), C (4,778 and 4,926 filers; volumes for 312 lenders per year, 335 distinct LEIs), B (21 ZIPs, 17,533,918 rows). E was first BLOCKED:
  the Census API needs a key and www2.census.gov rejects automated downloads.
- **Step 0.6 (2026-12-10):** 25 of 26 validation checks passed (the failure was Census, which had no data yet).
  Profile written to `docs/data_profile.md`; 500-row Parquet samples saved in `data/samples/`.
- **Step 0.7 (2026-12-10):** Crosswalk built for the top 100 companies over 24 months: 24 matched, 29 need
  review, 47 unmatched. Matched companies cover 3.5% of all complaints in the window and 27.9% once the
  three credit bureaus (87% of the window) are excluded.
- **Crosswalk overrides (2026-12-11):** Griz approved manual decisions in
  `src/complaint_radar/entity/crosswalk_overrides.yaml`: 6 matches (U.S. Bancorp, Santander, USAA, Fifth Third,
  Bread Financial, Ocwen) and 22 companies marked as not banks or HMDA lenders. Result: 30 matched, 22
  excluded, 2 left for review (T.S. Holdings, HW Holding), 46 unmatched. Matched companies cover 4.0% of all
  complaints in the 24-month window and 31.5% once the three credit bureaus are excluded.
- **Census (2026-12-11):** with Griz's free API key in `.env`, the ACS 5-year API (vintage 2024, table
  B01003) returned 52 rows (50 states, DC, Puerto Rico), total 338,156,808. All 27 validation checks now pass.
  99.61% of complaints carry a state code that joins to this table.

## Phase 1

- **Prep (2026-12-11):** AWS setup guide written in `docs/aws_setup.md` (root account security, CLI install,
  two IAM users, region and Athena cap). Prices verified from the official AWS price list; expected cost is
  well under $1 a month. Waiting on Griz for the account steps before any AWS work.
- **Budget alarms (2026-12-12):** AWS access confirmed. The account turned out to be limited to `us-east-2`, so
  the region changed from `us-east-1`. The $1 and $5 alarms are written in CDK (`infra/`), tested and previewed.
  Deployed
  the same day with Griz's approval and read back from AWS: both limits, all four email alerts and the
  credit exclusion match the code.
- **Storage and queries (2026-12-12):** data bucket, Glue catalog (4 tables), Athena workgroup with the 1 GB cap
  and a limited deployment policy are written, tested and previewed. Deployed the same day with Griz's approval
  and read back from AWS: bucket privacy, encryption, lifecycle rules, the query cap and all four tables match
  the code. Test queries succeed on the empty tables.
- **Data upload (2026-12-12):** 184 Parquet files (156,962,178 bytes) uploaded to `processed/`, with the same
  count and total size as the local files. Seven queries run in both Athena and local DuckDB gave identical
  results, including all 181 months of complaints separately (19,778,669 complaints, 4,197 banks, 624
  lender-years, 52 state rows including DC and Puerto Rico). Together they scanned 126.3 MB.
- **Daily job (2026-12-12):** written and tested locally with AWS-sized limits (2 threads, 2 GB for DuckDB). On the
  December 10 file it reproduced all 181 months of the Phase 0 data. On the December 12 file it updated 13 months:
  61,134 complaints added, 3,614 withdrawn and 32,147 company responses changed, ending at 19,836,189 rows, the
  same total the CFPB API reported that day. A third run found nothing new and stopped. Peak temporary disk was
  6.5 GB.
- **Daily job deployed (2026-12-12):** the first run in AWS took 4 minutes 10 seconds and published all 181
  months. Athena then showed 19,836,189 complaints, all with unique IDs, equal to the live CFPB API total. A
  second run found nothing new. AWS reported 2,995 of 3,008 MB of memory used, so DuckDB's limit was lowered to
  1.5 GB (local peak fell from 1.5 to 1.0 GB, same output) and each run now logs its own peak. Deployed
  the same day.
- **Deployer access (2026-12-12):** replacement policy written. The policy simulator gave the expected answer for
  17 allowed and blocked actions, and a temporary session limited to the policy ran the daily tasks for real
  (query, read results, start the job, read logs, alarms, schedule, stacks, budget and catalog). Griz
  swapped it in for `AdministratorAccess` the same day. Deploying, querying, running the job and reading its logs
  all work with it, and calls outside the project are refused.

## Phase 2

- **Clean tables (2026-12-12):** dbt project with five models over complaints, banks, mortgage lenders and states.
  All 20 data tests pass on the full local data, and the same SQL returns 19,836,189 complaints with no missing
  category in Athena. A test found 3 institutions the FDIC lists without financial reports (Bank of China, Banco
  Cooperativo de Puerto Rico, French-American Banking Corporation); they are kept with blank deposits, and none is
  in the company crosswalk.
- **Category history:** 21 published product names map to 11 categories. The kickoff expected a 2026 category
  update, which Phase 5 was planned around. The data shows only one change in 2026: a new issue, "Debanking",
  first seen on 2026-10-29 with 56 complaints by 2026-12-10. The last broad change was in August 2023.
- **Company rankings (2026-12-12):** size, monthly, ranking, response and state models for 29 companies (30 approved
  matches, with Discover folded into Capital One). Comparing November 2025 to October 2026 with the year before.
  All 49 dbt checks pass. A separate calculation from the raw files matched all 71 ranking rows, and the same SQL
  ran in Athena with every company, state and product present.
- **What the CFPB data cannot answer:** it records whether a company replied on time, not how many days it took.
  27 of the 29 companies answered at least 99% on time, so this separates companies only at the bottom.
- **Daily results (2026-12-12):** the daily job gained a second step that rebuilds the four result tables with the
  compiled dbt SQL and runs all 31 data tests before publishing. On the full data with AWS-sized limits it took
  4.8 seconds, peaked at 1.4 GB, and matched the dbt build row for row. Deployed the same day with the limited
  deployer key. The first run in AWS took 14 seconds with a 1.0 GB peak; every company has the same rank as in
  the local build, and the complaint counts checked equal a fresh count in Athena.
- **First automatic run (2026-12-13):** the scheduled 11:30 UTC run finished in 66 seconds. It updated 6 months, ending
  at 19,846,527 complaints (10,338 more), rebuilt the results and passed all 31 tests. The job itself peaked at
  973 MB; AWS reported 2,996 MB because it also counts memory used to cache files.

## Phase 3

- **Data files (2026-12-13):** the four result tables become four Tableau data files with readable names. Row counts
  and complaint totals match the result tables.
- **Dashboard (2026-12-13):** four pages and 15 charts built in Tableau Desktop through Tableau's official MCP server.
  The numbers behind every chart were read back and compared with the result tables under four combinations of the
  switches, with no differences. The first comparison was discarded: Tableau returns old numbers for a chart that is
  not open, so the check now opens each chart first. See the [dashboard guide](dashboard.md).
- **Published (2026-12-13):** Griz published the dashboard on [Tableau Public](https://public.tableau.com/app/profile/grishma.gajurel2394/viz/ComplaintRadar_17972048001850/Companyranking).
  All four published pages show the same figures, and switching the measure updates the ranking page.

## Phase 4

- **Classifier data (2026-12-13):** 36% of the 3.85 million published complaint texts repeat another one, so only first
  copies are kept, and the sets are split by date. Credit reporting texts almost stop in January 2026 while the
  complaints themselves continue, so 2026 is a separate test.
- **Baseline (2026-12-13):** word weights with logistic regression reach a macro F1 of 0.713 and 81.4% accuracy on
  October to December 2025, and 0.666 and 74.5% on January to July 2026. A version that tied on the validation set
  scored 0.723 and 0.707, so the neural networks are measured against those higher figures. See the [classifier report](classifier.md).
- **First neural network (2026-12-13):** a 101,387-weight network on ready-made text embeddings reached a macro F1 of
  0.707 on the main test and 0.656 on 2026, averaged over three trainings. It did not beat the baseline (0.713 and
  0.666), so the simple model still leads.
- **Classifier finished (2026-12-13):** the project uses the simple model. Training of a larger one, DistilBERT, was
  started and stopped after about 15 minutes of an expected three hours, so it has no result.
- **Unusual jumps (2026-12-13):** a new SQL table flags months when a company received at least 1.5 times its expected
  complaints and at least 50 more. On 2023 to October 2026 it caught 95% of made-up doublings while flagging 2.1% of
  months. See the [report](jumps.md).
- **Final classifier (2026-12-14):** Griz chose a linear SVM after a comparison with Naive Bayes, gradient boosting and
  the earlier models. It reaches a macro F1 of 0.726 on the main test and 0.723 on 2026. The baseline was retrained
  after its first run proved to have stopped early; it now scores 0.722 and 0.706 instead of 0.713 and 0.666. See the
  [classifier report](classifier.md).
- **Jumps table live (2026-12-14):** deployed as the fifth result table, with no change to permissions or schedule. The
  first run in AWS took 12 seconds, passed all 35 data tests and peaked at 992 MB. Read back through Athena, the table
  has the same 4,777 rows and 97 jumps as the local build; 12 recent months differ by 1 to 3 complaints because AWS
  holds newer data.

## Phase 5

- **Form change study (2026-12-14):** an interrupted time series on weekly complaints around August 25, 2023, with rules
  committed before any estimate. Debt or credit management dropped about 62% when its options moved on the form; no
  clear effect was shown for most other products. Tests on 44 fake dates showed that standard 95% ranges are too narrow
  for this data. See the [report](form_change.md).

## Phase 6

- **Home page (2026-12-14):** a React page that ranks companies by complaint count or for their size, and shows the
  change when the order is switched. It reads one 19 KB file made from the result tables. Checked on desktop, tablet
  and phone sizes, in light and dark mode. It runs locally and is not online yet.
- **Company and compare pages (2026-12-14):** look up any of the 29 companies to see its ranks, five years of monthly
  complaints with unusual jumps marked, its products and its replies, or compare up to three side by side. Every
  company page was checked at phone width. The second data file is 15 KB compressed.
- **Classifier page and service (2026-12-14):** visitors type a complaint and see the three best matching products, how
  often the model was right at that confidence, and its strongest clues. The FastAPI service gave the same answer as the
  evaluation code on all 582 test complaints checked, answers in about 1 millisecond and uses 347 MB of memory. It does
  not save or log what people type.
- **Ready to go online (2026-12-14):** the setup for GitHub Pages and Render is in the repository. Both builds were
  rehearsed from a clean copy of the project, including refusing a model file whose checksum is wrong.
- **Online (2026-12-15):** the model and data files are a GitHub release, the classifier runs on Render's free plan,
  and the website moved from GitHub Pages to Render (complaint-radar-site.onrender.com, because
  complaint-radar.onrender.com belongs to another app) so both parts live in one place.
- **One story (2026-12-15):** the dashboard was rebuilt as five linked pages around a radar, where distance from the
  center is a company's place. The website opens on the same radar, its sections lead into the matching dashboard pages,
  and its links to the code were removed.
- **New look and ask box (2026-12-15):** navy, coral and gold replaced green on both. The dashboard grew from 12 to 19
  charts, each with a line on how to read it. Every page of the website has an ask box, checked with more than 50
  questions on the real data, and it replaces the classifier page.
- **Deep test (2026-12-15):** 974 questions were checked against the data, and every page at eight screen widths. Fixed:
  the ask panel losing its title after many questions, an error page when a Tableau page is missing or slow (a picture
  now stays until the live page is drawn), compare links that repeat a company, and the width on the smallest phones.
- **One connected story (2026-12-15):** one chosen bank now runs through the website and the dashboard. The home page went
  from six sections to two pictures, the dashboard from 19 charts to 7 linked ones, and looking up a bank is a search.
- **A real map (2026-12-15):** the dashboard draws the Census Bureau's state outlines. Clicking a state shows its problems
  against the whole country, and clicking a problem recolors the map. The website and the dashboard now share the chosen
  bank in both directions, and the dashboard works in windows from 736 pixels wide.
- **New look and card lending (2026-12-15):** one new palette on the website and the dashboard, FDIC card loans as a second
  yardstick, and more to click: the yardstick, the problem every bank is judged on, and the map's yearly change.
- **Website redesign (2026-12-15):** new colors and layout, plainer menu names, a footer that stays at the bottom, a large
  bar to ask in, and a section where the classifier reads a complaint and shows what decided its answer.
- **Fresh numbers and phone names (2026-12-20):** the website's data files were rebuilt from the December 20 result
  tables. The period is unchanged, no bank changes place, and the 24 banks ranked by deposits went from 254,884 to
  255,113 complaints as the CFPB added late complaints. On phones, the radar's larger names now sit beside a dot where
  below it would cover a neighbor; no name touches another bank at any width from 320 to 1920 pixels.
