# AWS setup for Phase 1

Everything on this page is done by Griz in her own browser and Terminal. No AI agent signs in to the AWS
console, and no keys are ever pasted into a chat.

## Step 1: Secure the root account (console, about 5 minutes)

The root user is the email address the account was opened with. It should only be used for account-level
tasks like these.

1. Sign in at https://console.aws.amazon.com/ as the root user.
2. **Change the root email** (the current one is a Webster address that closes around May 2027): open the
   account menu in the top right, choose **Account**, click **Edit** next to the account name, email and
   password, enter your Gmail address, and confirm the code AWS sends there.
3. **Turn on MFA for root** if it is not on already: account menu, **Security credentials**,
   **Assign MFA device**, and follow the prompts with an authenticator app or passkey.

## Step 2: Install the AWS command-line tool (Terminal, about 2 minutes)

Installs the official `aws` command with Homebrew. Griz approves this install before it runs.

```bash
brew install awscli
```

## Step 3: Create the two project users (console, about 10 minutes)

Still signed in as root, open **IAM** (search "IAM" in the top bar), then **Users**, **Create user**.

| User | Used for | Permissions |
|---|---|---|
| `complaint-radar-deployer` | Deploying the pipeline with AWS CDK from your laptop | `AdministratorAccess` only until the one-time CDK setup (`cdk bootstrap`) is done, then swapped for a policy that can only use the CDK deployment roles |
| `complaint-radar-readonly` | Optional MCP servers that read docs, prices and logs | `ReadOnlyAccess` |

For each user: leave **console access off**, attach the permissions above, create the user, then open it and
choose **Security credentials**, **Create access key**, **Command Line Interface (CLI)**. Keep the window open
for the next step.

Then save the keys on your laptop. Each command asks four questions: paste the access key ID, paste the
secret access key, type `us-east-1`, and type `json`.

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
| Region | `us-east-1` (Northern Virginia) | Usually among the cheapest regions, has every service we need, and AWS billing metrics are published there |
| Athena per-query scan cap | 1 GB (Griz, 2026-12-11) | Room for growth and for wider tables; at $5 per TB scanned, one query costs at most half a cent. The full complaints table is about 150 MB, so typical queries stay far below the cap |

## Expected monthly cost

Prices are from the official AWS price list for `us-east-1` (files published 2026-12-01 to 2026-12-11).
Usage numbers are estimates for one daily run and are listed so they can be checked.

| Service | Price (list) | Expected usage | Estimated cost |
|---|---|---|---|
| S3 storage (Standard) | $0.023 per GB-month | about 2 GB | about $0.05 |
| S3 requests | $0.005 per 1,000 writes, $0.004 per 10,000 reads | a few thousand a month | under $0.05 |
| Lambda (ARM) | $0.0000133334 per GB-second, $0.20 per million requests | 30 runs of about 2 minutes at 1 GB | about $0.05 |
| EventBridge Scheduler | first 14 million scheduled invocations free | 30 a month | $0 |
| Glue Data Catalog | free tier, then $1 per 100,000 objects | a few hundred tables and partitions | $0 |
| Athena | $5.00 per TB scanned | 200 queries of about 150 MB each; capped at 1 GB per query | about $0.15 (at most $1.00 if every query hit the cap) |
| SNS email alerts | first 1,000 email notifications free | a few | $0 |
| CloudWatch alarm | $0.10 per alarm-month | 1 failure alarm | $0.10 (may be covered by the free tier) |
| AWS Budgets | not in the price list; pricing page could not be read automatically | 2 budgets | to be confirmed before deploying |

**Estimate: well under $1 a month.** Budget alarms at $1 and $5 are deployed first, before anything else.
A full estimate and the exact `cdk diff` are shown before every deployment.
