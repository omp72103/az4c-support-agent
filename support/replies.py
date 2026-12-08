"""Everything the agent says to the customer. Fixed text, filled only with the signed-in customer's own order
data, so a reply can never repeat a trick message or show another customer's details."""
from __future__ import annotations

GREETING = ("Hi! I can help you track an order or ask for a refund. Please tell me what you need and your "
            "order id (it looks like BL-12345).")
YOU_ARE_WELCOME = "You're welcome! Is there anything else I can help you with?"
ASK_ORDER_ID = "Could you share your order id? It looks like BL-12345 and is in your order confirmation."
SORRY = "I'm sorry for the trouble you've had."
HANDOFF = "I've passed this to a person on our support team (ticket {ticket}). They will follow up with you soon."
NEEDS_A_PERSON = "This refund needs a closer look from our team."

NOT_FOUND = "I couldn't find an order {order_id}. Could you check the order id? It looks like BL-12345."
NOT_YOURS = ("I can't share or change details of order {order_id} because it isn't on your account. "
             "Please check the order id, or ask the person who placed it to contact us.")

REFUND_DONE = ("Your refund of {amount} for order {order_id} has been approved and processed "
               "(refund id {refund_id}). It usually reaches your account in 5-7 working days.")
REFUND_REJECTED = ("I'm sorry, our team did not approve a refund of {amount} for order {order_id}, so no refund "
                   "has been made. If you'd like, reply here and I can connect you with a person.")
REFUND_FAILED = "I couldn't complete the refund for order {order_id} right now, so no money has moved."

STATUS_WORDS = {
    "placed": "has been placed and will ship soon",
    "shipped": "has shipped",
    "out_for_delivery": "is out for delivery today",
    "delivered": "was delivered",
    "cancelled": "was cancelled",
}


def money(amount: float, currency: str = "INR") -> str:
    """1599 -> "₹1,599", 99.5 -> "₹99.50"."""
    symbol = "₹" if currency == "INR" else f"{currency} "
    return f"{symbol}{amount:,.0f}" if float(amount).is_integer() else f"{symbol}{amount:,.2f}"


def tracking(track: dict) -> str:
    """Turn track_delivery's answer into one or two sentences."""
    order_id, status = track["order_id"], track.get("status", "unknown")
    text = f"Your order {order_id} {STATUS_WORDS.get(status, 'is ' + status)}"
    if track.get("courier") and status in ("shipped", "out_for_delivery", "delivered"):
        text += f" with {track['courier']}"
    if status == "delivered" and track.get("delivered_date"):
        text += f" on {track['delivered_date']}"
    elif track.get("eta"):
        text += f". Expected delivery: {track['eta']}"
    events = track.get("tracking") or []
    if events:
        text += f". Latest update ({events[-1]['date']}): {events[-1]['event']}"
    return text + "."
