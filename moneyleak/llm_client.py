"""Thin client for a local Ollama server plus robust JSON extraction helpers."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any


class OllamaError(Exception):
    """Raised when the Ollama server cannot be reached or returns an error."""


class JSONExtractionError(Exception):
    """Raised when a raw LLM response cannot be parsed into a JSON object."""


def ollama_generate(
    prompt: str,
    *,
    model: str,
    base_url: str = "http://localhost:11434",
    timeout: int = 30,
) -> str:
    """POST a single (non-streaming) generation request to a local Ollama server.

    Returns the ``"response"`` field of the parsed JSON reply. Raises
    :class:`OllamaError` on any transport error, timeout, or non-200 response.
    """
    url = f"{base_url.rstrip('/')}/api/generate"
    payload: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.0},
    }
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", response.getcode())
            body = response.read().decode("utf-8")
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        raise OllamaError(f"Ollama request failed: {reason}") from exc
    except (TimeoutError, OSError) as exc:
        raise OllamaError(f"Ollama request timed out: {exc}") from exc

    if status != 200:
        raise OllamaError(f"Ollama returned HTTP status {status}")

    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise OllamaError(f"Ollama returned invalid JSON: {exc}") from exc

    if not isinstance(parsed, dict) or "response" not in parsed:
        raise OllamaError("Ollama response did not contain a 'response' field")

    return parsed["response"]


def extract_json(raw_response: str) -> dict:
    """Extract a JSON object from a raw LLM text response.

    Handles markdown code fences and stray prose around the JSON. Raises
    :class:`JSONExtractionError` (loudly, with a snippet of the raw text) if no
    usable JSON object can be found.
    """
    text = raw_response.strip()

    # 1. Prefer content wrapped in triple-backtick fences.
    fence_matches = list(re.finditer(r"```[^\n]*\n?(.*?)```", text, re.DOTALL))
    if fence_matches:
        candidate = fence_matches[0].group(1).strip()
        if candidate:
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                # Fall through to brace-based extraction.
                pass

    # 2. Otherwise slice between the first '{' and the last '}'.
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = text[start : end + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    snippet = raw_response[:200]
    raise JSONExtractionError(
        f"Could not extract a JSON object from LLM response: {snippet!r}"
    )
