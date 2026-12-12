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


def _with_models(models, fn):
    """Run *fn* with tool.list_vision_models stubbed; None = unreachable."""
    real = tool.list_vision_models
    if models is None:
        def stub(base_url):
            raise vision.VisionError("cannot list models from http://x: down")
    else:
        stub = lambda base_url: models  # noqa: E731 - local test stub
    tool.list_vision_models = stub
    try:
        return fn()
    finally:
        tool.list_vision_models = real


def test_schema_is_generated_from_registry():
    sch = tool.schema()
    assert sch["parameters"]["properties"]["task"]["enum"] == list(TASKS)
    for task_id in TASKS:
        assert f"- {task_id}:" in sch["description"]
    # the model is a user setting: the agent has no parameter for it
    assert "model" not in sch["parameters"]["properties"]


def test_manifest_offers_a_model_picker():
    """A dropdown needs a non-empty `choices` list: that is all Hermes reads."""
    import yaml
    manifest = Path(__file__).resolve().parents[1] / "toolbox/vision/plugin.yaml"
    spec = yaml.safe_load(manifest.read_text())["config_schema"]["vision_model"]
    choices = spec["choices"]
    assert isinstance(choices, list) and choices
    assert all(isinstance(c, str) and c.strip() for c in choices)
    # the auto-pick preference must be reachable from the picker
    assert vision.DEFAULT_MODEL in choices


def test_config_keys_avoid_the_reserved_core_roots():
    """`get_config` raises for a key starting with a core root, silently
    killing the setting (hermes_cli/plugins_state.py:14)."""
    import yaml
    reserved = {"model", "plugins", "security", "settings"}
    manifest = Path(__file__).resolve().parents[1] / "toolbox/vision/plugin.yaml"
    schema = yaml.safe_load(manifest.read_text())["config_schema"]
    assert not [k for k in schema if k.split(".")[0].lower() in reserved]


def test_schema_builds_without_any_network_call():
    """register() must not touch swap — conventions §3."""
    import urllib.request

    def boom(*a, **kw):
        raise AssertionError("schema() reached the network")

    orig = urllib.request.urlopen
    urllib.request.urlopen = boom
    try:
        assert tool.schema()["name"] == "vision_analyze_task"
    finally:
        urllib.request.urlopen = orig


def test_resolve_model_precedence():
    # the configured model is the one that runs
    assert _with_models(["cfg-v", "glm46v-vision"], lambda: tool.resolve_model(
        "http://x", "cfg-v")) == "cfg-v"
    # nothing asked, nothing configured: the known default if swap has it
    assert _with_models(["aaa-vision", "glm46v-vision"], lambda: tool.resolve_model(
        "http://x")) == "glm46v-vision"
    # nothing asked, and this machine has different models: first listed
    assert _with_models(["aaa-vision", "bbb-vision"], lambda: tool.resolve_model(
        "http://x")) == "aaa-vision"
    # no vision models reported at all: the constant, never ""
    assert _with_models([], lambda: tool.resolve_model("http://x")) == "glm46v-vision"


def test_resolve_model_refuses_non_vision_id_with_the_list():
    try:
        _with_models(["glm46v-vision", "qwen-35B-A3B"], lambda: tool.resolve_model(
            "http://x", "plain-chat"))
    except vision.VisionError as exc:
        assert "plain-chat" in str(exc)
        assert "glm46v-vision" in str(exc) and "qwen-35B-A3B" in str(exc)
    else:
        raise AssertionError("expected VisionError")


def test_resolve_model_never_blocks_when_listing_fails():
    # unreachable list: trust the configured id, else the constant
    assert _with_models(None, lambda: tool.resolve_model(
        "http://x", "cfg-v")) == "cfg-v"
    assert _with_models(None, lambda: tool.resolve_model("http://x")) == "glm46v-vision"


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


