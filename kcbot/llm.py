"""Thin wrapper around the Claude API."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import TypeVar

import anthropic
from pydantic import BaseModel

from .config import MODEL

T = TypeVar("T", bound=BaseModel)

# Server-side fallback: if the main model declines a request, the API retries on a
# suitable substitute instead of returning an empty answer.
_FALLBACK = dict(betas=["server-side-fallback-2026-07-01"], fallbacks="default")


@lru_cache(maxsize=1)
def client() -> anthropic.Anthropic:
    return anthropic.Anthropic()  # reads ANTHROPIC_API_KEY


def structured(system: str, prompt: str, schema: type[T], effort: str = "medium", max_tokens: int = 16000) -> T:
    """One request whose answer is validated against a pydantic schema."""
    resp = client().beta.messages.parse(
        model=MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        output_format=schema,
        output_config={"effort": effort},
        **_FALLBACK,
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined the request: {resp.stop_details}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("Claude's answer hit max_tokens before finishing")
    return resp.parsed_output


def web_search_json(system: str, prompt: str, max_uses: int = 8) -> list[dict]:
    """Let Claude search the web, then return the JSON array it ends with."""
    messages: list[dict] = [{"role": "user", "content": prompt}]
    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": max_uses}]
    for _ in range(5):  # resume pause_turn a few times at most
        resp = client().beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=system,
            messages=messages,
            tools=tools,
            output_config={"effort": "medium"},
            **_FALLBACK,
        )
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})
    if resp.stop_reason == "refusal":
        return []
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    return extract_json_array(text)


def extract_json_array(text: str) -> list[dict]:
    """Return the last JSON array in text, or [] when there is none."""
    for match in reversed(list(re.finditer(r"\[[\s\S]*\]", text))):
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            continue
        if isinstance(data, list):
            return [d for d in data if isinstance(d, dict)]
    return []
