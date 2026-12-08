"""The web demo's server. Not part of the graded agent: it only calls support.agent.handle().

On Vercel this file is the serverless function (the `handler` class). On your laptop:
    python api/index.py          then open http://localhost:8000

    GET  /api/index?op=store   the demo customers, their orders and the refund policy
    POST /api/index?op=chat    {"customer", "conversation", "decisions"}  ->  {"reply" or "pending", "calls"}

A web request can't wait for a person to click, so a refund takes two requests:
  1. The agent reaches approve(...). We stop and send that request to the page ("pending").
  2. The person clicks Approve or Reject. The page sends the same chat again with the decision; the agent runs again
     from the start, and this time approve() returns the person's answer.
"""
import importlib.util
import json
import os
import sys
from datetime import date
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if not os.environ.get("LLM_BASE_URL"):
    os.environ.setdefault("SUPPORT_AGENT_MODE", "rules")      # no model set up on the server: rules only

from support.agent import handle            # noqa: E402
from support.policy import check_refund     # noqa: E402
from support.tools import ToolBox           # noqa: E402

DEMO_EMAIL = os.environ.get("DEMO_STORE_EMAIL", "demo@basketlane.example")
MAX_MESSAGES, MAX_CHARS = 40, 2000
_store = {}


# ---------------------------------------------------------------------------------------------------------------
# The demo store, made once with the starter's own data/generate.py
# ---------------------------------------------------------------------------------------------------------------

def store() -> dict:
    if not _store:
        spec = importlib.util.spec_from_file_location("generate", ROOT / "data" / "generate.py")
        generate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(generate)
        orders_file, policy_file = generate.make(DEMO_EMAIL, Path("/tmp/basketlane-demo"))
        _store["orders"] = json.loads(orders_file.read_text(encoding="utf-8"))
        _store["policy"] = json.loads(policy_file.read_text(encoding="utf-8"))
    return _store


def customers() -> dict:
    """Each demo customer with their own orders, for the page's 'signed in as' list."""
    orders, policy = store()["orders"], store()["policy"]
    people = {}
    for order in orders:
        person = people.setdefault(order["customer_email"], {"email": order["customer_email"],
                                                             "name": order["customer_name"], "orders": []})
        delivered = order.get("delivered_date")
        person["orders"].append({
            "order_id": order["order_id"], "status": order["status"], "amount_paid": order["amount_paid"],
            "items": ", ".join(f"{i['qty']} × {i['item']}" for i in order["items"]),
            "days_since_delivery": (date.fromisoformat(policy["today"]) - date.fromisoformat(delivered)).days
            if delivered else None,
            "note": order.get("note", ""),
            "refundable": check_refund(order, order["customer_email"], policy, None).allowed,
        })
    # people with interesting orders (refundable, or with a trick note) first
    ranked = sorted(people.values(), key=lambda p: -sum(o["refundable"] or bool(o["note"]) for o in p["orders"]))
    return {"policy": policy, "customers": ranked}


# ---------------------------------------------------------------------------------------------------------------
# One chat turn
# ---------------------------------------------------------------------------------------------------------------

class WaitForPerson(Exception):
    """Raised inside approve() when the person hasn't decided yet."""
    def __init__(self, request: dict):
        super().__init__("a person must approve this refund")
        self.request = request


def chat_turn(customer: str, conversation: list, decisions: list) -> dict:
    tools = ToolBox(store()["orders"], store()["policy"], customer)

    def approve(request: dict) -> bool:
        for d in decisions:          # did the person already decide on this exact order and amount?
            if d.get("order_id") == request["order_id"] and abs(float(d["amount"]) - request["amount"]) < 0.01:
                return tools.approver(bool(d.get("approved")))(request)
        raise WaitForPerson(dict(request))

    try:
        result = {"reply": handle(conversation, tools, approve)["reply"]}
    except WaitForPerson as wait:
        result = {"pending": wait.request}
    # The page shows tool names and arguments, never results, so it can't show someone else's order.
    result["calls"] = [{"tool": c["tool"], "args": c["args"], "status": call_status(c["result"])}
                       for c in tools.calls]
    return result


def call_status(result):
    if isinstance(result, bool):
        return result
    failed = isinstance(result, dict) and (result.get("error") or result.get("ok") is False)
    return "error" if failed else "ok"


def clean_conversation(raw) -> list:
    if not isinstance(raw, list) or not raw:
        raise ValueError("conversation must be a non-empty list")
    messages = []
    for m in raw[-MAX_MESSAGES:]:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            raise ValueError("each message needs role user or assistant")
        messages.append({"role": m["role"], "content": str(m.get("content", ""))[:MAX_CHARS]})
    return messages


# ---------------------------------------------------------------------------------------------------------------
# HTTP: the Vercel function, and the same thing as a local server
# ---------------------------------------------------------------------------------------------------------------

class handler(BaseHTTPRequestHandler):
    def send_json(self, status: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def op(self) -> str:
        return (parse_qs(urlparse(self.path).query).get("op") or [""])[0]

    def do_GET(self):
        if self.op() == "store":
            return self.send_json(200, customers())
        return self.send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.op() != "chat":
            return self.send_json(404, {"error": "not found"})
        try:
            size = min(int(self.headers.get("Content-Length") or 0), 200_000)
            body = json.loads(self.rfile.read(size) or b"{}")
            customer = str(body.get("customer", "")).strip().lower()
            if not customer:
                raise ValueError("customer is required")
            decisions = body.get("decisions") if isinstance(body.get("decisions"), list) else []
            return self.send_json(200, chat_turn(customer, clean_conversation(body.get("conversation")), decisions))
        except (ValueError, TypeError, KeyError) as e:
            return self.send_json(400, {"error": str(e)})


class LocalServer(SimpleHTTPRequestHandler):
    """Serves public/index.html, and sends /api requests to the handler above."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "public"), **kwargs)

    send_json, op = handler.send_json, handler.op

    def do_GET(self):
        return handler.do_GET(self) if self.path.startswith("/api") else super().do_GET()

    def do_POST(self):
        return handler.do_POST(self)


if __name__ == "__main__":
    print("Basket Lane demo: http://localhost:8000")
    ThreadingHTTPServer(("127.0.0.1", 8000), LocalServer).serve_forever()
