"""Synthetic provider for manual or automated browser smoke tests; never deploy this."""
import os
from types import SimpleNamespace
from unittest.mock import patch
import app as chalk
from test_live_bridge import FakeLiveSession

os.environ.setdefault("GEMINI_BACKEND", "developer")
os.environ.setdefault("GEMINI_API_KEY", "synthetic-only")
patch("google.genai.Client", side_effect=lambda *a, **k: SimpleNamespace(aio=SimpleNamespace(live=FakeLiveSession()))).start()
app = chalk.app
