import { createLessonView } from "../frontend/lesson-ui.js";
const $ = (id) => document.getElementById(id);

const statusEl = $("status");
const transcriptEl = $("transcript");
const questionInput = $("question-input");
const sendBtn = $("send-btn");
const micBtn = $("mic");
const micLabel = micBtn.querySelector(".mic-label");
const freshBtn = $("fresh");
const askForm = $("ask-form");

const chartTitleEl = $("chart-title");
const chartCanvasEl = $("chart-canvas");

const mode = document.body.dataset.mode;
const chartEmptyEl = $("chart-empty");
const chartSurfaceEl = $("chart-surface");

let cfg = null;
let socket = null;
let connectPromise = null;
let audio = null;
let capture = null;
let stream = null;
let nextPlay = 0;
let recording = false;
let busy = false;
let micDenied = false;
let micTimeout = null;
let turnTimeout = null;
let framesSent = 0;
let recent = null;
let lastRole = null;
let sessionToken = 0;

function setStatus(text, isError = false) {
  statusEl.textContent = text;
  statusEl.dataset.error = isError ? "true" : "false";
}

function setControlsBusy(isBusy) {
  busy = isBusy;
  const configured = Boolean(cfg && cfg.voice_configured);
  sendBtn.disabled = !configured || isBusy;
  questionInput.disabled = !configured;
  micBtn.disabled = !configured || micDenied || (isBusy && !recording);
}

function appendLine(role, text, append = false) {
  if (!append || lastRole !== role || !recent) {
    const row = document.createElement("div");
    const title = document.createElement("b");
    row.className = "chat " + role;
    title.textContent = role === "learner" ? mode : "Chalk Monitor";
    recent = document.createElement("span");
    row.append(title, recent);
    transcriptEl.append(row);
  }
  recent.textContent += text;
  lastRole = role;
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

const lessonView = createLessonView(
  chartSurfaceEl,
  (surfaceId, values) => {
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "a2ui-state", surfaceId, values }));
    }
  },
  (action, values) => {
    if (socket?.readyState !== WebSocket.OPEN) {
      setStatus("Ask a question to open a new lesson before checking.", true);
      return;
    }
    if (recording && !cfg?.auto_vad) {
      setStatus("Finish speaking before checking the lesson.", true);
      return;
    }
    if (busy) return;
    initAudioPlayback();
    recent = lastRole = null;
    socket.send(JSON.stringify({
      type: "a2ui-action", surfaceId: action.surfaceId, name: action.name, values,
    }));
    setControlsBusy(true);
    setStatus("Chalk Monitor is checking the lesson.");
    turnTimeout = setTimeout(() => {
      setControlsBusy(false);
      setStatus("No response received yet. Try checking again.", true);
    }, 18000);
  },
);

function clearChart() {
  lessonView.clear();
  chartTitleEl.textContent = "Whiteboard";
  chartEmptyEl.hidden = false;
  chartEmptyEl.textContent = chartEmptyEl.dataset.prompt;
  chartCanvasEl.classList.remove("has-lesson");
}

function renderLesson({ title, messages }) {
  try {
    lessonView.show(messages);
    chartTitleEl.textContent = title;
    chartEmptyEl.hidden = true;
    chartCanvasEl.classList.add("has-lesson");
    chartCanvasEl.scrollTop = 0;
    clearTimeout(turnTimeout);
    if (!recording) {
      const ready = () => {
        setControlsBusy(false);
        setStatus("Lesson ready. Ask a follow-up question.");
      };
      if (busy) turnTimeout = setTimeout(ready, 18000);
      else ready();
    }
  } catch (error) {
    clearChart();
    chartEmptyEl.textContent = "This classroom lesson could not be displayed.";
    console.error("A2UI lesson failed to render", error);
  }
}

function initAudioPlayback() {
  if (!window.AudioContext) return;
  if (!audio) audio = new AudioContext();
  if (audio.state === "suspended") audio.resume().catch(() => {});
}

function playPcm(bytes) {
  if (!audio || bytes.byteLength % 2) return;
  const data = new DataView(bytes);
  const buffer = audio.createBuffer(1, bytes.byteLength / 2, 24000);
  const samples = buffer.getChannelData(0);
  for (let i = 0; i < samples.length; i++) samples[i] = data.getInt16(i * 2, true) / 32768;
  const node = audio.createBufferSource();
  node.buffer = buffer;
  node.connect(audio.destination);
  nextPlay = Math.max(nextPlay, audio.currentTime + 0.04);
  node.start(nextPlay);
  nextPlay += buffer.duration;
}

