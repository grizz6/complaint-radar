# MCP scouting (Phase 0, Step 0.3)

Research only. Nothing was installed. Checked 2026-12-10 against each repository on GitHub (license, last
commit, README).

## Recommendation

| Server | Maintainer | What it would do for us | Phase it helps | Credentials needed | Risk | Recommendation |
|---|---|---|---|---|---|---|
| AWS Documentation (`awslabs.aws-documentation-mcp-server`) | AWS Labs (official), Apache-2.0, last commit 2026-11-30 | Search and read current AWS docs (Lambda, Athena, Glue, EventBridge Scheduler limits and pricing pages) | 1, 2 | None | Low: read-only, public docs, runs locally with `uvx` | **Later** (install at the start of Phase 1) |
| AWS IaC (`awslabs.aws-iac-mcp-server`) | AWS Labs (official), Apache-2.0, last commit 2026-11-17 | CDK docs and best practices, CDK Nag security checks, CloudFormation template validation, deployment failure analysis. Replaces the old CDK MCP server, which was removed on 2026-04-17. | 1 | None for docs and validation; read access to CloudFormation and CloudTrail for troubleshooting | Low if run with a read-only profile | **Later** (Phase 1, read-only profile) |
| AWS Pricing (`awslabs.aws-pricing-mcp-server`) | AWS Labs (official), Apache-2.0, last commit 2026-12-03 | Estimate monthly cost of the Phase 1 stack before any `cdk deploy` | 1 | AWS credentials with `pricing:*` (read-only; the Price List API is free) | Low | **Later** (Phase 1, before the first deploy) |
| AWS Billing and Cost Management (`awslabs.billing-cost-management-mcp-server`) | AWS Labs (official), Apache-2.0, last commit 2026-12-09 | Read-only spend checks, budgets, free tier usage. Replaces the old Cost Explorer MCP server (removed 2026-04-17). | 1+ | Read-only billing permissions | Medium: some tools call the Cost Explorer API, which AWS bills per request. That conflicts with the $0 rule. | **Skip for now.** Budget alarms by email cover this for free. Revisit only with your approval. |
| AWS CloudWatch (`awslabs.cloudwatch-mcp-server`) | AWS Labs (official), Apache-2.0, last commit 2026-11-17 | Read Lambda logs, metrics and alarm history when the daily pipeline fails | 1+ | Read-only CloudWatch and Logs permissions | Low with a read-only profile | **Later** (after the first deploy) |
| DuckDB / MotherDuck local (`mcp-server-motherduck`) | MotherDuck (vendor), MIT, last commit 2026-11-14 | Query the local Parquet files with SQL from chat | 0, 2, 4 | None for local DuckDB (MotherDuck token only for their cloud) | Low in read-only mode; duplicates the `duckdb` Python package we already use | **Later, optional** |
| GitHub (`github/github-mcp-server`) | GitHub (official), MIT, last commit 2026-12-10 | Issues, PRs, Actions runs | All | GitHub token | Low, but redundant: `gh` is already installed and logged in as grizz6 | **Skip** |
| US Census Bureau Data API MCP | US Census Bureau (official), CC0-1.0, last commit 2026-03-13 | Census API lookups with variable metadata | 0 | Census API key, plus Docker and a local Postgres database | Low risk but heavy setup for the 52 numbers we need | **Skip** |
| CFPB, FDIC, FFIEC official MCP servers | None found | None | None | None | None | **None exist** (searched the `cfpb` GitHub org and agency sites) |
| Third-party HMDA or CFPB wrappers | Individuals and companies | Convenience wrappers around the same public APIs | None | Varies | Not authoritative; rules forbid them as a primary source | **Skip** |

## What I'm asking you to approve

Nothing for Phase 0. At the start of Phase 1 I will ask to add, with project scope and no secrets in
committed config:

1. AWS Documentation (no credentials).
2. AWS IaC (read-only `complaint-radar-readonly` profile for the troubleshooting tools).
3. AWS Pricing (same read-only profile).

CloudWatch would follow after the first deployment.

## Notes

- The AWS Labs catalog removed 12 deprecated server folders on 2026-04-17, including `cdk-mcp-server` and
  `cost-explorer-mcp-server`. The kickoff's CDK and Cost Explorer candidates map to the IaC and Billing and
  Cost Management servers above.
- Every AWS server above runs locally through `uvx` and uses whichever AWS profile it is given. None of them
  should ever get the profile that can deploy.
