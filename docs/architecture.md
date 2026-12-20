# Architecture (Phase 1 and later)

Everything inside the AWS box below was deployed on 2026-12-12. Account setup steps and a priced monthly estimate are in `docs/aws_setup.md`. Before any further deployment: estimate the monthly cost, show the estimate and the exact
`cdk diff`, and wait for Griz's approval.

## Daily pipeline

```mermaid
flowchart LR
    subgraph AWS["AWS account (profile: complaint-radar)"]
        B["AWS Budgets alarms<br/>$1 and $5, actual and forecast<br/>(created first)"]
        S["EventBridge Scheduler<br/>daily, 1 schedule"] --> L["Lambda (Python, DuckDB, no VPC)<br/>1. replaces changed months<br/>2. rebuilds results with dbt's SQL"]
        L <-->|"month fingerprints"| R[("S3 state/")]
        L -->|"partitioned Parquet<br/>year=/month="| P[("S3 processed/")]
        L -->|"errors, run count"| W["CloudWatch alarms"] --> N["SNS topic<br/>email alert"]
        P --> G["Glue Data Catalog<br/>tables and partitions"]
        G --> A["Athena workgroup<br/>per-query scan cap"]
        A --> Q[("S3 athena-results/<br/>expire after 7 days")]
    end
    CFPB["CFPB daily bulk file<br/>(about 378 MB ZIP)"] --> L
    DBT["dbt project<br/>models and tests, compiled to SQL"] -.->|"packaged at deploy"| L
    P --> T["Tableau dashboard (Phase 3)<br/>and website (Phase 6)"]
```

## Website

```mermaid
flowchart LR
    P[("S3 processed/<br/>four result tables")] -->|"GitHub Actions, daily<br/>read-only key"| J["Two small data files"]
    J --> R["GitHub release<br/>website-files"]
    R -->|"Render deploy hook"| S["Website on Render<br/>static files, free"]
    M["Trained classifier<br/>(same release)"] --> C["Classifier service on Render<br/>free plan, sleeps when idle"]
    S -->|"complaint text"| C
```

The website reads two small data files instead of querying AWS, so it costs nothing to serve and stays online. The daily
copy needs a key that can only read the four result tables (`docs/aws_setup.md`). Until that key is saved, the files are
rebuilt and uploaded by hand.

## Components

| Component | Choice | Why |
|---|---|---|
| Storage | One S3 bucket with `processed/`, `state/`, `athena-results/` prefixes | Cheapest durable storage; a lifecycle rule keeps query results from growing |
| Lifecycle | `athena-results/` expire after 7 days | Query results are disposable. The daily ZIP is not stored: it would add about 11 GB a month |
| Compute | One Python Lambda, no VPC | No NAT gateway and no hourly charge; DuckDB processes the full file within 3 GB of memory and 10 GB of temporary disk |
| Schedule | EventBridge Scheduler, once a day | Free tier covers it |
| Incremental logic | Read the CFPB's full daily file, fingerprint every month, and replace only the months that changed | Captures late complaints, response updates and withdrawals of any age. See the decision log for the measurements behind this |
| Results | After the complaints, the same Lambda runs the dbt models and all data tests with DuckDB, then publishes five result tables | One set of SQL for laptop, CI and AWS. Takes seconds, adds no service, and a failed test stops publishing |
| Data checks | Reject the file if columns change, IDs repeat, dates are missing or stale, a month disappears, or rows drop by more than 1% | A bad source file never reaches the published table |
| Catalog and query | Glue Data Catalog tables, Athena workgroup with a bytes-scanned-per-query limit | Pay per query; the cap prevents a runaway scan |
| Partitions | Partition projection on `year` and `month` | Athena derives the month folders from a rule, so there is no crawler or per-month catalog update |
| Alerts | SNS email from two CloudWatch alarms: a run failed, or no run for two days | The second alarm catches a schedule that silently stops |
| Cost guardrails | AWS Budgets alarms at $1 and $5, actual and forecast, deployed before any other stack | Early warning against the $0 target |
| Security | Least-privilege IAM role per function, capped by a permissions boundary that deployments cannot remove, bucket blocks public access, tags `project=complaint-radar` on everything | Standard practice and easy cost attribution |
| Infrastructure as code | AWS CDK (Python) under `infra/` | Repeatable and reviewable with `cdk diff` |

## Not used (cost rules)

Bedrock, SageMaker endpoints, OpenSearch, Redshift, Glue Spark jobs, NAT gateways, and anything billed by
the hour.

## Open questions for Phase 1

- Region: `us-east-2` (Ohio), the only region this AWS account allows (see `docs/aws_setup.md`).
- Whether the Lambda should also refresh FDIC quarterly data, or leave that as a local monthly job.
- Athena per-query scan cap: 1 GB, decided by Griz on 2026-12-11 (see `docs/aws_setup.md`).
