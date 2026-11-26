"""Groq chat with a two-model fallback chain. Returns None when every model fails (evidence-only mode).

The API key is read from .env and never logged. `event(kind, **info)` lets the caller show live status.
"""
from __future__ import annotations

import json
import math
import os
import ssl
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import certifi

TLS = ssl.create_default_context(cafile=certifi.where())
TIMEOUT = 35            # seconds per call
MAX_PROMPT_CHARS = 12_000
MAX_RATE_WAIT = 15      # wait at most this long after a 429, else move to the next model
LAST = {"model": None, "latency_ms": None, "mode": None}  # read by the header status pill


def enabled() -> bool:
    return bool(os.getenv("LLM_API_KEY"))


def models() -> list[str]:
    return [m for m in (os.getenv("LLM_MODEL", "openai/gpt-oss-120b"), os.getenv("LLM_MODEL_FALLBACK", "openai/gpt-oss-20b")) if m]


def _post(model: str, prompt: str) -> dict:
    body = {
        "model": model, "messages": [{"role": "user", "content": prompt[:MAX_PROMPT_CHARS]}],
        "response_format": {"type": "json_object"}, "temperature": 0.1, "max_tokens": 2500,
    }
    if "gpt-oss" in model:
        body["reasoning_effort"] = "low"  # reasoning tokens count toward max_tokens
    request = Request(
        os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {os.getenv('LLM_API_KEY')}", "Content-Type": "application/json", "User-Agent": "FinCycle/1.0"},
    )
    with urlopen(request, timeout=TIMEOUT, context=TLS) as response:  # noqa: S310 - provider URL from .env
        return json.loads(json.loads(response.read())["choices"][0]["message"]["content"])


def chat_json(prompt: str, event=lambda kind, **info: None) -> tuple[dict | None, str]:
    """Try model A (retry once), then model B (retry once), then return (None, "evidence-only")."""
    if not enabled():
        LAST.update(model=None, mode="evidence-only")
        return None, "evidence-only"
    chain = models()
    for position, model in enumerate(chain):
        for attempt in range(2):
            event("calling", model=model, deadline=time.time() + TIMEOUT)
            started = time.time()
            try:
                data = _post(model, prompt)
                LAST.update(model=model, latency_ms=int((time.time() - started) * 1000), mode="online" if position == 0 else "fallback")
                return data, model
            except HTTPError as error:
                if error.code != 429:
                    event("error", model=model, detail=f"HTTP {error.code}")
                    continue
                wait = math.ceil(float(error.headers.get("retry-after") or 5))
                if attempt or wait > MAX_RATE_WAIT:
                    event("rate_limited", model=model, wait=0)
                    break
                event("rate_limited", model=model, wait=wait)
                time.sleep(wait)
            except (OSError, ValueError, KeyError, IndexError, TypeError) as error:  # timeout, network, bad JSON
                event("error", model=model, detail=type(error).__name__)
        if position + 1 < len(chain):
            event("fallback", model=chain[position + 1])
    LAST.update(model=None, mode="offline")
    event("evidence_only")
    return None, "evidence-only"
