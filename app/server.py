"""Minimal Python HTTP service with /healthz and /info endpoints."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import signal
import socket
import sys
import threading
import time
from typing import Any


class ServiceState:
    """Thread-safe runtime state for the HTTP service."""

    def __init__(self, version: str | None = None) -> None:
        self.started_at: float = time.monotonic()
        self.version: str = version or os.getenv("APP_VERSION", "0.1.0")
        self.hostname: str = socket.gethostname()
        self.allow_crash_test: bool = (
            os.getenv("ALLOW_CRASH_TEST", "false").lower() == "true"
        )
        self.shutting_down: bool = False
        self._lock = threading.Lock()
        self._requests_served: int = 0

    def increment_requests(self) -> int:
        """Increment and return the total requests served."""
        with self._lock:
            self._requests_served += 1
            return self._requests_served

    def uptime_seconds(self) -> float:
        """Return process uptime in seconds."""
        return round(time.monotonic() - self.started_at, 3)

    @property
    def requests_served(self) -> int:
        with self._lock:
            return self._requests_served


def log_json(event: str, **fields: Any) -> None:
    """Write a structured JSON log line to stdout."""
    payload = {"event": event, "ts": round(time.time(), 3), **fields}
    print(json.dumps(payload), flush=True)


def make_handler(state: ServiceState) -> type[BaseHTTPRequestHandler]:
    """Create a request handler bound to the given ServiceState."""

    class RequestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]

            if path == "/healthz":
                if state.shutting_down:
                    self._send_json(
                        HTTPStatus.SERVICE_UNAVAILABLE,
                        {"status": "shutting_down"},
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "uptime_seconds": state.uptime_seconds(),
                        "version": state.version,
                    },
                )
                return

            if path in ("/", "/info"):
                count = state.increment_requests()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "service": "sre-hello-service",
                        "version": state.version,
                        "hostname": state.hostname,
                        "uptime_seconds": state.uptime_seconds(),
                        "requests_served": count,
                        "endpoints": ["/healthz", "/info"],
                    },
                )
                return

            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"error": "not_found", "path": path},
            )

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == "/debug/crash" and state.allow_crash_test:
                log_json("simulated_crash_triggered")
                self._send_json(HTTPStatus.ACCEPTED, {"status": "crashing"})
                self.wfile.flush()
                threading.Timer(0.1, os._exit, args=(1,)).start()
                return

            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"error": "not_found", "path": path},
            )

        def _send_json(self, status: HTTPStatus, body: dict[str, Any]) -> None:
            encoded = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format: str, *args: Any) -> None:
            log_json(
                "http_request",
                client=self.client_address[0],
                method=self.command,
                path=self.path,
                detail=format % args,
            )

    return RequestHandler


def create_server(
    host: str = "0.0.0.0",
    port: int = 8080,
    state: ServiceState | None = None,
) -> tuple[ThreadingHTTPServer, ServiceState]:
    """Instantiate the HTTP server and its shared state."""
    service_state = state or ServiceState()
    handler_cls = make_handler(service_state)
    server = ThreadingHTTPServer((host, port), handler_cls)
    return server, service_state


def main() -> int:
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    server, state = create_server(host=host, port=port)

    def handle_signal(signum: int, _frame: Any) -> None:
        log_json("shutdown_signal", signal=signum)
        state.shutting_down = True
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    log_json("server_started", host=host, port=port, version=state.version)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        log_json("server_stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
