"""
Optional LLM client (Gemini or Claude) over plain HTTPS — no SDK needed.

The tool works fully offline without any key. If GEMINI_API_KEY or
ANTHROPIC_API_KEY is set, the LLM is used as a *fallback* for:
  1. mapping messy ingredient names to catalog SKUs (constrained to a candidate list)
  2. parsing free-text chef instructions into structured headcount adjustments
Every LLM output is validated against the catalog / schema before use.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path


def _load_dotenv() -> None:
    """Minimal .env reader (no python-dotenv dependency). Real env vars win."""
    env = Path(__file__).resolve().parents[1] / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, val = line.split("=", 1)
            if val.strip() and key.strip() not in os.environ:
                os.environ[key.strip()] = val.strip().strip('"').strip("'")


_load_dotenv()


def provider() -> str | None:
    if os.getenv("GEMINI_API_KEY"):
        return "gemini"
    if os.getenv("ANTHROPIC_API_KEY"):
        return "claude"
    return None


def available() -> bool:
    return provider() is not None


def _extract_json(text: str):
    match = re.search(r"\{.*\}|\[.*\]", text, re.S)
    if not match:
        raise ValueError("No JSON in LLM response")
    return json.loads(match.group(0))


def ask_json(prompt: str, timeout: int = 30):
    """Send prompt, return parsed JSON. Raises on any failure (caller falls back)."""
    p = provider()
    if p == "gemini":
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            f"?key={os.environ['GEMINI_API_KEY']}"
        )
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
        }
        req = urllib.request.Request(
            url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read())
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return _extract_json(text)

    if p == "claude":
        model = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")
        body = {
            "model": model,
            "max_tokens": 1024,
            "temperature": 0,
            "messages": [{"role": "user", "content": prompt + "\n\nRespond with JSON only."}],
        }
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "x-api-key": os.environ["ANTHROPIC_API_KEY"],
                "anthropic-version": "2023-06-01",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read())
        return _extract_json(data["content"][0]["text"])

    raise RuntimeError("No LLM API key configured")
