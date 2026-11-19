"""Normalize provider-shaped model outputs into thinking / text / tool calls.

Shapes are described in docs/derived_schema.md. Never raises on bad input.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import orjson

SHAPES = ("anthropic", "openai_chat", "openai_responses", "gemini", "empty", "unknown")

_ANTHROPIC_BLOCK_TYPES = {
    "text",
    "thinking",
    "redacted_thinking",
    "tool_use",
    "server_tool_use",
    "tool_result",
    "image",
}
_RESPONSES_ITEM_TYPES = {
    "reasoning",
    "message",
    "function_call",
    "computer_call",
    "custom_tool_call",
    "web_search_call",
}


@dataclass
class Normalized:
    thinking: str = ""
    text: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    shape: str = "empty"


def _join(parts: list[str]) -> str:
    return "\n\n".join(p for p in parts if p)


def _parse_args(raw: Any) -> dict | str:
    """JSON-string arguments -> dict when they parse to an object, else the raw string."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            val = orjson.loads(raw)
        except orjson.JSONDecodeError:
            return raw
        return val if isinstance(val, dict) else raw
    if raw is None:
        return {}
    return orjson.dumps(raw).decode()


def _s(x: Any) -> str:
    return x if isinstance(x, str) else ""


def normalize_anthropic_blocks(blocks: Any) -> Normalized:
    """Anthropic `content`: a string or a list of content blocks."""
    out = Normalized(shape="anthropic")
    if isinstance(blocks, str):
        out.text = blocks
        return out
    if not isinstance(blocks, list):
        return out
    thinking, text = [], []
    for b in blocks:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "thinking":
            thinking.append(_s(b.get("thinking")))
        elif t == "text":
            text.append(_s(b.get("text")))
        elif t in ("tool_use", "server_tool_use"):
            out.tool_calls.append({"name": _s(b.get("name")), "args": _parse_args(b.get("input"))})
        # redacted_thinking carries only an encrypted blob: nothing to extract.
    out.thinking, out.text = _join(thinking), _join(text)
    return out


def _openai_chat(msg: dict) -> Normalized:
    out = Normalized(shape="openai_chat")
    content = msg.get("content")
    text: list[str] = []
    if isinstance(content, str):
        text.append(content)
    elif isinstance(content, list):
        text.extend(_s(p.get("text")) for p in content if isinstance(p, dict))
    if msg.get("refusal"):
        text.append(_s(msg.get("refusal")))
    out.text = _join(text)
    # Reasoning fields used by DeepSeek / OpenRouter-style chat completions.
    out.thinking = _join([_s(msg.get("reasoning_content")), _s(msg.get("reasoning"))])
    for tc in msg.get("tool_calls") or []:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
        out.tool_calls.append(
            {"name": _s(fn.get("name")), "args": _parse_args(fn.get("arguments"))}
        )
    return out


def _openai_responses(items: list) -> Normalized:
    out = Normalized(shape="openai_responses")
    thinking, text = [], []
    for it in items:
        if not isinstance(it, dict):
            continue
        t = it.get("type")
        if t == "reasoning":
            for s in it.get("summary") or []:
                if isinstance(s, dict):
                    thinking.append(_s(s.get("text")))
            for c in it.get("content") or []:
                if isinstance(c, dict):
                    thinking.append(_s(c.get("text")))
        elif t == "message":
            content = it.get("content")
            if isinstance(content, str):
                text.append(content)
            else:
                for c in content or []:
                    if isinstance(c, dict):
                        text.append(_s(c.get("text")) or _s(c.get("refusal")))
        elif t in ("function_call", "computer_call", "custom_tool_call"):
            if "arguments" in it:
                args = _parse_args(it.get("arguments"))
            elif "action" in it:
                args = _parse_args(it.get("action"))
            else:
                args = _parse_args(it.get("input"))
            name = _s(it.get("name")) or ("computer" if t == "computer_call" else "")
            out.tool_calls.append({"name": name, "args": args})
    out.thinking, out.text = _join(thinking), _join(text)
    return out


def _gemini(obj: dict) -> Normalized:
    out = Normalized(shape="gemini")
    thinking, text = [], []
    for cand in obj.get("candidates") or []:
        if not isinstance(cand, dict):
            continue
        content = cand.get("content") if isinstance(cand.get("content"), dict) else {}
        for p in content.get("parts") or []:
            if not isinstance(p, dict):
                continue
            if "functionCall" in p and isinstance(p["functionCall"], dict):
                fc = p["functionCall"]
                out.tool_calls.append(
                    {"name": _s(fc.get("name")), "args": _parse_args(fc.get("args"))}
                )
            elif "text" in p:
                (thinking if p.get("thought") is True else text).append(_s(p.get("text")))
    out.thinking, out.text = _join(thinking), _join(text)
    return out


def _claude_sdk_wrapper(obj: dict) -> Normalized:
    """Claude Code agent turns: {_sdkFormat, thinkingMessage, textMessage}, each an SDK entry."""
    blocks: list = []
    keys = ["thinkingMessage", "textMessage"]
    keys += sorted(k for k in obj if k.endswith("Message") and k not in keys)
    for k in keys:
        entry = obj.get(k)
        msg = entry.get("message") if isinstance(entry, dict) else None
        content = msg.get("content") if isinstance(msg, dict) else None
        if isinstance(content, list):
            blocks.extend(content)
    return normalize_anthropic_blocks(blocks)


def normalize_output(obj: Any) -> Normalized:
    try:
        return _normalize(obj)
    except Exception:  # noqa: BLE001 - garbage in must never crash ingest
        return Normalized(shape="unknown")


def _normalize(obj: Any) -> Normalized:
    if obj is None or obj == {} or obj == [] or obj == "":
        return Normalized(shape="empty")
    if isinstance(obj, list):
        types = {it.get("type") for it in obj if isinstance(it, dict)}
        if types & _RESPONSES_ITEM_TYPES:
            return _openai_responses(obj)
        if types and types <= _ANTHROPIC_BLOCK_TYPES:
            return normalize_anthropic_blocks(obj)
        return Normalized(shape="unknown")
    if not isinstance(obj, dict):
        return Normalized(shape="unknown")
    if "candidates" in obj or "promptFeedback" in obj:  # blocked replies have no candidates
        return _gemini(obj)
    if obj.get("_sdkFormat"):
        return _claude_sdk_wrapper(obj)
    if isinstance(obj.get("choices"), list) and obj["choices"]:
        msg = obj["choices"][0].get("message") if isinstance(obj["choices"][0], dict) else None
        return _openai_chat(msg) if isinstance(msg, dict) else Normalized(shape="unknown")
    if "tool_calls" in obj or "refusal" in obj:
        return _openai_chat(obj)
    content = obj.get("content")
    if obj.get("type") == "message" or isinstance(content, list):
        return normalize_anthropic_blocks(content)
    if "role" in obj and (content is None or isinstance(content, str)):
        return _openai_chat(obj)
    return Normalized(shape="unknown")
