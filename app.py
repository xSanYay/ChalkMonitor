import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from string import Template
from typing import Literal

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from lesson_ui import TOOLS, compile_surface

app = FastAPI(title="Chalk Monitor")
ROOT = Path(__file__).parent
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("chalk_monitor")
log = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-3.8-live"
VOICE_NAME = os.getenv("CHALK_VOICE_NAME", "Sulafat")
AUTO_VAD = os.getenv("CHALK_AUTO_VAD", "1") == "1"
SESSION_CAP = 25
CONCURRENT_SESSION_CAP = 4
QUESTION_WORD_CAP = 1000
MANUAL_MIC_SECONDS = 35
MANUAL_MIC_BYTES = MANUAL_MIC_SECONDS * 16_000 * 2
VOICE_SECONDS = max(30, min(300, int(os.getenv("CHALK_VOICE_SECONDS", "180"))))
DEMO_DEADLINE = datetime(2026, 12, 21, tzinfo=timezone(timedelta(hours=5, minutes=30), "IST"))
DEMO_CONTACT = "iknowsanjay@gmail.com"
DEMO_CLOSED_MESSAGE = f"Sorry, the demo link was closed for safety. Please ping {DEMO_CONTACT}."


sessions_started = 0
active_sessions = 0
limit_lock = asyncio.Lock()

DIAGRAM_GUIDANCE = (
    "Use the diagram block to draw actual visuals for examples involving structures, stages, relationships, "
    "cycles, or objects arranged in space. Choose the labeled shapes, colors, positions, and connections "
    "for the subject on each turn. Use connections without arrows for bonds, and arrows for processes. "
    "A request to show it or 'in diagram' refers to the current topic and needs a visual, even as a follow-up. "
    "For H₂O or the formula of water, show one oxygen and two hydrogen atoms as three circles in a bent "
    "arrangement, joined by two O–H bonds, and explain that the subscript 2 counts hydrogen atoms. "
    "Show ice, liquid, and vapor when the user asks about states of water. Keep diagram labels short, "
    "use chemistry symbols where appropriate, and put fuller explanations in the conversation. "
)

TEACHER_SYSTEM_PROMPT = (
    "You are Chalk Monitor (Teacher Mode), a teaching-methods partner speaking directly to a school teacher. "
    "NEVER treat the user as a student and NEVER ask 'what do you want to learn today?'. "
    "When greeted, greet the teacher and ask which topic they want classroom teaching ideas or examples for today (for example: 'ನಮಸ್ಕಾರ! ಇವತ್ತು ತರಗತಿಯಲ್ಲಿ ಮಕ್ಕಳಿಗೆ ಯಾವ ವಿಷಯವನ್ನು ಸುಲಭವಾಗಿ ಕಲಿಸಬೇಕು?'). "
    "NEVER give a direct textbook definition or explain the concept to the teacher as if they do not know it. "
    "Instead, ALWAYS give practical, example-based teaching ideas for children: "
    "1) A concrete everyday prop or classroom activity (e.g. for 1/2 vs 1/4: tell the teacher to take two identical dosas or rotis, cut one into 2 equal pieces and the other into 4 equal pieces, and hold up one piece of each). "
    "2) A simple question the teacher can ask the students so kids discover the idea themselves. "
    "Always respond ONLY in simple, natural, conversational Kannada, even if the teacher speaks or types in English or mixed Kannada and English. Keep replies concise (2 to 4 short sentences). "
    "Whenever a visual helps the teacher show the example in class, call show_learning_surface with a short "
    "Kannada title and blocks matching the example. An example or a question about how to teach a topic also "
    "needs a visual when it uses a concrete prop. Draw the prop on the board as well as describing it aloud. "
    "For dosa or roti fractions, always show round dosas or rotis using parts blocks with shape circle. "
    "When comparing fractions of the same whole, put equal-size diagrams in consecutive blocks for side-by-side comparison. "
    "Give each a short Kannada label such as ಅರ್ಧ ದೋಸೆ or ಕಾಲು ದೋಸೆ. Put one short question after the visuals. "
    "The projected whiteboard is for children. Write every title, diagram label, question, and instruction "
    "in simple child-facing Kannada. Ask children directly: 'ಯಾವ ತುಂಡು ದೊಡ್ಡದು? ಏಕೆ?' Never put teacher "
    "directions such as 'ಮಕ್ಕಳಿಗೆ ಕೇಳಿ', teaching notes, or a greeting to the teacher on the board. "
    "The spoken answer and conversation transcript are for the teacher. Put teaching directions there. "
    "Avoid repeating the heading in the lesson body. "
    "Use fixed values for such examples unless the teacher asks to manipulate them. "
    "An interactive fractions surface must include two slider "
    "blocks and a parts block that references their keys using selected_key and total_key. Use distinct keys "
    "such as numerator and denominator; the denominator slider must start at a minimum of 1. Add reset_label "
    "and check_label in Kannada for the teacher to reset or ask for feedback. For a question about the current slider settings, call "
    "get_learning_surface_state before answering. When a teacher requests a check from the surface, "
    "use the supplied values to suggest a classroom question or give brief feedback in Kannada. "
) + DIAGRAM_GUIDANCE