def test_handle_rejects_a_configured_non_vision_model():
    """A pinned model that stop being vision-capable must name the valid ones."""
    real_list, saved = tool.list_vision_models, tool._CONFIG_GETTER
    tool.list_vision_models = lambda base_url: ["glm46v-vision", "qwen-35B-A3B"]
    try:
        tool.bind_config(lambda key, default: {"vision_model": "plain-chat"}.get(key, default))
        out = json.loads(tool.handle({"task": "ocr_transcribe", "images": ["x.png"]}))
        assert "plain-chat" in out["error"]
        assert "glm46v-vision" in out["error"]
    finally:
        tool.list_vision_models, tool._CONFIG_GETTER = real_list, saved


def test_handle_proceeds_when_model_vision_capable():
    real_list, real_analyze = tool.list_vision_models, tool.analyze
    tool.list_vision_models = lambda base_url: ["glm46v-vision"]
    tool.analyze = lambda *a, **k: "STUB"
    try:
        out = json.loads(tool.handle({"task": "ocr_transcribe", "images": ["x.png"]}))
        assert out == {"task": "ocr_transcribe", "model": "glm46v-vision",
                       "text": "STUB"}
    finally:
        tool.list_vision_models, tool.analyze = real_list, real_analyze


def test_handle_proceeds_when_listing_fails():
    real_list, real_analyze = tool.list_vision_models, tool.analyze

    def boom(base_url):
        raise vision.VisionError("cannot list models from http://x: down")

    tool.list_vision_models = boom
    tool.analyze = lambda *a, **k: "STUB"
    try:
        out = json.loads(tool.handle({"task": "ocr_transcribe", "images": ["x.png"]}))
        assert out["model"] == "glm46v-vision"  # constant: no list to check
        assert out["text"] == "STUB"
    finally:
        tool.list_vision_models, tool.analyze = real_list, real_analyze


def test_config_resolves_without_hermes():
    saved = tool._CONFIG_GETTER
    try:
        tool.bind_config(None)
        cfg = tool._config()
        assert cfg["base_url"].startswith("http://")
        assert cfg["vision_model"] == ""  # unset stays unset: swap decides

        tool.bind_config(lambda key, default:
                         {"base_url": "http://remote:9/", "vision_model": "other-vision"}
                         .get(key, default))
        cfg = tool._config()
        assert cfg["base_url"] == "http://remote:9"   # trailing slash stripped
        assert cfg["vision_model"] == "other-vision"
    finally:
        tool.bind_config(saved)


def test_handle_ignores_a_model_argument():
    """The agent cannot pick a model; a stray one must not change the call."""
    real_analyze, saved = tool.analyze, tool._CONFIG_GETTER
    seen = {}
    tool.analyze = lambda base_url, task_id, images, **kw: seen.update(kw) or "STUB"
    try:
        _with_models(["glm46v-vision", "other-vision"], lambda: tool.handle(
            {"task": "ocr_transcribe", "images": ["x.png"], "model": "other-vision"}))
        assert seen["model"] == "glm46v-vision"
    finally:
        tool.analyze, tool._CONFIG_GETTER = real_analyze, saved


def test_handle_uses_the_configured_model():
    real_analyze, saved = tool.analyze, tool._CONFIG_GETTER
    seen = {}
    tool.analyze = lambda base_url, task_id, images, **kw: seen.update(kw) or "STUB"
    try:
        tool.bind_config(lambda key, default: {"vision_model": "qwen-35B-A3B"}.get(key, default))
        out = _with_models(["glm46v-vision", "qwen-35B-A3B"], lambda: json.loads(tool.handle(
            {"task": "ocr_transcribe", "images": ["x.png"]})))
        assert seen["model"] == "qwen-35B-A3B"
        assert out["model"] == "qwen-35B-A3B"
    finally:
        tool.analyze, tool._CONFIG_GETTER = real_analyze, saved


def test_handle_reports_the_model_it_used():
    real_analyze = tool.analyze
    tool.analyze = lambda *a, **k: "STUB"
    try:
        out = _with_models(["glm46v-vision"], lambda: json.loads(tool.handle(
            {"task": "ocr_transcribe", "images": ["x.png"]})))
        assert out["model"] == "glm46v-vision"
        assert out["task"] == "ocr_transcribe" and out["text"] == "STUB"
    finally:
        tool.analyze = real_analyze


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
