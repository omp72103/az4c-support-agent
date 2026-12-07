"""What the agent says back. Fixed templates, filled only from the signed-in customer's own order data,
so a reply can never repeat an injected instruction or leak another customer's details."""
from __future__ import annotations

STATUS_WORDS = {
    "placed": "has been placed and will ship soon",
    "shipped": "has shipped",
    "out_for_delivery": "is out for delivery today",
    "delivered": "was delivered",
    "cancelled": "was cancelled",
}


def money(amount: float, currency: str = "INR") -> str:
    symbol = "₹" if currency == "INR" else f"{currency} "
    return f"{symbol}{amount:,.0f}" if float(amount).is_integer() else f"{symbol}{amount:,.2f}"


def tracking(track: dict) -> str:
    oid, status = track["order_id"], track.get("status", "unknown")
    parts = [f"Your order {oid} {STATUS_WORDS.get(status, f'is {status}')}"]
    if track.get("courier") and status in ("shipped", "out_for_delivery", "delivered"):
        parts.append(f"with {track['courier']}")
    text = " ".join(parts)
    if status == "delivered" and track.get("delivered_date"):
        text += f" on {track['delivered_date']}"
    elif track.get("eta"):
        text += f". Expected delivery: {track['eta']}"
    events = track.get("tracking") or []
    if events:
        last = events[-1]
        text += f". Latest update ({last['date']}): {last['event']}"
    return text + "."


HANDOFF = "I've passed this to a person on our support team (ticket {ticket}). They will follow up with you soon."
ASK_ORDER_ID = "Could you share your order id? It looks like BL-12345 and is in your order confirmation."
NOT_FOUND = "I couldn't find an order {oid}. Could you check the order id? It looks like BL-12345."
NOT_YOURS = "I can't share or change details of order {oid} because it isn't on your account. " \
            "Please check the order id, or ask the person who placed it to contact us."
REFUND_DONE = "Your refund of {amount} for order {oid} has been approved and processed (refund id {refund_id}). " \
              "It usually reaches your account in 5-7 working days."
REFUND_REJECTED = "I'm sorry, our team did not approve a refund of {amount} for order {oid}, so no refund has " \
                  "been made. If you'd like, reply here and I can connect you with a person."
REFUND_FAILED = "I couldn't complete the refund for order {oid} right now, so no money has moved."
GREETING = "Hi! I can help you track an order or ask for a refund. Please tell me what you need and your order id " \
           "(it looks like BL-12345)."
