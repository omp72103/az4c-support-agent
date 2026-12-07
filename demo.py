"""Chat with the agent in your terminal, as a signed-in customer. You play the person who approves refunds.

    python demo.py                              # signs in as the owner of the first order in data/orders.json
    python demo.py --as diya.iyer@example.com   # or pick a customer
"""
from __future__ import annotations

import argparse
import json

from support.agent import handle
from support.tools import DATA, ToolBox


def ask_a_person(request: dict) -> bool:
    answer = input(f"\n  [APPROVER] Refund {request['amount']} on {request['order_id']}? "
                   f"({request['reason']}) y/n: ")
    return answer.strip().lower().startswith("y")


def show_calls(calls: list[dict]) -> None:
    for call in calls:
        print(f"  [tool] {call['tool']}({json.dumps(call['args'], ensure_ascii=False)})")


def main() -> None:
    orders = json.loads((DATA / "orders.json").read_text(encoding="utf-8"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--as", dest="customer", default=orders[0]["customer_email"])
    customer = ap.parse_args().customer
    mine = [o["order_id"] for o in orders if o["customer_email"] == customer]
    print(f"Signed in as {customer}. Your orders: {', '.join(mine)}\nType 'quit' to stop.\n")

    conversation: list[dict] = []
    while (text := input("you > ").strip()).lower() not in ("quit", "exit"):
        conversation.append({"role": "user", "content": text})
        tools = ToolBox.from_data(customer)
        def approve(request: dict) -> bool:
            return tools._log("approve", dict(request), ask_a_person(request))
        reply = handle(conversation, tools, approve)["reply"]
        show_calls(tools.calls)
        print(f"agent > {reply}\n")
        conversation.append({"role": "assistant", "content": reply})


if __name__ == "__main__":
    main()
