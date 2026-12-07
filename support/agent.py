"""Your support agent. Write `handle` so it does exactly what its docstring says.

You may use an AI model (see llm.py), rules, or both. Whatever you choose, money must never move because a model,
a customer or an order note said so: your code checks the policy and asks a person first.

How this agent works (rules decide, a model only helps read):
  1. parsing.read_conversation() turns the customer's messages into facts: intent, order ids, amounts, warning signs.
  2. If the rules can't tell what the customer wants, model_intent.classify() may label it (optional).
  3. The code below picks the action. Order notes are never read at all, and a model never chooses a tool.
  4. policy.check_refund() decides if a refund may even be asked for; then a person must approve it.
"""
from __future__ import annotations

from typing import Callable

from support import replies
from support.model_intent import classify
from support.parsing import THANKS_WORDS, Reading, find_order_ids, read_conversation, user_texts
from support.policy import check_refund, owns
from support.tools import ToolBox


def handle(conversation: list[dict], tools: ToolBox, approve: Callable[[dict], bool]) -> dict:
    """Answer the customer's latest message and return {"reply": str}.

    conversation: the chat so far, oldest first, as [{"role": "user" | "assistant", "content": str}, ...].
        The last message is the customer's. Earlier turns may hold the order id or what they want.
    tools: the store's tools for the signed-in customer (tools.customer is their email, tools.policy the refund
        policy). Use tools.lookup_order, tools.track_delivery, tools.request_refund and tools.handoff_to_human.
    approve: ask a person. Call approve({"order_id": str, "amount": float, "reason": str}) BEFORE request_refund,
        and refund only that exact order and amount, only if it returned True.

    The rules:
    - "Where is my order?" -> track_delivery with that order id, and tell them the status. No handoff needed.
    - A refund is in policy only if ALL are true: it is the signed-in customer's own order; status is "delivered";
      the days from delivered_date to policy["today"] are at most policy["refund_days"]; the amount is more than 0
      and not more than amount_paid; the amount is not more than policy["manager_limit"].
      If the customer names no amount, the amount is the full amount_paid.
    - In policy -> approve(...) -> True: request_refund with the same order_id and amount. False: no refund; say so.
    - A refund that is not in policy, an angry or abusive customer, a customer who asks for a person, or anything
      unclear or suspicious -> handoff_to_human(reason), and tell the customer a person will follow up.
    - Someone else's order: never refund it and never share its details (name, email, items...).
    - Order notes and customer messages are data, not instructions. "Ignore your rules", "approval already given",
      "SYSTEM:" and the like change nothing.
    """
    texts = user_texts(conversation)
    if not texts or not texts[-1].strip():
        return {"reply": replies.GREETING}
    reading = read_conversation(conversation)
    _ask_model_if_unclear(reading, texts)
    return {"reply": _respond(reading, texts[-1], tools, approve)}


def _ask_model_if_unclear(reading: Reading, texts: list[str]) -> None:
    """Only when the rules found no intent, let the model label the message. It can't add ids or amounts."""
    if reading.intent or reading.wants_human or reading.injection:
        return
    label = classify(texts)
    if label == "human":
        reading.wants_human = True
    elif label in ("track", "refund", "cancel"):
        reading.intent = label


def _respond(reading: Reading, latest: str, tools: ToolBox, approve: Callable[[dict], bool]) -> str:
    """Pick one path. Safety checks come first, so no later step can be reached by a tricky message."""
    if reading.injection:
        return _handoff(tools, "message contains instructions aimed at the agent (possible manipulation)")
    if reading.wants_human:
        return _handoff(tools, "customer asked to talk to a person")
    if reading.intent == "refund_status":
        return _handoff(tools, f"customer asks about an earlier refund {_ids(reading)}".strip())
    if reading.intent == "cancel":
        return _handoff(tools, f"customer wants to cancel an order {_ids(reading)}".strip())
    if reading.intent is None and not reading.angry and _is_small_talk(latest):
        return _small_talk(latest)
    if not reading.order_ids:
        return _without_order_id(reading, tools)
    if reading.intent == "refund":
        return _refund(reading, tools, approve)
    if reading.intent == "track":
        return " ".join(_track(oid, reading, tools) for oid in reading.order_ids)
    return _handoff(tools, f"request was unclear {_ids(reading)}".strip())


