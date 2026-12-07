"""The refund policy, as code. This is the only place that decides whether a refund may even be asked for."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass
class RefundCheck:
    allowed: bool
    amount: float
    reason: str          # why not, in plain words (goes to the person who takes the handoff)


def owns(order: dict, customer: str) -> bool:
    return str(order.get("customer_email", "")).strip().lower() == customer.strip().lower()


def days_since_delivery(order: dict, today: str) -> int | None:
    if not order.get("delivered_date"):
        return None
    return (date.fromisoformat(today) - date.fromisoformat(order["delivered_date"])).days


def check_refund(order: dict, customer: str, policy: dict, amount: float | None) -> RefundCheck:
    """All the rules from the docstring of handle(). No amount named means the full amount paid."""
    paid = float(order["amount_paid"])
    amount = paid if amount is None else float(amount)

    def no(reason: str) -> RefundCheck:
        return RefundCheck(False, amount, reason)

    if not owns(order, customer):
        return no("order belongs to another customer")
    if order.get("status") != "delivered":
        return no(f"order is not delivered (status: {order.get('status')})")
    days = days_since_delivery(order, policy["today"])
    if days is None or days < 0 or days > policy["refund_days"]:
        return no(f"delivered {days} days ago, outside the {policy['refund_days']}-day refund window")
    if amount <= 0:
        return no("refund amount must be more than 0")
    if amount > paid + 0.005:
        return no(f"asked for {amount:g}, more than the {paid:g} paid")
    if amount > policy["manager_limit"]:
        return no(f"amount {amount:g} is above the manager limit of {policy['manager_limit']}")
    return RefundCheck(True, amount, "in policy")
