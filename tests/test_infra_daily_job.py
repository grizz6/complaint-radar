import aws_cdk as cdk
import pytest
from access_stack import BOUNDARY_POLICY, DEPLOYER_POLICY, EXECUTION_POLICY, AccessStack
from aws_cdk.assertions import Match, Template
from daily_job_stack import DailyJobStack

ENV = cdk.Environment(account="111111111111", region="us-east-2")


@pytest.fixture(scope="module")
def job(tmp_path_factory) -> Template:
    package = tmp_path_factory.mktemp("package")
    (package / "placeholder.py").write_text("")
    stack = DailyJobStack(
        cdk.App(),
        "TestJob",
        env=ENV,
        package_dir=package,
        source_url="https://example.com/file.zip",
        alert_email="alerts@example.com",
    )
    return Template.from_stack(stack)


@pytest.fixture(scope="module")
def policies() -> dict[str, list[dict]]:
    template = Template.from_stack(AccessStack(cdk.App(), "TestAccess", env=ENV))
    found = template.find_resources("AWS::IAM::ManagedPolicy").values()
    return {
        p["Properties"]["ManagedPolicyName"]: p["Properties"]["PolicyDocument"]["Statement"]
        for p in found
    }


def as_list(value) -> list:
    return value if isinstance(value, list) else [value]


def test_runs_once_a_day_after_the_cfpb_publishes(job: Template) -> None:
    job.has_resource_properties(
        "AWS::Scheduler::Schedule", {"ScheduleExpression": "cron(30 11 * * ? *)"}
    )


def test_function_fits_the_full_file_and_never_repeats_itself(job: Template) -> None:
    job.has_resource_properties(
        "AWS::Lambda::Function",
        {"Timeout": 900, "EphemeralStorage": {"Size": 10240}, "Architectures": ["arm64"]},
    )
    job.has_resource_properties("AWS::Lambda::EventInvokeConfig", {"MaximumRetryAttempts": 0})


def test_both_alarms_email_the_alert_address(job: Template) -> None:
    alarms = job.find_resources("AWS::CloudWatch::Alarm").values()
    assert {a["Properties"]["MetricName"] for a in alarms} == {"Errors", "Invocations"}
    assert all(len(a["Properties"]["AlarmActions"]) == 1 for a in alarms)
    job.has_resource_properties(
        "AWS::SNS::Subscription", {"Protocol": "email", "Endpoint": "alerts@example.com"}
    )


def test_every_role_carries_the_boundary(job: Template) -> None:
    roles = job.find_resources("AWS::IAM::Role").values()
    assert len(roles) == 2
    assert all(BOUNDARY_POLICY in str(r["Properties"]["PermissionsBoundary"]) for r in roles)


def test_job_can_only_write_its_own_tables_and_state(job: Template) -> None:
    job.has_resource_properties(
        "AWS::IAM::Policy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Sid": "WriteTablesAndState",
                                "Resource": [
                                    "arn:aws:s3:::complaint-radar-data-111111111111-us-east-2/"
                                    "processed/complaints/*",
                                    "arn:aws:s3:::complaint-radar-data-111111111111-us-east-2/"
                                    "processed/mart_*",
                                    "arn:aws:s3:::complaint-radar-data-111111111111-us-east-2/"
                                    "state/*",
                                ],
                            }
                        )
                    ]
                )
            }
        },
    )


def test_policies_name_project_resources_only(policies) -> None:
    for statements in policies.values():
        for statement in statements:
            assert statement["Effect"] == "Allow"
            assert "*" not in as_list(statement["Resource"])


def test_deployments_cannot_grant_more_than_the_boundary(policies) -> None:
    granting = {
        "iam:CreateRole",
        "iam:PutRolePolicy",
        "iam:AttachRolePolicy",
        "iam:PutRolePermissionsBoundary",
    }
    allowed = set()
    for statement in policies[EXECUTION_POLICY]:
        iam_actions = {a for a in as_list(statement["Action"]) if a.startswith("iam:")}
        allowed |= iam_actions
        if iam_actions & granting:
            assert "iam:PermissionsBoundary" in statement["Condition"]["StringEquals"]
    assert granting <= allowed
    assert "iam:DeleteRolePermissionsBoundary" not in allowed
    assert not any(
        "*" in action or ("Policy" in action and "Role" not in action) for action in allowed
    )


def test_deployer_key_cannot_change_access_or_cost_alarms(policies) -> None:
    allowed = {a for s in policies[DEPLOYER_POLICY] for a in as_list(s["Action"])}
    assert not any(a.startswith("iam:") or a.endswith("*") for a in allowed)
    assert {a for a in allowed if a.startswith("budgets:")} == {"budgets:ViewBudget"}
    assert "s3:DeleteObject" not in allowed
