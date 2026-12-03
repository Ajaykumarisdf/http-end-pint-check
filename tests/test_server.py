"""Unit tests for the Python HTTP service."""

import json
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import urllib.request

from app.server import ServiceState, create_server


class TestServer(unittest.TestCase):
    """Verify core endpoints, health checks, and shutdown behavior."""

    def setUp(self) -> None:
        self.state = ServiceState(version="test-1.0")
        self.server, _ = create_server(host="127.0.0.1", port=0, state=self.state)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def _get_json(self, path: str) -> tuple[int, dict]:
        url = f"http://127.0.0.1:{self.port}{path}"
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_healthz_returns_ok(self) -> None:
        status, body = self._get_json("/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["version"], "test-1.0")
        self.assertGreaterEqual(body["uptime_seconds"], 0)

    def test_info_returns_metadata_and_increments_counter(self) -> None:
        status1, body1 = self._get_json("/info")
        status2, body2 = self._get_json("/info")

        self.assertEqual(status1, 200)
        self.assertEqual(status2, 200)
        self.assertEqual(body1["service"], "sre-hello-service")
        self.assertEqual(body1["requests_served"], 1)
        self.assertEqual(body2["requests_served"], 2)

    def test_unknown_route_returns_404(self) -> None:
        status, body = self._get_json("/does-not-exist")
        self.assertEqual(status, 404)
        self.assertEqual(body["error"], "not_found")

    def test_healthz_returns_503_when_shutting_down(self) -> None:
        self.state.shutting_down = True
        status, body = self._get_json("/healthz")
        self.assertEqual(status, 503)
        self.assertEqual(body["status"], "shutting_down")

    def test_debug_crash_disabled_by_default(self) -> None:
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/debug/crash",
            method="POST",
        )
        with self.assertRaises(HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=2)
        self.assertEqual(ctx.exception.code, 404)

    def test_debug_crash_triggers_exit_when_enabled(self) -> None:
        self.state.allow_crash_test = True
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/debug/crash",
            method="POST",
        )
        with patch("app.server.threading.Timer") as mock_timer:
            with urllib.request.urlopen(req, timeout=2) as resp:
                self.assertEqual(resp.status, 202)
                body = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(body["status"], "crashing")
            mock_timer.assert_called_once()


if __name__ == "__main__":
    unittest.main()
