# AWS setup for Phase 1

Everything on this page is done by Griz in her own browser and Terminal. No AI agent signs in to the AWS
console, and no keys are ever pasted into a chat.

## Step 1: Know the account type (console, about 2 minutes)

This project uses AWS's simplified sign-up, where AWS creates a "project account" and manages its
guardrails. That has three consequences, checked on 2026-12-12:

- **One region.** Regional services work only in the project's region, which is `us-east-2` (Ohio). The same
  read-only calls succeed there and are denied by AWS's managed policy in `us-east-1`.
- **No root email on the project account.** You sign in with the identity you signed up with, so protect that
  login with two-factor sign-in.
- **Free plan with an end date.** It ends on the date shown in the console, or earlier if the credits run out.
  Upgrade to the paid plan before then to keep the pipeline running.

"Advanced features" are not needed. Activating them cannot be undone, requires the paid plan, and removes the
built-in spend limit. Sources:
[activating advanced features](https://docs.aws.amazon.com/accounts/latest/reference/activate-advanced-features.html),
[managed policies](https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.html).

## Step 2: Install the AWS command-line tool (Terminal, about 2 minutes)

Installs the official `aws` command with Homebrew. Griz approves this install before it runs.

```bash
brew install awscli
```

## Step 3: Create the two project users (console, about 10 minutes)

In the console, open **IAM** (search "IAM" in the top bar), then **Users**, **Create user**.

| User | Used for | Permissions |
|---|---|---|
| `complaint-radar-deployer` | Deploying the pipeline with AWS CDK from your laptop | `AdministratorAccess` only during setup, then swapped for the `complaint-radar-deployer` policy (see [Reducing the deployer's access](#reducing-the-deployers-access)) |
| `complaint-radar-readonly` | Optional MCP servers that read docs, prices and logs | `ReadOnlyAccess` |

For each user: leave **console access off**, attach the permissions above, create the user, then open it and
choose **Security credentials**, **Create access key**, **Command Line Interface (CLI)**. Keep the window open
for the next step.

Then save the keys on your laptop. Each command asks four questions: paste the access key ID, paste the
secret access key, type `us-east-2`, and type `json`.

```bash
aws configure --profile complaint-radar
```

```bash
aws configure --profile complaint-radar-readonly
```

To confirm the profile works without showing any secret, this prints only the account number and user name:

```bash
aws sts get-caller-identity --profile complaint-radar
```

The keys are stored in `~/.aws/credentials` on your Mac, outside the project folder, so they can never be
committed.

## Step 4: Decisions

| Decision | Recommendation | Why |
|---|---|---|
| Region | `us-east-2` (Ohio) | The only region where this account can run the services we need; list prices match `us-east-1` |
| Athena per-query scan cap | 1 GB (Griz, 2026-12-11) | Room for growth and for wider tables; at $5 per TB scanned, one query costs at most half a cent. The full complaints table is about 150 MB, so typical queries stay far below the cap |

## Expected monthly cost

Prices are from the official AWS price list for `us-east-2`, checked 2026-12-12.
Usage numbers are estimates for one daily run and are listed so they can be checked.

| Service | Price (list) | Expected usage | Estimated cost |
|---|---|---|---|
| S3 storage (Standard) | $0.023 per GB-month | under 1 GB | under $0.03 |
| S3 requests | $0.005 per 1,000 writes, $0.004 per 10,000 reads | a few thousand a month | under $0.05 |
| Lambda (ARM) | $0.0000133334 per GB-second, $0.20 per million requests | 30 runs of about 4 minutes at 3 GB (first run: 4 min 10 s), with 10 GB of temporary disk | at most about $0.30 |
| EventBridge Scheduler | first 14 million scheduled invocations free | 30 a month | $0 |
| Glue Data Catalog | free tier, then $1 per 100,000 objects | a few hundred tables and partitions | $0 |
| Athena | $5.00 per TB scanned | 200 queries of about 150 MB each; capped at 1 GB per query | about $0.15 (at most $1.00 if every query hit the cap) |
| SNS email alerts | first 1,000 email notifications free | a few | $0 |
| CloudWatch alarms | $0.10 per alarm-month | 2 alarms | $0.20 (may be covered by the free tier) |
| AWS Budgets | budgets and their notifications are free of charge ([pricing page](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/)) | 2 budgets | $0 |

**Estimate: under $1 a month.** Budget alarms at $1 and $5 are deployed first, before anything else.
A full estimate and the exact `cdk diff` are shown before every deployment.

## Budget alarms

The code is in `infra/`. Each budget emails the address in `ALERT_EMAIL` (set in `.env`) when actual or forecast
spend passes its limit. Credits are excluded, so the alarms measure real usage even while credits pay for it.
AWS updates billing data about once a day, so an alert can arrive up to a day or so late.

This installs the CDK tool inside the project, then previews the change without creating anything:

```bash
cd infra && npm ci && npx cdk diff --method=template --profile complaint-radar
```

## Storage and queries

| Piece | What it does |
|---|---|
| S3 bucket | Private and encrypted, HTTPS only. `athena-results/` is deleted after 7 days, `processed/` and `state/` are kept |
| Glue database `complaint_radar` | Table definitions for complaints, FDIC institutions, HMDA lender volumes, state population and the five result tables |
| Athena workgroup `complaint-radar` | Stops any query that would scan more than 1 GB |
| Policy `complaint-radar-cdk-execution` | Limits what CloudFormation may change to this project's resources, in place of CDK's default administrator access |
| Policy `complaint-radar-boundary` | The most any role created for this project may do |

**Deploy order.** The policy goes first, because the one-time CDK setup uses it. Run from `infra/`, with
`ACCOUNT` set to the AWS account number:

```bash
npx cdk deploy ComplaintRadarAccess --profile complaint-radar
npx cdk bootstrap aws://$ACCOUNT/us-east-2 --profile complaint-radar --termination-protection \
  --cloudformation-execution-policies arn:aws:iam::$ACCOUNT:policy/complaint-radar-cdk-execution
npx cdk deploy ComplaintRadarStorage --profile complaint-radar
```

**Uploading the processed data.** Run from the project folder, with `BUCKET` set to the `DataBucketName` the
storage stack prints. Complaint narratives and raw downloads stay local.

```bash
DEST=s3://$BUCKET/processed
aws s3 sync data/processed/cfpb_complaints $DEST/complaints --exclude "*" --include "*.parquet" --profile complaint-radar
aws s3 cp data/processed/fdic/institutions.parquet $DEST/fdic_institutions/ --profile complaint-radar
aws s3 cp data/processed/hmda/lender_volumes.parquet $DEST/hmda_lender_volumes/ --profile complaint-radar
aws s3 cp data/processed/census/state_population.parquet $DEST/state_population/ --profile complaint-radar
aws s3 cp data/processed/fdic/financials.parquet $DEST/fdic_financials/ --profile complaint-radar
aws s3 cp data/processed/company_members/company_members.parquet $DEST/company_members/ --profile complaint-radar
```

**Removing it.** The storage stack has deletion protection, and the bucket is kept even if the stack is deleted,
so a mistake cannot destroy the data. To stop completely: turn off the protection, run `cdk destroy`, then empty
and delete the bucket in the S3 console.

## Daily job

`ComplaintRadarDailyJob` runs at 11:30 UTC, after the CFPB rebuilds its file (around 10:15 UTC). Deploy it after
`ComplaintRadarAccess`, which must be updated first because it holds the new permissions:

```bash
npx cdk deploy ComplaintRadarAccess ComplaintRadarStorage ComplaintRadarDailyJob --profile complaint-radar
```

AWS then emails a link that must be clicked once to confirm the failure alerts. To run the job by hand:

```bash
aws lambda invoke --function-name complaint-radar-daily-refresh --cli-read-timeout 900 --profile complaint-radar /dev/stdout
```

## Reducing the deployer's access

Once the daily job is live, the deployer key no longer needs administrator rights. The
`complaint-radar-deployer` policy in `ComplaintRadarAccess` replaces them:

| Can | Cannot |
|---|---|
| Deploy the storage and daily job stacks through the CDK roles | Change users, keys, roles or policies |
| Upload data, run Athena queries in the project workgroup | Delete data files or the bucket |
| Start the daily job, read its logs, alarms and schedule | Change or remove the cost alarms |
| View the budgets | Use any other AWS service |

In the console: **IAM**, **Users**, `complaint-radar-deployer`, **Permissions** tab.

1. **Add permissions**, **Attach policies directly**, search `complaint-radar-deployer`, tick it, **Add permissions**.
2. Tick `AdministratorAccess` and choose **Remove**.

Add the new policy first, so the key always has working access. The budgets and access stacks are changed
rarely and on purpose need administrator rights: attach `AdministratorAccess` again for that one deployment,
then remove it.

## Daily website data

The workflow `.github/workflows/daily-website-data.yml` copies four result files from AWS to the website each day
at 12:47 UTC. Temporary access without a stored key was the first plan, but AWS blocks it for this account type
(`iam:*Provider*` in the [managed policies](https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.html)).
It uses a separate key that can only read those four files.

**1. Create the user.** In the console: **IAM**, **Users**, **Create user**, name `complaint-radar-website`, console
access **off**, no permissions yet. Open the user, then **Add permissions**, **Create inline policy**, **JSON**. Paste
this with `BUCKET` replaced by the data bucket's name (all four lines), and name it `read-website-results`:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadWebsiteResults",
      "Effect": "Allow",
      "Action": "s3:GetObject",
      "Resource": [
        "arn:aws:s3:::BUCKET/processed/mart_company_rankings/mart_company_rankings.parquet",
        "arn:aws:s3:::BUCKET/processed/mart_company_responses/mart_company_responses.parquet",
        "arn:aws:s3:::BUCKET/processed/mart_company_jumps/mart_company_jumps.parquet",
        "arn:aws:s3:::BUCKET/processed/mart_company_monthly/mart_company_monthly.parquet"
      ]
    }
  ]
}
```

Until the secrets below exist, the daily run stops early and reports nothing to do.

**2. Save four secrets** in the GitHub repository under **Settings**, **Secrets and variables**, **Actions**:

| Secret | Where it comes from |
|---|---|
| `WEBSITE_AWS_ACCESS_KEY_ID` | The new user's **Security credentials**, **Create access key**, **Application running outside AWS** |
| `WEBSITE_AWS_SECRET_ACCESS_KEY` | The same screen, shown once |
| `DATA_BUCKET` | The data bucket's name, in the S3 console |
| `RENDER_DEPLOY_HOOK` | Render, `complaint-radar-site`, **Settings**, **Deploy Hook** |

**3. Run it once** from the repository's **Actions** tab: **Daily website data**, **Run workflow**.

Replace the key about every 90 days: create a second one, update the two secrets, run the workflow, then delete the
old key. GitHub emails the repository owner if a run fails, and pauses schedules in public repositories after 60 days
without any repository activity.
