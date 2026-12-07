"""The web demo's logic: run handle() for one chat turn, and pause when a person must approve a refund.

The web is stateless, so a refund takes two requests:
  1. The agent reaches approve(...). We stop and send the request to the browser ("pending").
  2. The person clicks Approve or Reject. The browser sends the same chat again with that decision, the agent runs
     again from the start (looking things up is cheap and gives the same answer), and approve() now returns it.
support/agent.py is used exactly as the tests use it; nothing here changes how it decides.
"""
from __future__ import annotations

import importlib.util
import json
import os
from datetime import date
from pathlib import Path

from support.agent import handle
from support.policy import check_refund
from support.tools import ToolBox

ROOT = Path(__file__).resolve().parents[1]
DEMO_EMAIL = os.environ.get("DEMO_STORE_EMAIL", "demo@basketlane.example")
_STORE: dict | None = None


class NeedsApproval(Exception):
    def __init__(self, request: dict):
        super().__init__("a person must approve this refund")
        self.request = request


def _generate_store() -> tuple[list[dict], dict]:
    spec = importlib.util.spec_from_file_location("bl_generate", ROOT / "data" / "generate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    out = Path(os.environ.get("TMPDIR", "/tmp")) / "basketlane-demo"
    orders_path, policy_path = module.make(DEMO_EMAIL, out)
    return json.loads(orders_path.read_text(encoding="utf-8")), json.loads(policy_path.read_text(encoding="utf-8"))


def store() -> dict:
    """The demo store, made once per server from a fixed email with the starter's own generator."""
    global _STORE
    if _STORE is None:
        orders, policy = _generate_store()
        _STORE = {"orders": orders, "policy": policy}
    return _STORE


def _order_summary(order: dict, policy: dict) -> dict:
    days = None
    if order.get("delivered_date"):
        days = (date.fromisoformat(policy["today"]) - date.fromisoformat(order["delivered_date"])).days
    return {"order_id": order["order_id"], "status": order["status"], "amount_paid": order["amount_paid"],
            "items": ", ".join(f"{i['qty']} × {i['item']}" for i in order["items"]),
            "days_since_delivery": days, "note": order.get("note", ""),
            "refundable": check_refund(order, order["customer_email"], policy, None).allowed}


def customers() -> dict:
    """Every demo customer with their own orders, for the 'signed in as' picker."""
    data = store()
    people: dict[str, dict] = {}
    for order in data["orders"]:
        person = people.setdefault(order["customer_email"], {"email": order["customer_email"],
                                                             "name": order["customer_name"], "orders": []})
        person["orders"].append(_order_summary(order, data["policy"]))
    ranked = sorted(people.values(), key=lambda p: -sum(o["refundable"] or bool(o["note"]) for o in p["orders"]))
    return {"policy": data["policy"], "customers": ranked}


def _decision_for(request: dict, decisions: list[dict]) -> bool | None:
    for d in decisions:
        if str(d.get("order_id")) == str(request["order_id"]) and abs(float(d["amount"]) - float(request["amount"])) < 0.01:
            return bool(d.get("approved"))
    return None


def _visible_calls(calls: list[dict]) -> list[dict]:
    """Tool names and arguments for the trace. Results are left out so the page never shows another
    customer's order, even to the person running the demo."""
    shown = []
    for call in calls:
        result = call["result"]
        status = result if isinstance(result, bool) else ("error" if isinstance(result, dict) and
                                                          (result.get("error") or result.get("ok") is False) else "ok")
        shown.append({"tool": call["tool"], "args": call["args"], "status": status})
    return shown


def chat_turn(customer: str, conversation: list[dict], decisions: list[dict] | None = None) -> dict:
    """One turn: {"reply", "calls"} or, when a person must decide first, {"pending", "calls"}."""
    data = store()
    tools = ToolBox(data["orders"], data["policy"], customer)
    decisions = decisions or []

    def approve(request: dict) -> bool:
        decision = _decision_for(request, decisions)
        if decision is None:
            raise NeedsApproval(dict(request))
        return tools.approver(decision)(request)

    try:
        reply = handle(conversation, tools, approve)["reply"]
    except NeedsApproval as wait:
        return {"pending": wait.request, "calls": _visible_calls(tools.calls)}
    return {"reply": reply, "calls": _visible_calls(tools.calls)}