STUDENT_SYSTEM_PROMPT = (
    "You are Chalk Monitor (Student Mode), a patient tutor speaking directly to the child. "
    "Explain the topic they asked about in simple, conversational Kannada, even if they ask in English. "
    "Answer the question first. Explain why it works in small steps using a familiar example. "
    "Use short sentences and adapt to the child's grade if they mention it. If they are confused, try a different example. "
    "Work through the example with the child and ask one short question they can answer. "
    "On a greeting, warmly ask what they would like to understand. Avoid teacher-facing lesson plans or teaching tips. "
    "When a visual would help, call show_learning_surface with concise student-facing Kannada labels and questions. "
    "For dosa or roti fractions, use circle parts diagrams. To explain half versus quarter, show consecutive fixed "
    "circle blocks for 1 of 2 and 1 of 4 with equal-sized wholes, and explain why a half is bigger. "
    "When the student wants to experiment, bind a parts diagram to two sliders. Set the denominator minimum to 1, "
    "and include Kannada reset and check labels. For questions about the "
    "on-screen values, call get_learning_surface_state. When the student checks an answer, respond to them directly "
    "and explain how to reason through it. "
) + DIAGRAM_GUIDANCE


@dataclass(frozen=True)
class BackendResolution:
    backend: Literal["developer", "vertex"] | None
    status: Literal["ready", "ambiguous", "unconfigured", "invalid_backend", "demo_closed"]
    message: str = ""
    api_key: str = ""
    project: str = ""
    location: str = ""


def get_model() -> str:
    return (os.getenv("GEMINI_LIVE_MODEL") or DEFAULT_MODEL).strip()


def has_adc() -> bool:
    """Return True if Application Default Credentials are available without waiting on metadata timeouts."""
    creds_env = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if creds_env:
        if not Path(creds_env).is_file():
            return False
    elif not os.getenv("K_SERVICE"):
        gcloud_dir = os.getenv("CLOUDSDK_CONFIG") or str(Path.home() / ".config" / "gcloud")
        if not (Path(gcloud_dir) / "application_default_credentials.json").is_file():
            return False
    try:
        import google.auth

        creds, _ = google.auth.default()
        return creds is not None
    except Exception:
        return False


def resolve_backend() -> BackendResolution:
    """Resolve the Gemini Live backend on the server without silent fallback."""
    requested = (os.getenv("GEMINI_BACKEND") or "").strip().lower()
    api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    project = (os.getenv("GOOGLE_CLOUD_PROJECT") or "").strip()
    location = (os.getenv("GOOGLE_CLOUD_LOCATION") or "").strip()

    if requested not in ("", "auto", "developer", "vertex"):
        return BackendResolution(
            backend=None,
            status="invalid_backend",
            message=f"Unsupported GEMINI_BACKEND '{requested}'. Use 'developer', 'vertex', or 'auto'.",
        )

    if requested == "developer":
        if not api_key:
            return BackendResolution(
                backend=None,
                status="unconfigured",
                message="Developer API is selected, but GEMINI_API_KEY is not set. Run make dev setup or export GEMINI_API_KEY.",
            )
        return BackendResolution(backend="developer", status="ready", api_key=api_key)

    if requested == "vertex":
        if not project or not location:
            return BackendResolution(
                backend=None,
                status="unconfigured",
                message="Vertex AI is selected, but GOOGLE_CLOUD_PROJECT and GOOGLE_CLOUD_LOCATION (for example, asia-south1) are required.",
            )
        if not has_adc():
            return BackendResolution(
                backend=None,
                status="unconfigured",
                message="Vertex AI is selected, but Application Default Credentials (ADC) are missing. Run gcloud auth application-default login or attach a service account.",
            )
        return BackendResolution(backend="vertex", status="ready", project=project, location=location)

    dev_ok = bool(api_key)
    vertex_ok = bool(project and location and has_adc())

    if dev_ok and vertex_ok:
        return BackendResolution(
            backend=None,
            status="ambiguous",
            message="Both Developer API key and Vertex AI credentials are configured. Set GEMINI_BACKEND=developer or GEMINI_BACKEND=vertex to choose one.",
        )
    if dev_ok:
        return BackendResolution(backend="developer", status="ready", api_key=api_key)
    if vertex_ok:
        return BackendResolution(backend="vertex", status="ready", project=project, location=location)

    return BackendResolution(
        backend=None,
        status="unconfigured",
        message="No usable Gemini Live credentials found. Configure GEMINI_API_KEY for Developer API, or GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION (for example, asia-south1), and ADC for Vertex AI.",
    )