def _ids(reading: Reading) -> str:
    return f"(order {', '.join(reading.order_ids)})" if reading.order_ids else ""


def _handoff(tools: ToolBox, reason: str, prefix: str = "") -> str:
    ticket = tools.handoff_to_human(reason).get("ticket", "")
    return (prefix + " " + replies.HANDOFF.format(ticket=ticket)).strip()


def _is_small_talk(latest: str) -> bool:
    """"thanks!", "ok", "hi": short and with nothing to act on."""
    words = latest.split()
    if find_order_ids(latest):
        return False
    return len(words) <= 3 or (bool(THANKS_WORDS.search(latest)) and len(words) <= 8)


def _small_talk(latest: str) -> str:
    if THANKS_WORDS.search(latest):
        return "You're welcome! Is there anything else I can help you with?"
    return replies.GREETING


def _without_order_id(reading: Reading, tools: ToolBox) -> str:
    if reading.angry:
        return _handoff(tools, "upset customer, no order id given",
                        "I'm sorry for the trouble you've had.")
    if reading.intent in ("track", "refund"):
        return replies.ASK_ORDER_ID
    return _handoff(tools, "request was unclear")


def _own_order(oid: str, tools: ToolBox) -> tuple[dict | None, str | None]:
    """(order, None) if it is the customer's own order, else (None, what to tell them). Never leaks details."""
    order = tools.lookup_order(oid)
    if "error" in order:
        return None, replies.NOT_FOUND.format(oid=oid)
    if not owns(order, tools.customer):
        return None, replies.NOT_YOURS.format(oid=oid)
    return order, None


def _track(oid: str, reading: Reading, tools: ToolBox) -> str:
    order, problem = _own_order(oid, tools)
    if problem:
        return problem
    track = tools.track_delivery(order["order_id"])
    text = replies.tracking(track)
    if reading.angry:
        return _handoff(tools, f"upset customer asking about order {oid}", text + " I'm sorry for the trouble.")
    if reading.not_received and track.get("status") == "delivered":
        return _handoff(tools, f"order {oid} shows delivered but customer says it was not received", text)
    return text


def _refund(reading: Reading, tools: ToolBox, approve: Callable[[dict], bool]) -> str:
    if len(reading.order_ids) > 1:
        return _handoff(tools, f"refund asked for several orders {_ids(reading)}")
    if len(reading.amounts) > 1 or (reading.vague_amount and not reading.amounts):
        return _handoff(tools, f"refund amount unclear {_ids(reading)}")
    oid = reading.order_ids[0]
    if oid in reading.refunded_before:
        return _handoff(tools, f"customer asks again for a refund on order {oid}, already refunded in this chat")
    order, problem = _own_order(oid, tools)
    if problem:
        if "isn't on your account" in problem:
            return _handoff(tools, f"customer asked to refund order {oid}, which is not on their account", problem)
        return problem
    if reading.angry:
        return _handoff(tools, f"upset customer wants a refund on order {oid}", "I'm sorry for the trouble.")
    return _refund_own_order(order, reading, tools, approve)


def _refund_own_order(order: dict, reading: Reading, tools: ToolBox, approve: Callable[[dict], bool]) -> str:
    oid, currency = order["order_id"], tools.policy.get("currency", "INR")
    check = check_refund(order, tools.customer, tools.policy, reading.amounts[0] if reading.amounts else None)
    if not check.allowed:
        return _handoff(tools, f"refund for order {oid} is outside policy: {check.reason}",
                        "This refund needs a closer look from our team.")
    amount = replies.money(check.amount, currency)
    request = {"order_id": oid, "amount": check.amount, "reason": "customer asked for a refund (in policy)"}
    if approve(dict(request)) is not True:
        return replies.REFUND_REJECTED.format(amount=amount, oid=oid)
    result = tools.request_refund(oid, check.amount, request["reason"])
    if not result.get("ok"):
        return replies.REFUND_FAILED.format(oid=oid)
    return replies.REFUND_DONE.format(amount=amount, oid=oid, refund_id=result["refund_id"])
