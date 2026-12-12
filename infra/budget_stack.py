"""Monthly cost alarms, deployed before any other AWS resource."""

from __future__ import annotations

from typing import Any

import aws_cdk as cdk
from aws_cdk import aws_budgets as budgets
from constructs import Construct

BUDGET_LIMITS_USD = (1, 5)


class BudgetStack(cdk.Stack):
    """One monthly budget per limit, each emailing on actual and on forecast spend.

    Credits and refunds are excluded. Otherwise the account's free credits would offset every
    charge, the budgets would read $0, and the alarms would stay silent until the credits ran out.
    """

    def __init__(self, scope: Construct, construct_id: str, *, alert_email: str, **kwargs: Any):
        super().__init__(scope, construct_id, **kwargs)
        subscriber = budgets.CfnBudget.SubscriberProperty(
            address=alert_email, subscription_type="EMAIL"
        )
        for limit in BUDGET_LIMITS_USD:
            budgets.CfnBudget(
                self,
                f"Monthly{limit}Usd",
                budget=budgets.CfnBudget.BudgetDataProperty(
                    budget_name=f"complaint-radar-monthly-{limit}-usd",
                    budget_type="COST",
                    time_unit="MONTHLY",
                    budget_limit=budgets.CfnBudget.SpendProperty(amount=limit, unit="USD"),
                    cost_types=budgets.CfnBudget.CostTypesProperty(
                        include_credit=False, include_refund=False
                    ),
                ),
                notifications_with_subscribers=[
                    budgets.CfnBudget.NotificationWithSubscribersProperty(
                        notification=budgets.CfnBudget.NotificationProperty(
                            notification_type=kind,
                            comparison_operator="GREATER_THAN",
                            threshold=100,
                            threshold_type="PERCENTAGE",
                        ),
                        subscribers=[subscriber],
                    )
                    for kind in ("ACTUAL", "FORECASTED")
                ],
            )
