# Architecture (Phase 1 and later)

Deployed on 2026-12-12: the AWS Budgets alarms, the S3 data bucket, the Glue catalog and the Athena workgroup. The daily Lambda, its schedule and the failure alerts are still design. Account setup steps and a priced monthly estimate are in `docs/aws_setup.md`. Before any further deployment: estimate the monthly cost, show the estimate and the exact
`cdk diff`, and wait for Griz's approval.

## Daily pipeline

```mermaid
flowchart LR
    subgraph AWS["AWS account (profile: complaint-radar)"]
        B["AWS Budgets alarms<br/>$1 and $5, actual and forecast<br/>(created first)"]
        S["EventBridge Scheduler<br/>daily, 1 schedule"] --> L["Lambda (Python, no VPC)<br/>incremental CFPB pull"]
        L -->|"raw JSON/CSV"| R[("S3 raw/<br/>lifecycle: Glacier IR after 30 days")]
        L -->|"partitioned Parquet<br/>year=/month="| P[("S3 processed/")]
        L -->|"failure"| N["SNS topic<br/>email alert"]
        P --> G["Glue Data Catalog<br/>tables and partitions"]
        G --> A["Athena workgroup<br/>per-query scan cap"]
        A --> Q[("S3 athena-results/<br/>expire after 7 days")]
    end
    CFPB["CFPB search API"] --> L
    A --> DBT["dbt-athena models<br/>(Phase 2, run from CI or laptop)"]
    DBT --> T["Tableau Public extract<br/>(Phase 3)"]
```

## Components

| Component | Choice | Why |
|---|---|---|
| Storage | One S3 bucket with `raw/`, `processed/`, `athena-results/` prefixes | Cheapest durable storage; lifecycle rules keep raw and query results from growing |
| Lifecycle | `raw/` to Glacier Instant Retrieval after 30 days; `athena-results/` expire after 7 days | Raw files are rarely reread; query results are disposable |
| Compute | One Python Lambda, no VPC | No NAT gateway and no hourly charge; the daily pull is small |
| Schedule | EventBridge Scheduler, once a day | Free tier covers it |
| Incremental logic | Request complaints received since the latest stored date minus 7 days, then upsert by complaint ID | Captures late updates to company responses |
| Catalog and query | Glue Data Catalog tables, Athena workgroup with a bytes-scanned-per-query limit | Pay per query; the cap prevents a runaway scan |
| Partitions | Partition projection on `year` and `month` | Athena derives the month folders from a rule, so there is no crawler or per-month catalog update |
| Alerts | SNS email on Lambda errors (CloudWatch alarm on the Errors metric) | Free at this volume |
| Cost guardrails | AWS Budgets alarms at $1 and $5, actual and forecast, deployed before any other stack | Early warning against the $0 target |
| Security | Least-privilege IAM role per function, bucket blocks public access, tags `project=complaint-radar` on everything | Standard practice and easy cost attribution |
| Infrastructure as code | AWS CDK (Python) under `infra/` | Repeatable and reviewable with `cdk diff` |

## Not used (cost rules)

Bedrock, SageMaker endpoints, OpenSearch, Redshift, Glue Spark jobs, NAT gateways, and anything billed by
the hour.

## Open questions for Phase 1

- Region: `us-east-2` (Ohio), the only region this AWS account allows (see `docs/aws_setup.md`).
- Whether the Lambda should also refresh FDIC quarterly data, or leave that as a local monthly job.
- Athena per-query scan cap: 1 GB, decided by Griz on 2026-12-11 (see `docs/aws_setup.md`).