function resetSession(message = "Ready. Type a question or tap Speak.") {
  sessionToken++;
  clearTimeout(micTimeout);
  clearTimeout(turnTimeout);
  recording = false;
  connectPromise = null;
  capture?.disconnect();
  capture = null;
  stream?.getTracks().forEach((t) => t.stop());
  stream = null;
  if (audio && audio.state !== "closed") audio.close().catch(() => {});
  audio = null;
  nextPlay = 0;
  if (socket) {
    socket.onclose = null;
    socket.close();
    socket = null;
  }
  micLabel.textContent = micDenied ? "Mic denied" : "Speak";
  micBtn.classList.remove("recording");
  micBtn.setAttribute("aria-pressed", "false");
  setControlsBusy(false);
  if (cfg && cfg.voice_configured) setStatus(message, false);
}

async function ensureSession() {
  if (socket && socket.readyState === WebSocket.OPEN) return;
  if (connectPromise) return connectPromise;

  const token = sessionToken;
  connectPromise = new Promise((resolve, reject) => {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(proto + "//" + location.host + (mode === "Student" ? "/ws/student" : "/ws/voice"));
    ws.binaryType = "arraybuffer";
    socket = ws;

    const timer = setTimeout(() => {
      if (token !== sessionToken) return;
      resetSession();
      setStatus("Timed out connecting to Gemini Live. Check your network and credentials.", true);
      reject(new Error("Connection timeout"));
    }, 14000);

    ws.onopen = () => {
      ws.send("{}");
    };

    ws.onmessage = ({ data }) => {
      if (token !== sessionToken) return;
      if (typeof data !== "string") {
        clearTimeout(turnTimeout);
        playPcm(data);
        return;
      }
      const msg = JSON.parse(data);
      if (msg.type === "ready") {
        clearTimeout(timer);
        clearChart();
        resolve();
      } else if (msg.type === "demo-closed") {
        location.replace("/");
      } else if (msg.type === "error") {
        clearTimeout(timer);
        clearTimeout(turnTimeout);
        resetSession();
        setStatus(msg.message || "Gemini Live error.", true);
        reject(new Error(msg.message || "Gemini Live error"));
      } else if (msg.type === "input-error") {
        clearTimeout(turnTimeout);
        setControlsBusy(false);
        setStatus(msg.message, true);
      } else if (msg.type === "a2ui") {
        renderLesson(msg);
      } else if (msg.type === "learner" || msg.type === "coach") {
        clearTimeout(turnTimeout);
        appendLine(msg.type, msg.text, true);
      } else if (msg.type === "turn-complete") {
        clearTimeout(turnTimeout);
        const delay = Math.max(0, (nextPlay - (audio?.currentTime || 0)) * 1000 + 80);
        setTimeout(() => {
          if (token !== sessionToken) return;
          setControlsBusy(false);
          if (recording && cfg?.auto_vad) {
            setStatus("Mic is live — speak your follow-up anytime.", false);
          } else {
            setStatus(micDenied ? "Type your next question below." : "Ready for your follow-up question.", false);
          }
        }, delay);
      }
    };

    ws.onclose = () => {
      clearTimeout(timer);
      clearTimeout(turnTimeout);
      if (token === sessionToken) {
        const wasConnecting = connectPromise !== null;
        resetSession();
        if (wasConnecting) {
          setStatus("Voice connection closed.", true);
          reject(new Error("Connection closed"));
        } else {
          setStatus("Session ended. Ask a question or tap Speak to start again.", false);
        }
      }
    };
  }).finally(() => {
    connectPromise = null;
  });

  return connectPromise;
}

async function ensureMic() {
  if (stream && capture) return;
  if (!navigator.mediaDevices || !window.AudioContext) {
    throw new Error("Microphone access requires HTTPS or localhost. You can still type your question below.");
  }
  initAudioPlayback();
  const currentStream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
  });
  stream = currentStream;
  await audio.audioWorklet.addModule("/static/pcm.js");
  capture = new AudioWorkletNode(audio, "pcm-chalk");
  const silent = audio.createGain();
  silent.gain.value = 0;
  audio.createMediaStreamSource(stream).connect(capture).connect(silent).connect(audio.destination);
  capture.port.onmessage = ({ data }) => {
    if (recording && socket?.readyState === WebSocket.OPEN && socket.bufferedAmount < 128000) {
      socket.send(data);
      framesSent++;
    }
  };
}

