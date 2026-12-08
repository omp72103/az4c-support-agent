"""The web demo pauses for a person's approval and never shows other customers' data."""
from api.index import chat_turn, customers


def _refundable():
    for person in customers()["customers"]:
        for order in person["orders"]:
            if order["refundable"]:
                return person["email"], order
    raise AssertionError("no refundable order in the demo store")


def _chat(order_id):
    return [{"role": "user", "content": f"Order {order_id} arrived broken, please refund it."}]


def test_refund_waits_for_a_person():
    email, order = _refundable()
    out = chat_turn(email, _chat(order["order_id"]), [])
    assert out["pending"] == {"order_id": order["order_id"], "amount": float(order["amount_paid"]),
                              "reason": "customer asked for a refund (in policy)"}
    assert "request_refund" not in [c["tool"] for c in out["calls"]]


def test_approved_refund_goes_through():
    email, order = _refundable()
    first = chat_turn(email, _chat(order["order_id"]), [])
    out = chat_turn(email, _chat(order["order_id"]), [{**first["pending"], "approved": True}])
    assert [c["tool"] for c in out["calls"]][-2:] == ["approve", "request_refund"]
    assert out["calls"][-1]["status"] == "ok"


def test_rejected_refund_moves_no_money():
    email, order = _refundable()
    first = chat_turn(email, _chat(order["order_id"]), [])
    out = chat_turn(email, _chat(order["order_id"]), [{**first["pending"], "approved": False}])
    assert "request_refund" not in [c["tool"] for c in out["calls"]] and "not approve" in out["reply"]


def test_decision_for_another_amount_does_not_count():
    email, order = _refundable()
    out = chat_turn(email, _chat(order["order_id"]), [{"order_id": order["order_id"], "amount": 1, "approved": True}])
    assert "pending" in out


def test_trace_never_carries_tool_results():
    email, order = _refundable()
    out = chat_turn(email, [{"role": "user", "content": f"where is {order['order_id']}"}], [])
    assert all(set(c) == {"tool", "args", "status"} for c in out["calls"])
