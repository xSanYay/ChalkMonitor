"""Exercise typed and spoken WebSocket inputs, follow-ups, and failure without fallback."""

import asyncio
import json
import os
import unittest
from contextlib import ExitStack, asynccontextmanager
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from google.genai import types

import app


class FakeLiveSession:
    def __init__(self, auto_vad=True):
        self.auto_vad = auto_vad
        self.unread = asyncio.Queue()
        self.connect_calls = 0
        self.bytes_received = 0
        self.text_inputs = []
        self.tools_configured = None
        self.system_instruction = None
        self.tool_responses = []

    @asynccontextmanager
    async def connect(self, model, config):
        self.connect_calls += 1
        self.tools_configured = config.tools
        self.system_instruction = config.system_instruction
        assert config.response_modalities == ["AUDIO"]
        assert config.realtime_input_config.automatic_activity_detection.disabled is not self.auto_vad
        yield self

    async def send_realtime_input(self, *, audio=None, activity_start=None, activity_end=None, audio_stream_end=None):
        if audio is not None:
            self.bytes_received += len(audio.data)
        if activity_end is None and not audio_stream_end:
            return
        self.unread.put_nowait(
            types.LiveServerMessage(
                server_content=types.LiveServerContent(
                    input_transcription=types.Transcription(text="ಬಿಸಿಲಿನಲ್ಲಿ ನೀರು ಯಾಕೆ ಆವಿಯಾಗುತ್ತದೆ?"),
                    output_transcription=types.Transcription(text="ಬಿಸಿಲಿನ ಶಾಖದಿಂದ ನೀರು ಆವಿಯಾಗಿ ಮೇಲಕ್ಕೆ ಹೋಗುತ್ತದೆ."),
                    model_turn=types.Content(
                        parts=[types.Part(inline_data=types.Blob(data=b"\x01\x02", mime_type="audio/pcm;rate=24000"))]
                    ),
                    turn_complete=True,
                )
            )
        )

    async def send_client_content(self, *, turns=None, turn_complete=True):
        text = turns.parts[0].text
        self.text_inputs.append(text)
        call = None
        if "fractions" in text.lower():
            call = types.FunctionCall(
                id="lesson-1",
                name="show_learning_surface",
                args={
                    "title": "ಭಿನ್ನರಾಶಿಗಳು",
                    "reset_label": "ಮತ್ತೆ ಪ್ರಾರಂಭಿಸಿ",
                    "check_label": "ಪರಿಶೀಲಿಸಿ",
                    "blocks": [
                        {"kind": "text", "text": "ಎಷ್ಟು ಭಾಗಗಳನ್ನು ಆಯ್ಕೆ ಮಾಡಿದ್ದೀರಿ?"},
                        {"kind": "slider", "key": "numerator", "label": "ಅಂಶ", "min": 0, "max": 8, "value": 3},
                        {"kind": "slider", "key": "denominator", "label": "ಛೇದ", "min": 1, "max": 8, "value": 4},
                        {"kind": "parts", "selected_key": "numerator", "total_key": "denominator"},
                    ],
                },
            )
        elif "evaporation" in text.lower():
            call = types.FunctionCall(
                id="lesson-2",
                name="show_learning_surface",
                args={"title": "Evaporation", "blocks": [
                    {"kind": "step", "text": "ಬಿಸಿಲಿನಲ್ಲಿ ನೀರನ್ನು ಇಡಿ."},
                    {"kind": "step", "text": "ನೀರಿನ ಮಟ್ಟವನ್ನು ಗಮನಿಸಿ."},
                ]},
            )
        elif "current values" in text.lower():
            call = types.FunctionCall(id="lesson-state", name="get_learning_surface_state")
        if call:
            self.unread.put_nowait(types.LiveServerMessage(
                tool_call=types.LiveServerToolCall(function_calls=[call]),
            ))
        self.unread.put_nowait(
            types.LiveServerMessage(
                server_content=types.LiveServerContent(
                    output_transcription=types.Transcription(text=f"ಕನ್ನಡ ವಿವರಣೆ: {text}"),
                    model_turn=types.Content(
                        parts=[types.Part(inline_data=types.Blob(data=b"\x03\x04", mime_type="audio/pcm;rate=24000"))]
                    ),
                    turn_complete=True,
                )
            )
        )

    async def send_tool_response(self, *, function_responses):
        self.tool_responses.extend(function_responses)

    async def receive(self):
        yield await self.unread.get()


