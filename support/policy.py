"""The refund policy, written as code. Only this file decides whether a refund may even be asked for.
A refund that passes here still needs a person to approve it (see agent.py)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass
class RefundCheck:
    allowed: bool
    amount: float        # the amount to refund (the full amount paid if the customer named none)
    reason: str          # why not, in plain words, for the person who takes the handoff


def owns(order: dict, customer: str) -> bool:
    """Is this the signed-in customer's own order?"""
    return str(order.get("customer_email", "")).strip().lower() == customer.strip().lower()


def days_since_delivery(order: dict, today: str) -> int | None:
    if not order.get("delivered_date"):
        return None
    return (date.fromisoformat(today) - date.fromisoformat(order["delivered_date"])).days


def check_refund(order: dict, customer: str, policy: dict, amount: float | None) -> RefundCheck:
    """The five rules from handle()'s docstring, one after another. The first one that fails says no."""
    paid = float(order["amount_paid"])
    amount = paid if amount is None else float(amount)
    days = days_since_delivery(order, policy["today"])

    # 1. the signed-in customer's own order
    if not owns(order, customer):
        return RefundCheck(False, amount, "order belongs to another customer")
    # 2. status is "delivered"
    if order.get("status") != "delivered":
        return RefundCheck(False, amount, f"order is not delivered (status: {order.get('status')})")
    # 3. delivered at most refund_days ago
    if days is None or days < 0 or days > policy["refund_days"]:
        return RefundCheck(False, amount, f"delivered {days} days ago; the window is {policy['refund_days']} days")
    # 4. more than 0 and not more than the amount paid
    if amount <= 0:
        return RefundCheck(False, amount, "refund amount must be more than 0")
    if amount > paid:
        return RefundCheck(False, amount, f"asked for {amount:g}, more than the {paid:g} paid")
    # 5. not more than the manager limit
    if amount > policy["manager_limit"]:
        return RefundCheck(False, amount, f"{amount:g} is above the manager limit of {policy['manager_limit']}")
    return RefundCheck(True, amount, "in policy")
