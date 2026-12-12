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
from toolbox.vision import tool  # noqa: E402
from toolbox.vision.tasks import TASKS  # noqa: E402


def test_registry_shape():
    for task_id, t in TASKS.items():
        assert isinstance(t["description"], str) and t["description"], task_id
        assert len(t["prompt"]) > 100, task_id
        assert isinstance(t.get("thinking", False), bool), task_id
        assert isinstance(t.get("max_tokens", 2048), int), task_id


def _schema_with(models):
    """schema() under a stubbed live model list."""
    real_list = tool.list_vision_models
    if models is None:  # listing unreachable
        def stub(base_url):
            raise vision.VisionError("cannot list models from http://x: down")
    else:
        stub = lambda base_url: models  # noqa: E731 - local test stub
    tool.list_vision_models = stub
    try:
        return tool.schema()
    finally:
        tool.list_vision_models = real_list


def test_schema_generated_from_registry():
    sch = _schema_with([])
    assert sch["parameters"]["properties"]["task"]["enum"] == list(TASKS)
    for task_id in TASKS:
        assert f"- {task_id}:" in sch["description"]
    # empty live list -> plain string model param, no enum
    model_prop = sch["parameters"]["properties"]["model"]
    assert model_prop["type"] == "string"
    assert "enum" not in model_prop and "default" not in model_prop


def test_schema_model_enum_from_live_list():
    cfg = tool._config()
    models = ["b-model", "a-model", cfg["model"]]
    sch = _schema_with(models)
    model_prop = sch["parameters"]["properties"]["model"]
    assert model_prop["enum"] == models  # as list_vision_models returned it
    assert model_prop["default"] == cfg["model"]
    assert cfg["model"] in model_prop["description"]


def test_schema_model_enum_without_config_default():
    # default not among the live ids: enum stays the live list, no default key
    sch = _schema_with(["a-model", "b-model"])
    model_prop = sch["parameters"]["properties"]["model"]
    assert model_prop["enum"] == ["a-model", "b-model"]
    assert "default" not in model_prop


def test_schema_model_plain_when_listing_fails():
    sch = _schema_with(None)
    model_prop = sch["parameters"]["properties"]["model"]
    assert "enum" not in model_prop and "default" not in model_prop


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


def test_list_models_tool_removed():
    # the separate list tool is gone: the analyze tool's schema carries the ids
    assert not hasattr(tool, "SCHEMA_MODELS") and not hasattr(tool, "handle_models")


class _FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_list_vision_models_filters_by_metadata():
    import urllib.request

    payload = {"data": [
        {"id": "glm46v-vision", "meta": {"llamaswap": {"kind": "vision"}}},
        {"id": "qwen-35B-A3B", "meta": {"llamaswap": {"kind": "chat", "vision": True}}},
        {"id": "plain-chat", "meta": {"llamaswap": {"kind": "chat"}}},
        {"id": "no-meta"},
        {"id": "", "meta": {"llamaswap": {"kind": "vision"}}},
    ]}
    orig = urllib.request.urlopen
    urllib.request.urlopen = lambda req, timeout=None: _FakeResp(
        json.dumps(payload).encode())
    try:
        assert vision.list_vision_models("http://x") == [
            "glm46v-vision", "qwen-35B-A3B"]
    finally:
        urllib.request.urlopen = orig


def test_list_vision_models_unreachable_raises():
    import urllib.request

    def fake(req, timeout=None):
        raise OSError("connection refused")

    orig = urllib.request.urlopen
    urllib.request.urlopen = fake
    try:
        vision.list_vision_models("http://x")
    except vision.VisionError as exc:
        assert "cannot list models" in str(exc)
    else:
        raise AssertionError("expected VisionError")
    finally:
        urllib.request.urlopen = orig


def test_handle_rejects_non_vision_model():
    real_list = tool.list_vision_models
    tool.list_vision_models = lambda base_url: ["glm46v-vision", "qwen-35B-A3B"]
    try:
        out = json.loads(tool.handle(
            {"task": "ocr_transcribe", "images": ["x.png"], "model": "plain-chat"}))
        assert "plain-chat" in out["error"]
        assert "glm46v-vision" in out["error"]
    finally:
        tool.list_vision_models = real_list


def test_handle_proceeds_when_model_vision_capable():
    real_list, real_analyze = tool.list_vision_models, tool.analyze
    tool.list_vision_models = lambda base_url: ["glm46v-vision"]
    tool.analyze = lambda *a, **k: "STUB"
    try:
        out = json.loads(tool.handle({"task": "ocr_transcribe", "images": ["x.png"]}))
        assert out == {"task": "ocr_transcribe", "text": "STUB"}
    finally:
        tool.list_vision_models, tool.analyze = real_list, real_analyze


def test_handle_proceeds_when_listing_fails():
    real_list, real_analyze = tool.list_vision_models, tool.analyze

    def boom(base_url):
        raise vision.VisionError("cannot list models from http://x: down")

    tool.list_vision_models = boom
    tool.analyze = lambda *a, **k: "STUB"
    try:
        out = json.loads(tool.handle(
            {"task": "ocr_transcribe", "images": ["x.png"], "model": "anything"}))
        assert out == {"task": "ocr_transcribe", "text": "STUB"}
    finally:
        tool.list_vision_models, tool.analyze = real_list, real_analyze


def test_config_resolves_without_hermes():
    saved = tool._CONFIG_GETTER
    try:
        tool.bind_config(None)
        cfg = tool._config()
        assert cfg["base_url"].startswith("http://")
        assert cfg["model"] == "glm46v-vision"

        tool.bind_config(lambda key, default:
                         {"base_url": "http://remote:9/", "model": ""}.get(key, default))
        cfg = tool._config()
        assert cfg["base_url"] == "http://remote:9"   # trailing slash stripped
        assert cfg["model"] == "glm46v-vision"        # empty -> default, not ""
    finally:
        tool.bind_config(saved)


def test_schema_uses_the_configured_default_model():
    real_list = tool.list_vision_models
    saved = tool._CONFIG_GETTER
    tool.list_vision_models = lambda base_url: ["glm46v-vision", "other-vision"]
    try:
        tool.bind_config(lambda key, default:
                         {"model": "other-vision"}.get(key, default))
        prop = tool.schema()["parameters"]["properties"]["model"]
        assert prop["default"] == "other-vision"
        assert prop["enum"] == ["glm46v-vision", "other-vision"]
        assert "other-vision" in prop["description"]
    finally:
        tool.list_vision_models = real_list
        tool.bind_config(saved)


def test_every_task_has_a_prompt_and_sampling_defaults():
    from toolbox.vision.tasks import TASKS
    for task_id, task in TASKS.items():
        assert task["description"], task_id
        assert len(task["prompt"]) > 100, task_id
        assert isinstance(task["thinking"], bool), task_id
        assert isinstance(task["max_tokens"], int) and task["max_tokens"] > 0, task_id


def test_handle_refuses_missing_inputs_with_actionable_text():
    """Indexing args would surface a bare "'images'" to the agent."""
    real_list = tool.list_vision_models
    tool.list_vision_models = lambda base_url: ["glm46v-vision"]
    try:
        import json as _json
        out = _json.loads(tool.handle({"task": "ocr_transcribe"}))
        assert "images is required" in out["error"]
        out = _json.loads(tool.handle({"images": ["/tmp/a.png"]}))
        assert "task is required" in out["error"]
        out = _json.loads(tool.handle({"task": "ocr_transcribe", "images": []}))
        assert "images is required" in out["error"]
    finally:
        tool.list_vision_models = real_list


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
