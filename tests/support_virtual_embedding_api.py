from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable


@dataclass
class VirtualEmbeddingRequest:
    path: str
    headers: dict[str, str]
    payload: dict[str, Any]


class VirtualEmbeddingAPI:
    def __init__(self, responder: Callable[[int, VirtualEmbeddingRequest], tuple[int, dict[str, Any] | str, dict[str, str] | None]] | None = None) -> None:
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._responder = responder
        self.requests: list[VirtualEmbeddingRequest] = []
        self._queued: list[tuple[int, dict[str, Any] | str, dict[str, str] | None]] = []
        self.base_url = ""

    def enqueue_json(self, body: dict[str, Any], status: int = 200, headers: dict[str, str] | None = None) -> None:
        with self._lock:
            self._queued.append((status, body, headers))

    def _next_response(self, request: VirtualEmbeddingRequest) -> tuple[int, dict[str, Any] | str, dict[str, str] | None]:
        with self._lock:
            index = len(self.requests) - 1
            if self._responder is not None:
                return self._responder(index, request)
            if self._queued:
                return self._queued.pop(0)
        inputs = request.payload.get("input", [])
        dimensions = int(request.payload.get("dimensions") or 3)
        data = []
        for item_index, _item in enumerate(inputs):
            vector = [0.0] * dimensions
            vector[item_index % dimensions] = 1.0
            data.append({"index": item_index, "embedding": vector})
        return 200, {"data": data}, {"Content-Type": "application/json"}

    def __enter__(self) -> "VirtualEmbeddingAPI":
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                payload = json.loads(raw.decode("utf-8")) if raw else {}
                request = VirtualEmbeddingRequest(
                    path=self.path,
                    headers={key: value for key, value in self.headers.items()},
                    payload=payload,
                )
                with api._lock:
                    api.requests.append(request)
                status, body, extra_headers = api._next_response(request)
                encoded = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                for key, value in (extra_headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, format: str, *args: Any) -> None:
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        host, port = self._server.server_address
        self.base_url = f"http://{host}:{port}/v1"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)
