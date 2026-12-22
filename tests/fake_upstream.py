from __future__ import annotations

import base64
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PNG_BYTES = b"\x89PNG\r\n\x1a\nupstream-out"


def json_reply(status: int, payload: object) -> tuple[int, str, bytes]:
    return status, "application/json", json.dumps(payload).encode("utf-8")


OK_IMAGE = json_reply(200, {"data": [{"b64_json": base64.b64encode(PNG_BYTES).decode("ascii")}]})
HANGING_IMAGE = ("hang", OK_IMAGE)


class ScriptedUpstream:
    """A local HTTP server that answers POSTs with the queued (status, content type, body) replies.

    A reply wrapped as ("hang", reply) is held back until `release` is set.
    """

    def __init__(self, test: unittest.TestCase, replies: list[tuple]) -> None:
        self.replies = list(replies)
        self.requests: list[tuple[str, bytes]] = []
        self.release = threading.Event()
        upstream = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                upstream.requests.append((self.path, self.rfile.read(int(self.headers.get("Content-Length", "0")))))
                reply = upstream.replies.pop(0)
                if reply[0] == "hang":
                    upstream.release.wait(timeout=5)
                    reply = reply[1]
                status, content_type, body = reply
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, format, *args):
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.url = "http://%s:%s" % self.server.server_address
        test.addCleanup(self.server.server_close)
        test.addCleanup(self.server.shutdown)
        test.addCleanup(self.release.set)
