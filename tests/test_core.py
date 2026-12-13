"""Tests for backend selection, safeguards, and UI contract without live Google calls."""
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app as chalk


class BackendSelectionTests(unittest.TestCase):
    def setUp(self):
        demo = patch.object(chalk, "demo_seconds_remaining", return_value=3600)
        demo.start()
        self.addCleanup(demo.stop)

    def test_developer_only_auto_selects_developer(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-dev-key"}, clear=True), patch.object(chalk, "has_adc", return_value=False):
            with TestClient(chalk.app) as client:
                cfg = client.get("/api/config").json()
                self.assertTrue(cfg["voice_configured"])
                self.assertEqual(cfg["backend"], "developer")
                self.assertEqual(cfg["status"], "ready")
                self.assertEqual(cfg["model"], "gemini-3.8-live")

    def test_vertex_only_auto_selects_vertex(self):
        env = {"GOOGLE_CLOUD_PROJECT": "proj-1", "GOOGLE_CLOUD_LOCATION": "asia-south1"}
        with patch.dict(os.environ, env, clear=True), patch.object(chalk, "has_adc", return_value=True):
            with TestClient(chalk.app) as client:
                cfg = client.get("/api/config").json()
                self.assertTrue(cfg["voice_configured"])
                self.assertEqual(cfg["backend"], "vertex")
                self.assertEqual(cfg["status"], "ready")

    def test_both_credentials_without_explicit_choice_is_ambiguous(self):
        env = {
            "GEMINI_API_KEY": "test-dev-key",
            "GOOGLE_CLOUD_PROJECT": "proj-1",
            "GOOGLE_CLOUD_LOCATION": "asia-south1",
        }
        with patch.dict(os.environ, env, clear=True), patch.object(chalk, "has_adc", return_value=True):
            with TestClient(chalk.app) as client:
                cfg = client.get("/api/config").json()
                self.assertFalse(cfg["voice_configured"])
                self.assertIsNone(cfg["backend"])
                self.assertEqual(cfg["status"], "ambiguous")
                self.assertIn("GEMINI_BACKEND", cfg["message"])
                with client.websocket_connect("/ws/voice") as ws:
                    ws.send_json({})
                    err = ws.receive_json()
                    self.assertEqual(err["type"], "error")
                    self.assertIn("GEMINI_BACKEND", err["message"])

    def test_both_credentials_with_explicit_choice(self):
        env = {
            "GEMINI_API_KEY": "test-dev-key",
            "GOOGLE_CLOUD_PROJECT": "proj-1",
            "GOOGLE_CLOUD_LOCATION": "asia-south1",
        }
        with patch.object(chalk, "has_adc", return_value=True):
            with patch.dict(os.environ, {**env, "GEMINI_BACKEND": "developer"}, clear=True):
                res = chalk.resolve_backend()
                self.assertEqual(res.status, "ready")
                self.assertEqual(res.backend, "developer")
                self.assertEqual(res.api_key, "test-dev-key")

            with patch.dict(os.environ, {**env, "GEMINI_BACKEND": "vertex"}, clear=True):
                res = chalk.resolve_backend()
                self.assertEqual(res.status, "ready")
                self.assertEqual(res.backend, "vertex")
                self.assertEqual(res.project, "proj-1")
                self.assertEqual(res.location, "asia-south1")

    def test_neither_configured_returns_setup_instructions(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(chalk, "has_adc", return_value=False):
            with TestClient(chalk.app) as client:
                cfg = client.get("/api/config").json()
                self.assertFalse(cfg["voice_configured"])
                self.assertEqual(cfg["status"], "unconfigured")
                with client.websocket_connect("/ws/voice") as ws:
                    ws.send_json({})
                    self.assertEqual(ws.receive_json()["type"], "error")

    def test_unknown_backend_is_rejected(self):
        with patch.dict(os.environ, {"GEMINI_BACKEND": "unknown-backend", "GEMINI_API_KEY": "k"}, clear=True):
            res = chalk.resolve_backend()
            self.assertEqual(res.status, "invalid_backend")
            self.assertIsNone(res.backend)
            self.assertIn("Unsupported GEMINI_BACKEND", res.message)

    def test_explicit_backend_missing_credentials_does_not_fallback(self):
        # Explicit developer with only vertex creds -> error, no fallback
        with patch.dict(os.environ, {"GEMINI_BACKEND": "developer", "GOOGLE_CLOUD_PROJECT": "p", "GOOGLE_CLOUD_LOCATION": "asia-south1"}, clear=True), patch.object(chalk, "has_adc", return_value=True):
            res = chalk.resolve_backend()
            self.assertEqual(res.status, "unconfigured")
            self.assertIsNone(res.backend)

        # Explicit vertex with only dev key -> error, no fallback
        with patch.dict(os.environ, {"GEMINI_BACKEND": "vertex", "GEMINI_API_KEY": "k"}, clear=True), patch.object(chalk, "has_adc", return_value=False):
            res = chalk.resolve_backend()
            self.assertEqual(res.status, "unconfigured")
            self.assertIsNone(res.backend)

        # Explicit vertex missing location -> error
        with patch.dict(os.environ, {"GEMINI_BACKEND": "vertex", "GOOGLE_CLOUD_PROJECT": "p"}, clear=True), patch.object(chalk, "has_adc", return_value=True):
            res = chalk.resolve_backend()
            self.assertEqual(res.status, "unconfigured")
            self.assertIsNone(res.backend)

    def test_safeguards_origin(self):
        from starlette.websockets import WebSocketDisconnect

        with TestClient(chalk.app) as client:
            self.assertEqual(client.get("/healthz").json(), {"ok": True})
            with self.assertRaises(WebSocketDisconnect) as ctx:
                with client.websocket_connect("/ws/voice", headers={"Origin": "https://evil.example"}) as ws:
                    ws.receive_json()
            self.assertEqual(ctx.exception.code, 1008)

    def test_cloud_run_voice_config_needs_no_quota_storage(self):
        env = {"K_SERVICE": "chalk-monitor", "GEMINI_API_KEY": "synthetic-test-only"}
        with patch.dict(os.environ, env, clear=True), TestClient(chalk.app) as client:
            config = client.get("/api/config").json()
            self.assertEqual(config["status"], "ready")
            self.assertTrue(config["voice_configured"])
            self.assertEqual(config["voice_session_cap"], 25)

    def test_ui_contract_single_screen_and_mic_denied_typing(self):
        root = Path(__file__).resolve().parent.parent
        html = (root / "static" / "index.html").read_text(encoding="utf-8")
        js = (root / "static" / "app.js").read_text(encoding="utf-8")
        # Single clean screen: question box, mic, transcript, Start fresh, status label
        self.assertIn('id="question-input"', html)
        self.assertIn('id="mic"', html)
        self.assertIn('id="transcript"', html)
        self.assertIn('id="fresh"', html)
        # No language picker, no teacher recap, no rehearsal
        self.assertNotIn("/teacher", html)
        self.assertNotIn("rehearsal", html.lower())
        self.assertNotIn("<select", html.lower())
        # Typing works when mic is denied
        self.assertIn("NotAllowedError", js)
        self.assertIn("You can still type your question below.", js)


class DemoExpiryTests(unittest.TestCase):
    def test_india_time_deadline_and_open_dashboard(self):
        self.assertEqual(chalk.DEMO_DEADLINE.isoformat(), "2026-12-21T00:00:00+05:30")
        with patch.object(chalk, "datetime", wraps=datetime) as clock, TestClient(chalk.app) as client:
            clock.now.return_value = (chalk.DEMO_DEADLINE - timedelta(seconds=1)).astimezone(timezone.utc)
            response = client.get("/")
            self.assertIn("Sunday, 20 December 2026", response.text)
            self.assertIn('class="demo-open" >', response.text)
            self.assertIn("Teacher Mode", client.get("/teacher").text)
            self.assertEqual(response.headers["cache-control"], "no-store")

    def test_closed_dashboard_and_websockets_at_the_deadline(self):
        with patch.object(chalk, "datetime", wraps=datetime) as clock, patch.object(
            chalk, "resolve_backend"
        ) as backend, TestClient(chalk.app) as client:
            clock.now.return_value = chalk.DEMO_DEADLINE.astimezone(timezone.utc)
            for path in ("/", "/teacher", "/student"):
                response = client.get(path)
                self.assertIn('class="demo-open" hidden>', response.text)
                self.assertIn("Sorry, the demo link was closed for safety.", response.text)
                self.assertIn("mailto:iknowsanjay@gmail.com", response.text)
                self.assertNotIn("ask-form", response.text)
            config = client.get("/api/config").json()
            self.assertFalse(config["voice_configured"])
            self.assertEqual(config["status"], "demo_closed")
            for path in ("/ws/voice", "/ws/student"):
                with client.websocket_connect(path) as ws:
                    ws.send_json({})
                    self.assertEqual(ws.receive_json()["type"], "demo-closed")
            backend.assert_not_called()


if __name__ == "__main__":
    unittest.main()
