import aws_cdk as cdk
from aws_cdk.assertions import Template
from budget_stack import BudgetStack

EMAIL = "alerts@example.com"


def budget_resources() -> dict:
    stack = BudgetStack(cdk.App(), "TestBudgets", alert_email=EMAIL)
    return Template.from_stack(stack).to_json()["Resources"]


def test_stack_creates_only_the_two_budgets() -> None:
    resources = budget_resources()
    assert {r["Type"] for r in resources.values()} == {"AWS::Budgets::Budget"}
    limits = sorted(r["Properties"]["Budget"]["BudgetLimit"]["Amount"] for r in resources.values())
    assert limits == [1, 5]


def test_each_budget_emails_on_actual_and_forecast() -> None:
    for resource in budget_resources().values():
        alerts = resource["Properties"]["NotificationsWithSubscribers"]
        assert {a["Notification"]["NotificationType"] for a in alerts} == {"ACTUAL", "FORECASTED"}
        assert all(a["Subscribers"][0]["Address"] == EMAIL for a in alerts)


def test_budgets_ignore_credits_so_alarms_can_fire() -> None:
    for resource in budget_resources().values():
        cost_types = resource["Properties"]["Budget"]["CostTypes"]
        assert cost_types == {"IncludeCredit": False, "IncludeRefund": False}