class FailingLiveSession:
    def __init__(self):
        self.connect_calls = 0

    @asynccontextmanager
    async def connect(self, model, config):
        self.connect_calls += 1
        raise RuntimeError("Simulated backend failure")
        yield


class LiveBridgeTest(unittest.TestCase):
    def setUp(self):
        quota = patch.object(app, "sessions_started", 0)
        quota.start()
        self.addCleanup(quota.stop)
        demo = patch.object(app, "demo_seconds_remaining", return_value=3600)
        demo.start()
        self.addCleanup(demo.stop)

    def test_session_cap_is_shared_and_checked_before_gemini_connects(self):
        fake = FakeLiveSession()
        env = {"K_SERVICE": "chalk-monitor", "GEMINI_API_KEY": "synthetic-test-only"}
        with patch.dict(os.environ, env, clear=True), patch(
            "google.genai.Client", return_value=SimpleNamespace(aio=SimpleNamespace(live=fake))
        ) as provider, TestClient(app.app) as client:
            for index in range(app.SESSION_CAP):
                path = "/ws/voice" if index % 2 == 0 else "/ws/student"
                with client.websocket_connect(path) as ws:
                    ws.send_json({})
                    self.assertEqual(ws.receive_json()["type"], "ready")
            for path in ("/ws/voice", "/ws/student"):
                with client.websocket_connect(path) as ws:
                    ws.send_json({})
                    self.assertIn("All 25 voice sessions", ws.receive_json()["message"])
            self.assertEqual(provider.call_count, app.SESSION_CAP)

    def test_fifth_simultaneous_session_waits_without_using_a_slot(self):
        fake = FakeLiveSession()
        env = {"GEMINI_API_KEY": "synthetic-test-only"}
        with patch.dict(os.environ, env, clear=True), patch(
            "google.genai.Client", return_value=SimpleNamespace(aio=SimpleNamespace(live=fake))
        ), TestClient(app.app) as client:
            with ExitStack() as sessions:
                for index in range(app.CONCURRENT_SESSION_CAP):
                    path = "/ws/voice" if index % 2 == 0 else "/ws/student"
                    ws = sessions.enter_context(client.websocket_connect(path))
                    ws.send_json({})
                    self.assertEqual(ws.receive_json()["type"], "ready")
                with client.websocket_connect("/ws/student") as ws:
                    ws.send_json({})
                    self.assertIn("All 4 demo voice sessions are busy", ws.receive_json()["message"])
                self.assertEqual(fake.connect_calls, 4)
                self.assertEqual(app.sessions_started, 4)
            with client.websocket_connect("/ws/student") as ws:
                ws.send_json({})
                self.assertEqual(ws.receive_json()["type"], "ready")

    def test_demo_session_timeout_tells_user_to_start_fresh(self):
        fake = FakeLiveSession()
        with patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-test-only"}, clear=True), patch(
            "google.genai.Client", return_value=SimpleNamespace(aio=SimpleNamespace(live=fake))
        ), patch.object(app, "VOICE_SECONDS", 0.05), TestClient(app.app) as client:
            with client.websocket_connect("/ws/student") as ws:
                ws.send_json({})
                self.assertEqual(ws.receive_json()["type"], "ready")
                self.assertIn("Click Start fresh", ws.receive_json()["message"])

    def test_active_session_ends_when_the_demo_closes(self):
        fake = FakeLiveSession()
        with patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-test-only"}, clear=True), patch(
            "google.genai.Client", return_value=SimpleNamespace(aio=SimpleNamespace(live=fake))
        ), patch.object(app, "demo_seconds_remaining", side_effect=[1, 1, 0.05, 0]), TestClient(app.app) as client:
            with client.websocket_connect("/ws/student") as ws:
                ws.send_json({})
                self.assertEqual(ws.receive_json()["type"], "ready")
                self.assertEqual(ws.receive_json()["type"], "demo-closed")

    def test_word_limit_and_manual_audio_limit_keep_the_session_open(self):
        fake = FakeLiveSession(auto_vad=False)
        env = {"GEMINI_API_KEY": "synthetic-test-only"}
        with patch.dict(os.environ, env, clear=True), patch.object(app, "AUTO_VAD", False), patch(
            "google.genai.Client", return_value=SimpleNamespace(aio=SimpleNamespace(live=fake))
        ), TestClient(app.app) as client, client.websocket_connect("/ws/student") as ws:
            ws.send_json({})
            self.assertEqual(ws.receive_json()["type"], "ready")
            config = client.get("/api/config").json()
            self.assertEqual(config["manual_mic_seconds"], 35)
            self.assertEqual(config["question_word_cap"], 1000)

            question = " ".join(["ಉದಾಹರಣೆ"] * 1000)
            ws.send_json({"type": "text", "text": question + " extra"})
            self.assertEqual(ws.receive_json()["type"], "input-error")
            ws.send_json({"type": "text", "text": question})
            self.assertEqual(ws.receive_json()["type"], "coach")
            ws.receive_bytes()
            self.assertEqual(ws.receive_json()["type"], "turn-complete")
            self.assertEqual(fake.text_inputs, [question])

            ws.send_text("start")
            for _ in range(72):
                ws.send_bytes(bytes(16_000))
            ws.send_text("stop")
            self.assertEqual(ws.receive_json()["type"], "learner")
            self.assertEqual(ws.receive_json()["type"], "coach")
            ws.receive_bytes()
            self.assertEqual(ws.receive_json()["type"], "turn-complete")
            self.assertEqual(fake.bytes_received, 35 * 32_000)

    def test_typed_spoken_followups_and_unrelated_topics_stay_on_selected_backend(self):
        fake = FakeLiveSession()
        env = {"GEMINI_BACKEND": "developer", "GEMINI_API_KEY": "synthetic-test-only"}
        with patch.dict(os.environ, env, clear=True), patch("google.genai.Client", return_value=SimpleNamespace(aio=SimpleNamespace(live=fake))) as client_cls:
            with TestClient(app.app) as client:
                with client.websocket_connect("/ws/voice", headers={"Origin": "http://testserver"}) as ws:
                    ws.send_json({})
                    ready = ws.receive_json()
                    self.assertEqual(ready["type"], "ready")
                    self.assertEqual(ready["backend"], "developer")
                    self.assertEqual(ready["model"], "gemini-3.8-live")

                    # 1. Typed teacher question (evaporation) goes verbatim to Gemini Live and can show a visual
                    ws.send_json({"type": "text", "text": "Give me a Class 5 example for evaporation."})
                    visual = ws.receive_json()
                    self.assertEqual(visual["type"], "a2ui")
                    self.assertEqual(visual["messages"][0]["version"], "1.0")
                    self.assertIn("createSurface", visual["messages"][0])
                    self.assertEqual(visual["messages"][1]["updateComponents"]["components"][1]["text"], "1. ಬಿಸಿಲಿನಲ್ಲಿ ನೀರನ್ನು ಇಡಿ.")
                    self.assertEqual(ws.receive_json(), {"type": "coach", "text": "ಕನ್ನಡ ವಿವರಣೆ: Give me a Class 5 example for evaporation."})
                    self.assertEqual(ws.receive_bytes(), b"\x03\x04")
                    self.assertEqual(ws.receive_json(), {"type": "turn-complete"})

                    # 2. Spoken follow-up stays on the same session
                    ws.send_text("start")
                    ws.send_bytes(bytes(3200))
                    ws.send_text("stop")
                    self.assertEqual(ws.receive_json()["type"], "learner")
                    self.assertEqual(ws.receive_json()["type"], "coach")
                    self.assertEqual(ws.receive_bytes(), b"\x01\x02")
                    self.assertEqual(ws.receive_json(), {"type": "turn-complete"})

                    # 3. Unrelated topic switch (plants & sunlight) does not enter any fractions script
                    ws.send_json({"type": "text", "text": "Why do plants need sunlight?"})
                    self.assertEqual(ws.receive_json(), {"type": "coach", "text": "ಕನ್ನಡ ವಿವರಣೆ: Why do plants need sunlight?"})
                    self.assertEqual(ws.receive_bytes(), b"\x03\x04")
                    self.assertEqual(ws.receive_json(), {"type": "turn-complete"})

        self.assertEqual(client_cls.call_count, 1)
        self.assertEqual(fake.connect_calls, 1)
        lesson_tool = fake.tools_configured[0].function_declarations[0]
        self.assertEqual(lesson_tool.name, "show_learning_surface")
        self.assertEqual(lesson_tool.behavior, "BLOCKING")
        self.assertEqual(fake.bytes_received, 3200)
        self.assertEqual(
            fake.text_inputs,
            ["Give me a Class 5 example for evaporation.", "Why do plants need sunlight?"],
        )

    def test_lesson_state_and_check_share_the_existing_voice_session(self):
        fake = FakeLiveSession()
        with patch.dict(os.environ, {"GEMINI_BACKEND": "developer", "GEMINI_API_KEY": "test-only"}, clear=True), patch(
            "google.genai.Client", return_value=SimpleNamespace(aio=SimpleNamespace(live=fake))
        ):
            with TestClient(app.app) as client, client.websocket_connect("/ws/voice") as ws:
                ws.send_json({})
                self.assertEqual(ws.receive_json()["type"], "ready")

                def finish_turn():
                    self.assertEqual(ws.receive_json()["type"], "coach")
                    ws.receive_bytes()
                    self.assertEqual(ws.receive_json()["type"], "turn-complete")

                ws.send_json({"type": "text", "text": "Show fractions."})
                frame = ws.receive_json()
                first_id = frame["messages"][0]["createSurface"]["surfaceId"]
                finish_turn()

                values = {"numerator": 2, "denominator": 5}
                ws.send_json({"type": "a2ui-state", "surfaceId": first_id, "values": values})
                ws.send_json({"type": "a2ui-state", "surfaceId": first_id, "values": {**values, "denominator": 0}})
                ws.send_json({"type": "text", "text": "What are the current values?"})
                finish_turn()

                ws.send_json({"type": "a2ui-action", "surfaceId": first_id, "name": "check", "values": values})
                finish_turn()

                ws.send_json({"type": "text", "text": "Show evaporation."})
                frame = ws.receive_json()
                self.assertEqual(frame["messages"][0]["deleteSurface"]["surfaceId"], first_id)
                finish_turn()

                ws.send_json({"type": "a2ui-action", "surfaceId": first_id, "name": "check", "values": values})
                ws.send_json({"type": "text", "text": "What are the current values?"})
                finish_turn()

        self.assertEqual(fake.tool_responses[1].response["values"], values)
        self.assertEqual(fake.tool_responses[-1].response["values"], {})
        checks = [text for text in fake.text_inputs if text.startswith("Check the current classroom surface.")]
        self.assertEqual(len(checks), 1)
        self.assertEqual(json.loads(checks[0].split(". ", 1)[1])["values"], values)

    def test_fixed_round_fraction_diagrams_need_no_sliders(self):
        _, _, ranges, values, messages = app.compile_surface({
            "title": "Dosa fractions",
            "blocks": [
                {"kind": "parts", "shape": "circle", "selected": 1, "total": total}
                for total in (2, 4)
            ],
        })
        self.assertEqual((ranges, values), ({}, {}))
        diagrams = messages[-1]["updateComponents"]["components"][1:]
        self.assertEqual([(d["shape"], d["selected"], d["total"]) for d in diagrams],
                         [("circle", 1, 2), ("circle", 1, 4)])

    def test_dashboard_modes_use_separate_prompts(self):
        fake = FakeLiveSession()
        with patch.dict(os.environ, {"GEMINI_BACKEND": "developer", "GEMINI_API_KEY": "test-only"}, clear=True), patch(
            "google.genai.Client", return_value=SimpleNamespace(aio=SimpleNamespace(live=fake))
        ), TestClient(app.app) as client:
            dashboard = client.get("/").text
            for mode, endpoint, prompt in (
                ("Teacher", "/ws/voice", app.TEACHER_SYSTEM_PROMPT),
                ("Student", "/ws/student", app.STUDENT_SYSTEM_PROMPT),
            ):
                path = "/" + mode.lower()
                self.assertIn(f'href="{path}"', dashboard)
                self.assertIn(f'data-mode="{mode}"', client.get(path).text)
                with client.websocket_connect(endpoint) as ws:
                    ws.send_json({})
                    self.assertEqual(ws.receive_json()["type"], "ready")
                    self.assertEqual(fake.system_instruction, prompt)

    def test_diagram_compiles_dynamic_nodes_and_rejects_unknown_link_targets(self):
        diagram = {
            "kind": "diagram",
            "label": "ಮೊಳಕೆ",
            "nodes": [
                {"id": "seed", "x": 15, "y": 50, "label": "ಬೀಜ", "shape": "circle"},
                {"id": "sprout", "x": 85, "y": 50, "label": "ಸಸಿ"},
            ],
            "links": [{"from": "seed", "to": "sprout", "style": "arrow"}],
        }
        _, _, _, _, frames = app.compile_surface({"title": "ಮೊಳಕೆ", "blocks": [diagram]})
        node = frames[-1]["updateComponents"]["components"][1]
        self.assertEqual(node["component"], "ConceptDiagram")
        self.assertEqual(node["nodes"][1]["label"], "ಸಸಿ")
        self.assertEqual(node["links"][0]["style"], "arrow")
        diagram["links"][0]["to"] = "missing"
        with self.assertRaisesRegex(ValueError, "connect two diagram nodes"):
            app.compile_surface({"title": "ಮೊಳಕೆ", "blocks": [diagram]})

    def test_vertex_backend_initializes_vertex_client(self):
        fake = FakeLiveSession()
        env = {
            "GEMINI_BACKEND": "vertex",
            "GOOGLE_CLOUD_PROJECT": "test-proj",
            "GOOGLE_CLOUD_LOCATION": "asia-south1",
        }
        with patch.dict(os.environ, env, clear=True), patch.object(app, "has_adc", return_value=True), patch("google.genai.Client", return_value=SimpleNamespace(aio=SimpleNamespace(live=fake))) as client_cls:
            with TestClient(app.app) as client:
                with client.websocket_connect("/ws/voice", headers={"Origin": "http://testserver"}) as ws:
                    ws.send_json({})
                    ready = ws.receive_json()
                    self.assertEqual(ready["backend"], "vertex")
        client_cls.assert_called_once_with(vertexai=True, project="test-proj", location="asia-south1")

    def test_selected_backend_failure_does_not_fallback_or_mock(self):
        failing = FailingLiveSession()
        env = {
            "GEMINI_BACKEND": "vertex",
            "GOOGLE_CLOUD_PROJECT": "test-proj",
            "GOOGLE_CLOUD_LOCATION": "asia-south1",
            "GEMINI_API_KEY": "should-not-fallback",
        }
        with patch.dict(os.environ, env, clear=True), patch.object(app, "has_adc", return_value=True), patch("google.genai.Client", return_value=SimpleNamespace(aio=SimpleNamespace(live=failing))) as client_cls:
            with TestClient(app.app) as client:
                with client.websocket_connect("/ws/voice", headers={"Origin": "http://testserver"}) as ws:
                    ws.send_json({})
                    err = ws.receive_json()
                    self.assertEqual(err["type"], "error")
                    self.assertIn("vertex", err["message"])
        self.assertEqual(client_cls.call_count, 1)
        self.assertEqual(failing.connect_calls, 1)


if __name__ == "__main__":
    unittest.main()
