"""The daily refresh of complaints and results: Lambda function, schedule, and failure emails."""

from __future__ import annotations

import json
import shutil
import subprocess
from importlib.metadata import version
from pathlib import Path
from typing import Any

import aws_cdk as cdk
from access_stack import BOUNDARY_POLICY, PROJECT
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cloudwatch_actions as actions
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_scheduler as scheduler
from aws_cdk import aws_scheduler_targets as targets
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as subscriptions
from constructs import Construct
from sql_bundle import build_sql_bundle
from storage_stack import BUCKET_PREFIX

SOURCE_DIR = Path(__file__).resolve().parents[1] / "src" / "complaint_radar"
FUNCTION_NAME = f"{PROJECT}-daily-refresh"
MEMORY_MB = 3008
DUCKDB_MEMORY = "1500MB"  # about half, leaving room for Python, uploads and file cache


def build_package(out_dir: Path) -> Path:
    """Assemble the Lambda folder: the job's modules, the dbt SQL, and DuckDB for Linux on ARM."""
    shutil.rmtree(out_dir, ignore_errors=True)
    package = out_dir / "complaint_radar"
    package.mkdir(parents=True)
    for name in ("__init__.py", "complaints_sql.py"):
        shutil.copy(SOURCE_DIR / name, package / name)
    shutil.copytree(
        SOURCE_DIR / "pipeline", package / "pipeline", ignore=shutil.ignore_patterns("__pycache__")
    )
    bundle = package / "pipeline" / "results_sql.json"
    bundle.write_text(json.dumps(build_sql_bundle(), indent=1))
    subprocess.run(
        [
            *("uv", "pip", "install", "--quiet", "--no-deps", "--only-binary", ":all:"),
            *("--python-platform", "aarch64-manylinux_2_28", "--python-version", "3.14"),
            *("--target", str(out_dir), f"duckdb=={version('duckdb')}"),
        ],
        check=True,
    )
    return out_dir


class DailyJobStack(cdk.Stack):
    """Runs the refresh once a day and emails when it fails or stops running."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        package_dir: Path,
        source_url: str,
        alert_email: str,
        **kwargs: Any,
    ):
        super().__init__(scope, construct_id, **kwargs)
        iam.PermissionsBoundary.of(self).apply(
            iam.ManagedPolicy.from_managed_policy_name(self, "Boundary", BOUNDARY_POLICY)
        )
        function = self._function(package_dir, source_url)
        self._schedule(function)
        self._alerts(function, alert_email)
        cdk.CfnOutput(self, "FunctionName", value=function.function_name)

    def _function(self, package_dir: Path, source_url: str) -> lambda_.Function:
        bucket = f"{BUCKET_PREFIX}-{self.account}-{self.region}"
        log_group = logs.LogGroup(
            self,
            "Logs",
            log_group_name=f"/aws/lambda/{FUNCTION_NAME}",
            retention=logs.RetentionDays.THREE_MONTHS,
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )
        role = iam.Role(
            self,
            "JobRole",
            role_name=FUNCTION_NAME,
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            description="Daily refresh: replace complaint months and rebuild the results",
        )
        log_group.grant_write(role)
        role.add_to_policy(
            iam.PolicyStatement(
                sid="WriteTablesAndState",
                actions=["s3:PutObject", "s3:AbortMultipartUpload"],
                resources=[
                    f"arn:aws:s3:::{bucket}/processed/complaints/*",
                    f"arn:aws:s3:::{bucket}/processed/mart_*",
                    f"arn:aws:s3:::{bucket}/state/*",
                ],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="ReadTablesAndState",
                actions=["s3:GetObject"],
                resources=[
                    f"arn:aws:s3:::{bucket}/processed/*",
                    f"arn:aws:s3:::{bucket}/state/*",
                ],
            )
        )
        role.add_to_policy(
            # Also makes S3 answer "not found" instead of "access denied" for a missing state file.
            iam.PolicyStatement(
                sid="ListTablesAndState",
                actions=["s3:ListBucket"],
                resources=[f"arn:aws:s3:::{bucket}"],
                conditions={"StringLike": {"s3:prefix": ["processed/*", "state/*"]}},
            )
        )
        return lambda_.Function(
            self,
            "Function",
            function_name=FUNCTION_NAME,
            description="Refreshes complaints from the CFPB's daily file and rebuilds the results",
            runtime=lambda_.Runtime.PYTHON_3_14,
            architecture=lambda_.Architecture.ARM_64,
            handler="complaint_radar.pipeline.handler.handler",
            code=lambda_.Code.from_asset(str(package_dir)),
            role=role,
            log_group=log_group,
            memory_size=MEMORY_MB,
            ephemeral_storage_size=cdk.Size.gibibytes(10),
            timeout=cdk.Duration.minutes(15),
            retry_attempts=0,  # the job retries downloads itself, and tomorrow's run self-repairs
            environment={
                "DATA_BUCKET": bucket,
                "SOURCE_URL": source_url,
                "DUCKDB_MEMORY": DUCKDB_MEMORY,
            },
        )

    def _schedule(self, function: lambda_.Function) -> None:
        role = iam.Role(
            self,
            "ScheduleRole",
            role_name=f"{PROJECT}-schedule",
            assumed_by=iam.ServicePrincipal(
                "scheduler.amazonaws.com",
                conditions={"StringEquals": {"aws:SourceAccount": self.account}},
            ),
            description="Lets the daily schedule start the refresh",
        )
        scheduler.Schedule(
            self,
            "Daily",
            schedule_name=FUNCTION_NAME,
            description="The CFPB rebuilds its file around 10:15 UTC; run after that",
            schedule=scheduler.ScheduleExpression.cron(hour="11", minute="30"),
            target=targets.LambdaInvoke(function, role=role),
        )

    def _alerts(self, function: lambda_.Function, alert_email: str) -> None:
        topic = sns.Topic(
            self, "Alerts", topic_name=f"{PROJECT}-alerts", display_name="Complaint Radar"
        )
        topic.add_subscription(subscriptions.EmailSubscription(alert_email))
        failed = cloudwatch.Alarm(
            self,
            "Failed",
            alarm_name=f"{PROJECT}-daily-refresh-failed",
            alarm_description=(
                "The daily complaints refresh failed. Published data is unchanged, and the next "
                f"run repairs it. The reason is in CloudWatch Logs: /aws/lambda/{FUNCTION_NAME}"
            ),
            metric=function.metric_errors(period=cdk.Duration.minutes(5), statistic="Sum"),
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        stopped = cloudwatch.Alarm(
            self,
            "Stopped",
            alarm_name=f"{PROJECT}-daily-refresh-not-running",
            alarm_description="The daily complaints refresh has not run for two days.",
            metric=function.metric_invocations(period=cdk.Duration.days(1), statistic="Sum"),
            threshold=1,
            evaluation_periods=2,
            comparison_operator=cloudwatch.ComparisonOperator.LESS_THAN_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.BREACHING,
        )
        for alarm in (failed, stopped):
            alarm.add_alarm_action(actions.SnsAction(topic))
