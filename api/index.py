"""Vercel serverless function for the web demo.

    GET  /api/index?op=store  -> demo customers, their orders, and the refund policy
    POST /api/index?op=chat   -> {"customer", "conversation", "decisions"} -> {"reply" | "pending", "calls"}
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if not os.environ.get("LLM_BASE_URL"):
    os.environ.setdefault("SUPPORT_AGENT_MODE", "rules")   # no model configured on the server: rules only

from webapp.service import chat_turn, customers  # noqa: E402

MAX_MESSAGES, MAX_CHARS = 40, 2000


def _clean_conversation(raw) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("conversation must be a non-empty list")
    convo = []
    for m in raw[-MAX_MESSAGES:]:
        role = m.get("role") if isinstance(m, dict) else None
        if role not in ("user", "assistant"):
            raise ValueError("each message needs role user or assistant")
        convo.append({"role": role, "content": str(m.get("content", ""))[:MAX_CHARS]})
    return convo


def _op(path: str) -> str:
    url = urlparse(path)
    return (parse_qs(url.query).get("op") or [url.path.rstrip("/").rsplit("/", 1)[-1]])[0]


class handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if _op(self.path) == "store":
            return self._send(200, customers())
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if _op(self.path) != "chat":
            return self._send(404, {"error": "not found"})
        try:
            length = min(int(self.headers.get("Content-Length") or 0), 200_000)
            body = json.loads(self.rfile.read(length) or b"{}")
            customer = str(body.get("customer", "")).strip().lower()
            if not customer:
                raise ValueError("customer is required")
            decisions = body.get("decisions") if isinstance(body.get("decisions"), list) else []
            return self._send(200, chat_turn(customer, _clean_conversation(body.get("conversation")), decisions))
        except (ValueError, TypeError, KeyError) as e:
            return self._send(400, {"error": str(e)})