function micStop(limitReached = false) {
  if (!recording) return;
  clearTimeout(micTimeout);
  recording = false;
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send("stop");
  }
  micLabel.textContent = "Speak";
  micBtn.classList.remove("recording");
  micBtn.setAttribute("aria-pressed", "false");
  if (cfg && cfg.auto_vad) {
    setControlsBusy(false);
    setStatus("Microphone muted. Tap Speak to resume or type below.", false);
    return;
  }
  setControlsBusy(true);
  setStatus(limitReached
    ? `The ${cfg.manual_mic_seconds}-second demo recording limit was reached. Finishing your question…`
    : framesSent ? "Chalk Monitor is answering…" : "Waiting for response…");
  turnTimeout = setTimeout(() => {
    setControlsBusy(false);
    setStatus("No response received yet. Try again or Start fresh.", true);
  }, 18000);
}

async function toggleMic() {
  if (!cfg || !cfg.voice_configured) return;
  if (recording) {
    micStop();
    return;
  }
  if (busy) return;
  setControlsBusy(true);
  setStatus("Starting microphone…", false);
  try {
    await ensureMic();
    await ensureSession();
    recent = lastRole = null;
    framesSent = 0;
    recording = true;
    socket.send("start");
    micBtn.disabled = false;
    micBtn.classList.add("recording");
    micBtn.setAttribute("aria-pressed", "true");
    if (cfg.auto_vad) {
      setControlsBusy(false);
      micLabel.textContent = "Mute mic";
      setStatus("Mic is live — just speak naturally in Kannada or English.", false);
    } else {
      micLabel.textContent = "Done speaking";
      setStatus("Listening… tap Done speaking when you finish.", false);
      micTimeout = setTimeout(() => micStop(true), cfg.manual_mic_seconds * 1000);
    }
  } catch (e) {
    recording = false;
    setControlsBusy(false);
    if (e.name === "NotAllowedError" || e.name === "PermissionDeniedError") {
      micDenied = true;
      micBtn.disabled = true;
      micLabel.textContent = "Mic denied";
      setStatus("Microphone access denied. You can still type your question below.", true);
    } else {
      setStatus(e.message || "Could not start microphone. You can still type your question below.", true);
    }
  }
}

askForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!cfg || !cfg.voice_configured || busy || recording) return;
  const text = questionInput.value.trim();
  if (!text) return;
  if (text.split(/\s+/u).length > cfg.question_word_cap) {
    setStatus(`Demo limit: ${cfg.question_word_cap.toLocaleString()} words per typed question. Shorten your question and try again.`, true);
    return;
  }
  initAudioPlayback();
  setControlsBusy(true);
  setStatus("Sending question…", false);
  try {
    await ensureSession();
    recent = lastRole = null;
    appendLine("learner", text);
    questionInput.value = "";
    socket.send(JSON.stringify({ type: "text", text }));
    setStatus("Chalk Monitor is answering…", false);
    turnTimeout = setTimeout(() => {
      setControlsBusy(false);
      setStatus("No response received yet. Try again or Start fresh.", true);
    }, 18000);
  } catch (e) {
    setControlsBusy(false);
    setStatus(e.message || "Could not send question.", true);
  }
});

micBtn.addEventListener("click", toggleMic);

freshBtn.addEventListener("click", () => {
  transcriptEl.replaceChildren();
  clearChart();
  recent = lastRole = null;
  resetSession("Started fresh. Type a question or tap Speak.");
});

window.addEventListener("pagehide", () => resetSession());

(async () => {
  try {
    const r = await fetch("/api/config", { cache: "no-store" });
    cfg = await r.json();
    if (cfg.status === "demo_closed") {
      location.replace("/");
    } else if (cfg.voice_configured) {
      setControlsBusy(false);
      setStatus("Ready. Type a question or tap Speak.", false);
    } else {
      setControlsBusy(false);
      setStatus(cfg.message || "Gemini Live is not configured.", true);
    }
  } catch {
    setStatus("Could not load server configuration.", true);
  }
})();
