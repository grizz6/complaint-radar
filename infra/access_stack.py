"""Limits on what CloudFormation, and the roles it creates, may do for this project."""

from __future__ import annotations

from typing import Any

import aws_cdk as cdk
from aws_cdk import aws_iam as iam
from constructs import Construct
from storage_stack import BUCKET_PREFIX, DATABASE, WORKGROUP

PROJECT = "complaint-radar"
EXECUTION_POLICY = f"{PROJECT}-cdk-execution"
BOUNDARY_POLICY = f"{PROJECT}-boundary"
DEPLOYER_POLICY = f"{PROJECT}-deployer"


class AccessStack(cdk.Stack):
    """Three managed policies.

    The execution policy replaces `cdk bootstrap`'s default, AdministratorAccess, and covers only
    this project's resources. The boundary caps every role CloudFormation creates: the execution
    policy may create project roles only with the boundary attached, and may never remove it, so a
    deployment cannot grant itself more access.

    The deployer policy is for the person's access key on their laptop. It can deploy through the
    CDK roles, load data, run queries and read logs. It cannot change IAM, the cost alarms or this
    stack, so a leaked key cannot widen its own access or switch off the warnings.
    """

    def __init__(self, scope: Construct, construct_id: str, **kwargs: Any):
        super().__init__(scope, construct_id, **kwargs)
        bucket = f"arn:aws:s3:::{BUCKET_PREFIX}-{self.account}-{self.region}"
        functions = self._arn("lambda", f"function:{PROJECT}-*")
        log_groups = self._arn("logs", f"log-group:/aws/lambda/{PROJECT}-*")

        boundary = iam.ManagedPolicy(
            self,
            "Boundary",
            managed_policy_name=BOUNDARY_POLICY,
            description="The most any Complaint Radar role may do",
            statements=[
                iam.PolicyStatement(
                    sid="UseDataBucket",
                    actions=[
                        "s3:GetObject",
                        "s3:PutObject",
                        "s3:AbortMultipartUpload",
                        "s3:ListBucket",
                    ],
                    resources=[bucket, f"{bucket}/*"],
                ),
                iam.PolicyStatement(
                    sid="WriteLogs",
                    actions=["logs:CreateLogStream", "logs:PutLogEvents"],
                    resources=[log_groups],
                ),
                iam.PolicyStatement(
                    sid="StartFunctions",
                    actions=["lambda:InvokeFunction"],
                    resources=[functions],
                ),
            ],
        )

        roles = f"arn:aws:iam::{self.account}:role/{PROJECT}-*"
        policy = iam.ManagedPolicy(
            self,
            "CdkExecution",
            managed_policy_name=EXECUTION_POLICY,
            description="What CloudFormation may create or change for Complaint Radar",
            statements=[
                self._allow("DataBucket", ["s3:*"], [bucket, f"{bucket}/*"]),
                self._allow(
                    "DataCatalog",
                    ["glue:*"],
                    [
                        self._arn("glue", "catalog"),
                        self._arn("glue", f"database/{DATABASE}"),
                        self._arn("glue", f"table/{DATABASE}/*"),
                    ],
                ),
                self._allow(
                    "QueryWorkgroup", ["athena:*"], [self._arn("athena", f"workgroup/{WORKGROUP}")]
                ),
                self._allow(
                    "ReadCdkSetupVersion",
                    ["ssm:GetParameter", "ssm:GetParameters"],
                    [self._arn("ssm", "parameter/cdk-bootstrap/*")],
                ),
                self._allow(
                    "ReadCdkPackages",
                    ["s3:GetObject"],
                    [f"arn:aws:s3:::cdk-hnb659fds-assets-{self.account}-{self.region}/*"],
                ),
                self._allow("Functions", ["lambda:*"], [functions]),
                self._allow(
                    "Schedules",
                    ["scheduler:*"],
                    [self._arn("scheduler", f"schedule/default/{PROJECT}-*")],
                ),
                self._allow("AlertTopics", ["sns:*"], [self._arn("sns", f"{PROJECT}-*")]),
                self._allow(
                    "Alarms", ["cloudwatch:*"], [self._arn("cloudwatch", f"alarm:{PROJECT}-*")]
                ),
                self._allow("LogGroups", ["logs:*"], [log_groups]),
                self._allow(
                    "ListLogGroups", ["logs:DescribeLogGroups"], [self._arn("logs", "log-group:*")]
                ),
                iam.PolicyStatement(
                    sid="GrantOnlyWithinBoundary",
                    actions=[
                        "iam:CreateRole",
                        "iam:PutRolePolicy",
                        "iam:DeleteRolePolicy",
                        "iam:AttachRolePolicy",
                        "iam:DetachRolePolicy",
                        "iam:PutRolePermissionsBoundary",
                    ],
                    resources=[roles],
                    conditions={
                        "StringEquals": {"iam:PermissionsBoundary": boundary.managed_policy_arn}
                    },
                ),
                self._allow(
                    "ManageProjectRoles",
                    [
                        "iam:GetRole",
                        "iam:GetRolePolicy",
                        "iam:ListRolePolicies",
                        "iam:ListAttachedRolePolicies",
                        "iam:UpdateRole",
                        "iam:UpdateRoleDescription",
                        "iam:UpdateAssumeRolePolicy",
                        "iam:TagRole",
                        "iam:UntagRole",
                        "iam:DeleteRole",
                    ],
                    [roles],
                ),
                iam.PolicyStatement(
                    sid="HandRolesToServices",
                    actions=["iam:PassRole"],
                    resources=[roles],
                    conditions={
                        "StringEquals": {
                            "iam:PassedToService": [
                                "lambda.amazonaws.com",
                                "scheduler.amazonaws.com",
                            ]
                        }
                    },
                ),
            ],
        )
        cdk.CfnOutput(self, "ExecutionPolicyArn", value=policy.managed_policy_arn)
        self._deployer_policy(bucket, functions, log_groups)

    def _deployer_policy(self, bucket: str, functions: str, log_groups: str) -> None:
        iam.ManagedPolicy(
            self,
            "Deployer",
            managed_policy_name=DEPLOYER_POLICY,
            description="Day-to-day access for the Complaint Radar deployer user",
            statements=[
                self._allow(
                    "DeployThroughCdk",
                    ["sts:AssumeRole"],
                    [
                        f"arn:aws:iam::{self.account}:role/cdk-hnb659fds-{role}-role-"
                        f"{self.account}-{self.region}"
                        for role in ("deploy", "file-publishing", "lookup")
                    ],
                ),
                self._allow(
                    "ReadStacks",
                    [
                        "cloudformation:DescribeStacks",
                        "cloudformation:DescribeStackEvents",
                        "cloudformation:DescribeStackResources",
                        "cloudformation:GetTemplate",
                    ],
                    [
                        self._arn("cloudformation", "stack/ComplaintRadar*/*"),
                        self._arn("cloudformation", "stack/CDKToolkit/*"),
                    ],
                ),
                self._allow("ListData", ["s3:ListBucket", "s3:GetBucketLocation"], [bucket]),
                self._allow("LoadData", ["s3:GetObject", "s3:PutObject"], [f"{bucket}/*"]),
                self._allow(
                    "ReadCatalog",
                    [
                        "glue:GetDatabase",
                        "glue:GetDatabases",
                        "glue:GetTable",
                        "glue:GetTables",
                        "glue:GetPartitions",
                    ],
                    [
                        self._arn("glue", "catalog"),
                        self._arn("glue", f"database/{DATABASE}"),
                        self._arn("glue", f"table/{DATABASE}/*"),
                    ],
                ),
                self._allow(
                    "RunQueries",
                    [
                        "athena:StartQueryExecution",
                        "athena:StopQueryExecution",
                        "athena:GetQueryExecution",
                        "athena:GetQueryResults",
                        "athena:GetWorkGroup",
                    ],
                    [self._arn("athena", f"workgroup/{WORKGROUP}")],
                ),
                self._allow(
                    "RunDailyJob",
                    ["lambda:InvokeFunction", "lambda:GetFunctionConfiguration"],
                    [functions],
                ),
                self._allow(
                    "ReadJobHealth",
                    [
                        "logs:FilterLogEvents",
                        "logs:GetLogEvents",
                        "logs:DescribeLogStreams",
                        "scheduler:GetSchedule",
                        "cloudwatch:DescribeAlarms",
                        "cloudwatch:DescribeAlarmHistory",
                    ],
                    [
                        log_groups,
                        self._arn("scheduler", f"schedule/default/{PROJECT}-*"),
                        self._arn("cloudwatch", "alarm:*"),  # listing alarms is all or nothing
                    ],
                ),
                self._allow(
                    "ReadBudgets",
                    ["budgets:ViewBudget"],
                    [f"arn:aws:budgets::{self.account}:budget/{PROJECT}-*"],
                ),
            ],
        )

    def _arn(self, service: str, resource: str) -> str:
        return f"arn:aws:{service}:{self.region}:{self.account}:{resource}"

    @staticmethod
    def _allow(sid: str, actions: list[str], resources: list[str]) -> iam.PolicyStatement:
        return iam.PolicyStatement(sid=sid, actions=actions, resources=resources)
