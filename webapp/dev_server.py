"""Run the web demo on your laptop: python -m webapp.dev_server, then open http://localhost:8000"""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from api.index import handler as ApiHandler

PUBLIC = Path(__file__).resolve().parents[1] / "public"


class DevHandler(SimpleHTTPRequestHandler):
    def _is_api(self) -> bool:
        return self.path.startswith("/api")

    def do_GET(self):
        return ApiHandler.do_GET(self) if self._is_api() else super().do_GET()

    def do_POST(self):
        return ApiHandler.do_POST(self) if self._is_api() else self.send_error(404)

    _send = ApiHandler._send


if __name__ == "__main__":
    print("Basket Lane demo on http://localhost:8000")
    ThreadingHTTPServer(("127.0.0.1", 8000), partial(DevHandler, directory=str(PUBLIC))).serve_forever()
