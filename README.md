# Chalk Monitor

A Kannada voice teaching assistant for kids and a way for teachers to get better classroom examples. Ask an ordinary school question or request an example in Kannada, English, or a mix of both—Chalk Monitor responds in simple, natural Kannada with a familiar, accurate example.

## Local setup with Make

Open a terminal in this folder with GNU Make, Bash, Python 3.11+, and Node.js 20+ with npm installed:

```bash
make dev setup
make dev run
```

`make dev setup` lets you choose **Developer API** (AI Studio key) or **Vertex AI** (Cloud project, location such as `asia-south1` for Mumbai, and Application Default Credentials), saves local settings in `.env.local`, and installs Python dependencies into `.venv`.

Open **http://127.0.0.1:8677** to use the app. Typing works even if microphone access is denied.

## Classroom whiteboard

Gemini Live can arrange A2UI v1.0 lesson blocks on the classroom whiteboard. Try asking how to teach fractions with dosas. When Gemini adds sliders, moving them updates the equal-parts diagram on the device. A lesson can include a reset button and a check button for spoken feedback. Follow-up questions can read the latest slider values.

## Direct run commands (both modes)

Build the browser assets with `bash scripts/build-frontend.sh` before starting Uvicorn directly.

### 1. Gemini Developer API (AI Studio key)

```bash
export GEMINI_BACKEND=developer
export GEMINI_API_KEY="YOUR_GEMINI_API_KEY"
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8677
```

### 2. Vertex AI (Cloud project + location + ADC)

Authenticate with Application Default Credentials first, then run with `asia-south1` (Mumbai) or your chosen Vertex AI region:

```bash
gcloud auth application-default login
export GEMINI_BACKEND=vertex
export GOOGLE_CLOUD_PROJECT="YOUR_PROJECT_ID"
export GOOGLE_CLOUD_LOCATION="asia-south1"
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8677
```

### Backend & model selection

- `GEMINI_BACKEND`: `developer`, `vertex`, or `auto` (default). When `auto` or unset, the server selects a backend only if **exactly one** configuration is usable; if both are configured, it requires an explicit `GEMINI_BACKEND` choice so billing is predictable.
- `GEMINI_LIVE_MODEL`: Defaults to `gemini-3.8-live`. Override with any Gemini Live model supported by your selected backend.
- The demo allows **25 Gemini Live session starts per running server process**, shared by Teacher and Student, with at most **4 active sessions at a time**. Follow-up questions in the same session do not count again. A slot is used when a new session starts, even if it disconnects early. A Cloud Run restart or scale-to-zero resets the counter. Each instance has its own allowance, so this is a demo guardrail rather than a fixed budget.
- Typed questions are limited to **1,000 words**. Manual microphone mode allows **35 seconds per recording**. Automatic microphone mode uses the session timer.

For source deployments, the Dockerfile builds the frontend. Pass `--clear-base-image` when switching an existing buildpack service to this Dockerfile.

The jury demo is open through Sunday, 20 December 2026 (India time). At midnight into Monday, the dashboard shows the closure notice, and both direct lesson links and new voice sessions close as well.

## Tests

Run the acceptance and unit test suite (uses mocked Gemini Live sessions and makes no live API calls):

```bash
.venv/bin/python -m unittest discover -s tests -v
```