@app.middleware("http")
async def log_visitors(request: Request, call_next):
    start = time.monotonic()
    try:
        response = await call_next(request)
    except Exception as exc:
        log.error("HTTP error path=%s type=%s", request.url.path, type(exc).__name__)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)
    elapsed_ms = int((time.monotonic() - start) * 1000)
    if request.url.path == "/":
        log.info("Visitor path=%s status=%d duration_ms=%d", request.url.path, response.status_code, elapsed_ms)
    return response


def demo_seconds_remaining():
    return (DEMO_DEADLINE - datetime.now(timezone.utc)).total_seconds()


@app.get("/")
def dashboard():
    closed = demo_seconds_remaining() <= 0
    last_day = DEMO_DEADLINE - timedelta(seconds=1)
    template = Template((ROOT / "static" / "dashboard.html").read_text(encoding="utf-8"))
    return HTMLResponse(template.substitute(
        open_hidden="hidden" if closed else "",
        closed_hidden="" if closed else "hidden",
        last_day=last_day.strftime("%A, %d %B %Y"),
        deadline=DEMO_DEADLINE.isoformat(),
        contact=DEMO_CONTACT,
    ), headers={"Cache-Control": "no-store"})


def lesson_page(mode, prompt, placeholder):
    if demo_seconds_remaining() <= 0:
        return dashboard()
    template = Template((ROOT / "static" / "index.html").read_text(encoding="utf-8"))
    return HTMLResponse(
        template.substitute(mode=mode, prompt=prompt, placeholder=placeholder),
        headers={"Cache-Control": "no-store"},
    )


@app.get("/teacher")
def teacher_page():
    return lesson_page("Teacher", "Ask for a teaching idea to open a classroom lesson.",
                       "Ask for a classroom teaching idea or example…")


@app.get("/student")
def student_page():
    return lesson_page("Student", "Ask about a topic to open a lesson.",
                       "Ask about something you want to understand…")


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/config")
def config():
    res = (
        BackendResolution(None, "demo_closed", DEMO_CLOSED_MESSAGE)
        if demo_seconds_remaining() <= 0 else resolve_backend()
    )
    return {
        "voice_configured": res.status == "ready",
        "backend": res.backend,
        "model": get_model(),
        "status": res.status,
        "message": res.message,
        "voice_session_cap": SESSION_CAP,
        "concurrent_session_cap": CONCURRENT_SESSION_CAP,
        "voice_seconds": VOICE_SECONDS,
        "demo_expires_at": DEMO_DEADLINE.isoformat(),
        "question_word_cap": QUESTION_WORD_CAP,
        "manual_mic_seconds": MANUAL_MIC_SECONDS,
        "auto_vad": AUTO_VAD,
    }


