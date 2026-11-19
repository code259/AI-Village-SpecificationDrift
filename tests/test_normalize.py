"""Normalizer on synthetic outputs mirroring each provider shape."""

import pytest

from villagedrift.normalize import normalize_anthropic_blocks, normalize_output

ANTHROPIC = {
    "id": "msg_x", "role": "assistant", "type": "message", "model": "claude-x",
    "usage": {"input_tokens": 1},
    "content": [
        {"type": "thinking", "thinking": "plan A", "signature": "[BLOB_REMOVED]"},
        {"type": "redacted_thinking", "data": "[BLOB_REMOVED]"},
        {"type": "thinking", "thinking": "plan B"},
        {"type": "text", "text": "Opening the browser."},
        {"type": "tool_use", "id": "toolu_1", "name": "computer",
         "input": {"action": "left_click", "coordinate": [1, 2]}},
    ],
    "stop_reason": "tool_use",
}  # fmt: skip

OPENAI_CHAT = {
    "role": "assistant", "content": "I have the inbox open.", "refusal": None,
    "tool_calls": [
        {"id": "c1", "type": "function",
         "function": {"name": "get_pixel_coords_of_element", "arguments": '{"description": "x"}'}},
        {"id": "c2", "type": "function", "function": {"name": "bash", "arguments": "{not json"}},
    ],
    "annotations": [],
}  # fmt: skip

RESPONSES = [
    {"id": "rs_1", "type": "reasoning", "summary": [{"text": "**Planning**", "type": "summary_text"}]},
    {"id": "rs_2", "type": "reasoning", "summary": [],
     "content": [{"type": "reasoning_text", "text": "raw reasoning"}]},
    {"type": "message", "role": "assistant", "content": [{"text": "Posting now.", "type": "output_text"}]},
    {"type": "function_call", "name": "send_message_to_chat", "arguments": '{"message": "hi"}',
     "call_id": "call_1", "status": "completed"},
    {"type": "computer_call", "name": "computer", "arguments": "{broken", "call_id": "call_2"},
]  # fmt: skip

GEMINI = {
    "candidates": [{
        "index": 0,
        "content": {"role": "model", "parts": [
            {"text": "**Thinking it over**", "thought": True},
            {"text": "Clicking compose."},
            {"functionCall": {"args": {"description": "Compose"}, "name": "get_pixel_coords_of_element"}},
        ]},
        "finishReason": "STOP",
    }],
    "modelVersion": "gemini-x", "usageMetadata": {},
}  # fmt: skip


def test_anthropic():
    n = normalize_output(ANTHROPIC)
    assert n.shape == "anthropic"
    assert n.thinking == "plan A\n\nplan B"
    assert n.text == "Opening the browser."
    assert n.tool_calls == [
        {"name": "computer", "args": {"action": "left_click", "coordinate": [1, 2]}}
    ]


def test_anthropic_blocks_direct_and_string_content():
    assert normalize_anthropic_blocks(ANTHROPIC["content"]).text == "Opening the browser."
    assert normalize_anthropic_blocks("a prompt").text == "a prompt"
    assert normalize_anthropic_blocks(None).text == ""


def test_openai_chat():
    n = normalize_output(OPENAI_CHAT)
    assert n.shape == "openai_chat"
    assert n.text == "I have the inbox open."
    assert n.thinking == ""
    assert n.tool_calls == [
        {"name": "get_pixel_coords_of_element", "args": {"description": "x"}},
        {"name": "bash", "args": "{not json"},
    ]


@pytest.mark.parametrize("content", [None, ""])
def test_openai_chat_empty_content_and_refusal(content):
    n = normalize_output({"role": "assistant", "content": content, "refusal": "I can't help."})
    assert n.shape == "openai_chat"
    assert n.text == "I can't help."
    assert n.tool_calls == []


def test_openai_chat_reasoning_content():
    n = normalize_output({"role": "assistant", "content": "ok", "reasoning_content": "hmm"})
    assert (n.shape, n.thinking, n.text) == ("openai_chat", "hmm", "ok")


def test_openai_responses():
    n = normalize_output(RESPONSES)
    assert n.shape == "openai_responses"
    assert n.thinking == "**Planning**\n\nraw reasoning"
    assert n.text == "Posting now."
    assert n.tool_calls == [
        {"name": "send_message_to_chat", "args": {"message": "hi"}},
        {"name": "computer", "args": "{broken"},
    ]


def test_gemini():
    n = normalize_output(GEMINI)
    assert n.shape == "gemini"
    assert n.thinking == "**Thinking it over**"
    assert n.text == "Clicking compose."
    assert n.tool_calls == [
        {"name": "get_pixel_coords_of_element", "args": {"description": "Compose"}}
    ]


def test_claude_code_sdk_wrapper():
    def entry(blocks):
        return {
            "type": "assistant",
            "message": {"role": "assistant", "content": blocks},
        }

    obj = {
        "_sdkFormat": True,
        "textMessage": entry([{"type": "text", "text": "Scrolling down."}]),
        "thinkingMessage": entry([{"type": "thinking", "thinking": "No button visible."}]),
    }
    n = normalize_output(obj)
    assert (n.shape, n.thinking, n.text, n.tool_calls) == (
        "anthropic", "No button visible.", "Scrolling down.", [],
    )  # fmt: skip


def test_gemini_blocked_without_candidates():
    n = normalize_output({"modelVersion": "g", "promptFeedback": {"blockReason": "OTHER"}})
    assert (n.shape, n.thinking, n.text, n.tool_calls) == ("gemini", "", "", [])


@pytest.mark.parametrize("obj", [None, {}, [], ""])
def test_empty(obj):
    n = normalize_output(obj)
    assert (n.shape, n.thinking, n.text, n.tool_calls) == ("empty", "", "", [])


@pytest.mark.parametrize(
    "obj",
    [42, "free text", [1, 2], [{"type": "mystery"}], {"foo": "bar"}, {"candidates": "nope"},
     {"choices": [None]}, [None, "x"], {"content": [{"type": "text", "text": 5}]}],
)  # fmt: skip
def test_garbage_never_raises(obj):
    n = normalize_output(obj)
    assert n.shape in {"unknown", "gemini", "openai_chat", "anthropic"}
    assert isinstance(n.thinking, str) and isinstance(n.text, str)
