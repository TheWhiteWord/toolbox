"""Checks for the vision category — `python tests/test_vision.py`.
No Hermes, no network: the HTTP path is a stubbed chat() in the one place
it matters (payload construction is exercised through analyze())."""
from __future__ import annotations

import base64
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolbox.vision import vision  # noqa: E402
from toolbox.vision.tasks import TASKS  # noqa: E402
from toolbox.vision.tool import SCHEMA  # noqa: E402


def test_registry_shape():
    for task_id, t in TASKS.items():
        assert isinstance(t["description"], str) and t["description"], task_id
        assert len(t["prompt"]) > 100, task_id
        assert isinstance(t.get("thinking", False), bool), task_id
        assert isinstance(t.get("max_tokens", 2048), int), task_id


def test_schema_generated_from_registry():
    assert SCHEMA["parameters"]["properties"]["task"]["enum"] == list(TASKS)
    for task_id in TASKS:
        assert f"- {task_id}:" in SCHEMA["description"]


def _stub_chat(captured):
    def fake(base_url, model, messages, thinking, max_tokens, timeout=vision._TIMEOUT):
        captured.append({"model": model, "messages": messages,
                         "thinking": thinking, "max_tokens": max_tokens})
        return "STUB"
    return fake


def test_analyze_composes_prompt_and_images(tmp_path=None):
    captured = []
    real_chat = vision.chat
    vision.chat = _stub_chat(captured)
    img = Path("/tmp") / "tb_vision_test.png"
    # 1x1 PNG
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
        "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
    img.write_bytes(png)
    try:
        out = vision.analyze("http://x", "ocr_transcribe", [str(img)],
                             instruction="focus on the credit block")
        assert out == "STUB"
        call = captured[0]
        content = call["messages"][0]["content"]
        assert content[0]["type"] == "text"
        text = content[0]["text"]
        assert "Transcribe ALL text" in text
        assert text.endswith(
            "Additional instruction for this case: focus on the credit block")
        assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")
        assert call["thinking"] is False  # ocr default
    finally:
        vision.chat = real_chat
        img.unlink(missing_ok=True)


def test_analyze_unknown_task_lists_available():
    try:
        vision.analyze("http://x", "nope", ["a.png"])
    except vision.VisionError as exc:
        assert "nope" in str(exc)
        for task_id in TASKS:
            assert task_id in str(exc)
    else:
        raise AssertionError("expected VisionError")


def test_analyze_missing_image_raises():
    try:
        vision.analyze("http://x", "ocr_transcribe", ["/nonexistent/img.png"])
    except vision.VisionError as exc:
        assert "not found" in str(exc)
    else:
        raise AssertionError("expected VisionError")


def test_thinking_flag_reaches_payload():
    # Direct: thinking=False must add reasoning_effort:none in the real chat().
    # We test the real function's payload by monkeypatching urlopen.
    import urllib.request
    orig_urlopen = urllib.request.urlopen

    class FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    seen = {}

    def fake_urlopen(req, timeout=None):
        seen["payload"] = json.loads(req.data.decode())
        return FakeResp(json.dumps(
            {"choices": [{"message": {"content": "ok"},
                          "finish_reason": "stop"}]}).encode())

    urllib.request.urlopen = fake_urlopen
    try:
        vision.chat("http://x", "m", [{"role": "user", "content": "hi"}],
                    thinking=False, max_tokens=10)
        assert seen["payload"]["reasoning_effort"] == "none"
        vision.chat("http://x", "m", [{"role": "user", "content": "hi"}],
                    thinking=True, max_tokens=10)
        assert "reasoning_effort" not in seen["payload"]
    finally:
        urllib.request.urlopen = orig_urlopen


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
