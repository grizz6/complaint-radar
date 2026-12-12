"""AWS CDK app for Complaint Radar. Run through the CDK command in this folder."""

from __future__ import annotations

import os
from pathlib import Path

import aws_cdk as cdk
from access_stack import AccessStack
from budget_stack import BudgetStack
from daily_job_stack import DailyJobStack, build_package
from storage_stack import StorageStack

from complaint_radar.config import get_source, load_settings

# The account is tied to this Region: its managed policy denies regional services elsewhere.
REGION = "us-east-2"

alert_email = load_settings().alert_email
if not alert_email:
    raise SystemExit(
        "Set ALERT_EMAIL in .env (the address that receives budget and failure alerts)."
    )

app = cdk.App()
cdk.Tags.of(app).add("project", "complaint-radar")
env = cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=REGION)

# These two stacks upload no files, so they can go out before `cdk bootstrap`: the cost alarms have
# to exist first, and the access policy is an input to bootstrap itself.
BudgetStack(
    app,
    "ComplaintRadarBudgets",
    alert_email=alert_email,
    description="Complaint Radar: monthly cost alarms at $1 and $5",
    env=env,
    synthesizer=cdk.LegacyStackSynthesizer(),
)
AccessStack(
    app,
    "ComplaintRadarAccess",
    description="Complaint Radar: permissions CloudFormation uses to deploy the project",
    env=env,
    synthesizer=cdk.LegacyStackSynthesizer(),
)
StorageStack(
    app,
    "ComplaintRadarStorage",
    description="Complaint Radar: data bucket, Glue catalog and Athena workgroup",
    env=env,
    termination_protection=True,
)
bulk_file = next(m for m in get_source("cfpb_complaints")["methods"] if m["name"] == "bulk_csv_zip")
DailyJobStack(
    app,
    "ComplaintRadarDailyJob",
    description="Complaint Radar: daily complaints refresh, schedule and failure emails",
    env=env,
    package_dir=build_package(Path(__file__).parent / "build"),
    source_url=bulk_file["expected_url"],
    alert_email=alert_email,
)
app.synth()
