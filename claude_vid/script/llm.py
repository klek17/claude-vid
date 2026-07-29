"""Minimal client for a local OpenAI-compatible chat endpoint.

Works against Ollama (`ollama serve`, base_url http://localhost:11434/v1)
and vLLM (`vllm serve <model>`, base_url http://localhost:8000/v1).
Only localhost/LAN endpoints are expected — nothing leaves the machine.
"""

from __future__ import annotations

import json
import re

import requests

from ..config import LLMConfig


class LLMError(RuntimeError):
    pass


def chat(cfg: LLMConfig, system: str, user: str, force_json: bool = True) -> str:
    payload = {
        "model": cfg.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_tokens,
    }
    if force_json:
        payload["response_format"] = {"type": "json_object"}
    try:
        response = requests.post(
            f"{cfg.base_url.rstrip('/')}/chat/completions",
            json=payload,
            timeout=cfg.timeout_s,
        )
    except requests.RequestException as exc:
        raise LLMError(
            f"Cannot reach local LLM at {cfg.base_url}. Is Ollama/vLLM running? ({exc})"
        ) from exc
    if response.status_code != 200:
        raise LLMError(f"LLM server returned {response.status_code}: {response.text[:500]}")
    try:
        return response.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError, ValueError) as exc:
        raise LLMError(f"Unexpected LLM response shape: {response.text[:500]}") from exc


def chat_json(cfg: LLMConfig, system: str, user: str) -> dict:
    """Chat and parse a JSON object out of the reply, tolerating code fences."""
    content = chat(cfg, system, user, force_json=True)
    text = content.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMError(f"LLM did not return JSON: {content[:300]}")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError(f"LLM returned invalid JSON: {exc}") from exc