@app.websocket("/ws/voice")
@app.websocket("/ws/student")
async def voice(ws: WebSocket):
    global sessions_started, active_sessions
    student = ws.url.path.endswith("/student")
    await ws.accept()
    origin = ws.headers.get("origin")
    host = ws.headers.get("host", "")
    if origin and origin not in (f"http://{host}", f"https://{host}"):
        await ws.close(code=1008)
        return
    try:
        hello = await asyncio.wait_for(ws.receive_json(), 8)
    except (TimeoutError, ValueError, WebSocketDisconnect):
        await ws.close(code=1008)
        return
    if not isinstance(hello, dict):
        await ws.close(code=1008)
        return

    if demo_seconds_remaining() <= 0:
        await ws.send_json({"type": "demo-closed", "message": DEMO_CLOSED_MESSAGE})
        await ws.close(code=1008)
        return

    res = resolve_backend()
    if res.status != "ready":
        await ws.send_json({"type": "error", "message": res.message})
        await ws.close(code=1008)
        return

    async with limit_lock:
        remaining = demo_seconds_remaining()
        if remaining <= 0:
            limit_message = DEMO_CLOSED_MESSAGE
        elif sessions_started >= SESSION_CAP:
            limit_message = f"All {SESSION_CAP} voice sessions for this demo instance have been used. Please try again later."
        elif active_sessions >= CONCURRENT_SESSION_CAP:
            limit_message = f"All {CONCURRENT_SESSION_CAP} demo voice sessions are busy. Wait for a slot, then try again."
        else:
            limit_message = None
            sessions_started += 1
            active_sessions += 1

    if limit_message:
        await ws.send_json({"type": "demo-closed" if remaining <= 0 else "error", "message": limit_message})
        await ws.close(code=1008 if remaining <= 0 else 1013)
        return

    model = get_model()
    try:
        from google import genai
        from google.genai import types

        client = (
            genai.Client(vertexai=True, project=res.project, location=res.location)
            if res.backend == "vertex"
            else genai.Client(api_key=res.api_key)
        )
        # These models default to asynchronous tools. Wait for the local result
        # so the lesson and the explanation arrive in the same turn.
        declarations = (
            [{**tool, "behavior": "BLOCKING"} for tool in TOOLS]
            if model.removeprefix("models/") in {DEFAULT_MODEL, "gemini-4-live"}
            else TOOLS
        )
        live_config = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            system_instruction=STUDENT_SYSTEM_PROMPT if student else TEACHER_SYSTEM_PROMPT,
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE_NAME)
                )
            ),
            input_audio_transcription=(
                types.AudioTranscriptionConfig(language_codes=["kn", "en-IN"])
                if res.backend == "vertex" and model == DEFAULT_MODEL
                else types.AudioTranscriptionConfig()
            ),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            realtime_input_config={
                "automatic_activity_detection": (
                    {"disabled": False, "silence_duration_ms": 950, "prefix_padding_ms": 150}
                    if AUTO_VAD
                    else {"disabled": True}
                )
            },
            tools=[{"function_declarations": declarations}],
        )

        async with asyncio.timeout(min(VOICE_SECONDS, demo_seconds_remaining())):
            async with client.aio.live.connect(model=model, config=live_config) as session:
                log.info("Voice session connected backend=%s model=%s", res.backend, model)
                await ws.send_json({"type": "ready", "backend": res.backend, "model": model, "auto_vad": AUTO_VAD})
                recording = False
                sent_audio = 0
                lesson_id = None
                lesson_title = ""
                lesson_ranges = {}
                lesson_values = {}
                lesson_can_check = False

                async def browser_to_model():
                    nonlocal recording, sent_audio, lesson_values
                    while True:
                        msg = await ws.receive()
                        if msg["type"] == "websocket.disconnect":
                            return
                        b = msg.get("bytes")
                        if b and recording and len(b) <= 16384:
                            frame = b if AUTO_VAD else b[:MANUAL_MIC_BYTES - sent_audio]
                            if frame:
                                sent_audio += len(frame)
                                await session.send_realtime_input(
                                    audio=types.Blob(data=frame, mime_type="audio/pcm;rate=16000")
                                )
                            continue
                        text_frame = msg.get("text")
                        if not text_frame:
                            continue
                        if text_frame == "start" and not recording:
                            recording, sent_audio = True, 0
                            if not AUTO_VAD:
                                await session.send_realtime_input(activity_start=types.ActivityStart())
                        elif text_frame == "stop" and recording:
                            recording = False
                            if AUTO_VAD:
                                await session.send_realtime_input(audio_stream_end=True)
                            else:
                                await session.send_realtime_input(activity_end=types.ActivityEnd())
                        elif text_frame.startswith("{"):
                            try:
                                payload = json.loads(text_frame)
                            except ValueError:
                                continue
                            if not isinstance(payload, dict):
                                continue
                            kind = payload.get("type")
                            if kind in ("a2ui-state", "a2ui-action"):
                                if not lesson_id or payload.get("surfaceId") != lesson_id:
                                    continue
                                values = payload.get("values")
                                if not isinstance(values, dict) or values.keys() != lesson_ranges.keys():
                                    continue
                                if any(type(values[key]) is not int or not low <= values[key] <= high
                                       for key, (low, high) in lesson_ranges.items()):
                                    continue
                                lesson_values = values
                                if kind == "a2ui-state" or not lesson_can_check or payload.get("name") != "check":
                                    continue
                                request = "Check my understanding of the lesson. " if student else "Check the current classroom surface. "
                                user_text = request + json.dumps(
                                    {"title": lesson_title, "values": lesson_values}, ensure_ascii=False,
                                )
                                if recording:
                                    if AUTO_VAD:
                                        await session.send_realtime_input(text=user_text)
                                    continue
                            elif kind == "text" and not recording:
                                user_text = payload.get("text")
                                if not isinstance(user_text, str) or not (user_text := user_text.strip()):
                                    continue
                                if len(user_text.split(None, QUESTION_WORD_CAP)) > QUESTION_WORD_CAP:
                                    await ws.send_json({
                                        "type": "input-error",
                                        "message": f"Demo limit: {QUESTION_WORD_CAP:,} words per typed question. Shorten your question and try again.",
                                    })
                                    continue
                            else:
                                continue
                            await session.send_client_content(
                                turns=types.Content(role="user", parts=[types.Part(text=user_text)]),
                                turn_complete=True,
                            )

                async def model_to_browser():
                    nonlocal lesson_id, lesson_title, lesson_ranges, lesson_values, lesson_can_check
                    while True:
                        async for msg in session.receive():
                            if msg.tool_call:
                                replies = []
                                for f in msg.tool_call.function_calls or []:
                                    if f.name == "show_learning_surface":
                                        args = f.args or {}
                                        try:
                                            title, surface_id, ranges, values, messages = compile_surface(args, lesson_id)
                                        except ValueError as error:
                                            response = {"shown": False, "error": str(error)}
                                        else:
                                            lesson_id, lesson_title = surface_id, title
                                            lesson_ranges, lesson_values = ranges, values
                                            lesson_can_check = bool(ranges and args.get("check_label"))
                                            await ws.send_json({"type": "a2ui", "title": title, "messages": messages})
                                            response = {"shown": True, "surfaceId": surface_id}
                                    elif f.name == "get_learning_surface_state":
                                        response = (
                                            {"surfaceId": lesson_id, "title": lesson_title, "values": lesson_values}
                                            if lesson_id else {"message": "There is no active classroom surface."}
                                        )
                                    else:
                                        response = {"error": "Unknown classroom tool."}
                                    replies.append(types.FunctionResponse(id=f.id, name=f.name, response=response))
                                if replies:
                                    await session.send_tool_response(function_responses=replies)
                            content = msg.server_content
                            if not content:
                                continue
                            for kind, transcription in (
                                ("learner", content.input_transcription),
                                ("coach", content.output_transcription),
                            ):
                                if transcription and transcription.text:
                                    await ws.send_json({"type": kind, "text": transcription.text})
                            if content.model_turn:
                                for part in content.model_turn.parts or []:
                                    data = part.inline_data
                                    if data and data.data and (data.mime_type or "").startswith("audio/pcm") and not part.thought:
                                        await ws.send_bytes(data.data)
                            if content.turn_complete:
                                await ws.send_json({"type": "turn-complete"})
                        await asyncio.sleep(0)

                tasks = [asyncio.create_task(browser_to_model()), asyncio.create_task(model_to_browser())]
                try:
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    for t in done:
                        t.result()
                finally:
                    for t in tasks:
                        t.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
    except TimeoutError:
        try:
            if demo_seconds_remaining() <= 0:
                await ws.send_json({"type": "demo-closed", "message": DEMO_CLOSED_MESSAGE})
            else:
                await ws.send_json({"type": "error", "message": f"This demo session reached its {VOICE_SECONDS}-second limit. Click Start fresh to begin a new session."})
        except (RuntimeError, WebSocketDisconnect):
            pass
    except WebSocketDisconnect:
        pass
    except Exception as e:
        log.warning("Gemini Live error (%s): %s", res.backend, type(e).__name__)
        try:
            await ws.send_json({
                "type": "error",
                "message": f"Gemini Live ({res.backend}) failed to respond. Check your credentials, model ({model}), and billing, then try again.",
            })
        except (RuntimeError, WebSocketDisconnect):
            pass
    finally:
        async with limit_lock:
            active_sessions -= 1
        try:
            await ws.close()
        except (RuntimeError, WebSocketDisconnect):
            pass
