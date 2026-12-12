"""AWS CDK app for Complaint Radar. Run through the CDK command in this folder."""

from __future__ import annotations

import os

import aws_cdk as cdk
from budget_stack import BudgetStack

from complaint_radar.config import load_settings

# The account is tied to this Region: its managed policy denies regional services elsewhere.
REGION = "us-east-2"

alert_email = load_settings().alert_email
if not alert_email:
    raise SystemExit("Set ALERT_EMAIL in .env (the address that receives budget alerts).")

app = cdk.App()
cdk.Tags.of(app).add("project", "complaint-radar")
BudgetStack(
    app,
    "ComplaintRadarBudgets",
    alert_email=alert_email,
    description="Complaint Radar: monthly cost alarms at $1 and $5",
    env=cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=REGION),
    # This stack has no files to upload, so it can go out before `cdk bootstrap` creates anything.
    synthesizer=cdk.LegacyStackSynthesizer(),
)
app.synth()
