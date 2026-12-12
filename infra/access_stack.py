"""Limits on what CloudFormation may change when it deploys this project."""

from __future__ import annotations

from typing import Any

import aws_cdk as cdk
from aws_cdk import aws_iam as iam
from constructs import Construct
from storage_stack import BUCKET_PREFIX, DATABASE, WORKGROUP

EXECUTION_POLICY = "complaint-radar-cdk-execution"


class AccessStack(cdk.Stack):
    """Managed policy handed to `cdk bootstrap` in place of its default, AdministratorAccess.

    It covers only this project's bucket, Glue database and Athena workgroup, and no IAM actions.
    Later phases extend it as they add services.
    """

    def __init__(self, scope: Construct, construct_id: str, **kwargs: Any):
        super().__init__(scope, construct_id, **kwargs)

        def arn(service: str, resource: str) -> str:
            return f"arn:aws:{service}:{self.region}:{self.account}:{resource}"

        policy = iam.ManagedPolicy(
            self,
            "CdkExecution",
            managed_policy_name=EXECUTION_POLICY,
            description="What CloudFormation may create or change for Complaint Radar",
            statements=[
                iam.PolicyStatement(
                    sid="DataBucket",
                    actions=["s3:*"],
                    resources=[
                        f"arn:aws:s3:::{BUCKET_PREFIX}-{self.account}-{self.region}",
                        f"arn:aws:s3:::{BUCKET_PREFIX}-{self.account}-{self.region}/*",
                    ],
                ),
                iam.PolicyStatement(
                    sid="DataCatalog",
                    actions=["glue:*"],
                    resources=[
                        arn("glue", "catalog"),
                        arn("glue", f"database/{DATABASE}"),
                        arn("glue", f"table/{DATABASE}/*"),
                    ],
                ),
                iam.PolicyStatement(
                    sid="QueryWorkgroup",
                    actions=["athena:*"],
                    resources=[arn("athena", f"workgroup/{WORKGROUP}")],
                ),
                iam.PolicyStatement(
                    sid="ReadCdkSetupVersion",
                    actions=["ssm:GetParameter", "ssm:GetParameters"],
                    resources=[arn("ssm", "parameter/cdk-bootstrap/*")],
                ),
            ],
        )
        cdk.CfnOutput(self, "ExecutionPolicyArn", value=policy.managed_policy_arn)
