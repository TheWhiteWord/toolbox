"""Checks for the ComfyUI VRAM guard transport — `python tests/test_comfy.py`.

No Hermes, no network: HTTP goes through a stubbed `urllib.request.urlopen`,
same harness as `test_utils.py`. Every D4 case has a row: local brain,
cloud brain + CPU complements, swap down, and the heavy-tool matching for
both render routes (MCP tools and command-launched scripts).
"""
from __future__ import annotations

import io
import json
import os
import sys
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolbox.utils import comfy  # noqa: E402


class _Resp(io.BytesIO):
    """Minimal urlopen response: context manager, .status."""

    def __init__(self, body: bytes, status: int = 200):
        super().__init__(body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Unreachable(Exception):
    """Raised by the stub to simulate a dead endpoint."""


@contextmanager
def _stub_urlopen(handler):
    """Patch urlopen; yields the list of requests seen."""
    seen: list = []
    real = urllib.request.urlopen

    def fake(req, timeout=None):
        seen.append(req)
        return handler(req, timeout)

    urllib.request.urlopen = fake
    try:
        yield seen
    finally:
        urllib.request.urlopen = real


def _swap_handler(running_fn):
    """A swap that answers `/running` from *running_fn* and accepts unloads."""
    unloaded: list[str] = []

    def handler(req, timeout):
        url = req.full_url
        if url.endswith("/running"):
            body = json.dumps({"running": [
                {"model": m, "state": "ready"} for m in running_fn(unloaded)]})
            return _Resp(body.encode())
        if "/api/models/unload/" in url:
            unloaded.append(url.rsplit("/", 1)[-1])
            return _Resp(b"OK")
        raise AssertionError(f"unexpected swap call: {url}")

    return handler


# --- base URL precedence -----------------------------------------------------

def test_base_urls_prefer_setting_then_env_then_default():
    saved = {k: os.environ.get(k) for k in comfy.SWAP_BASE_ENV + comfy.COMFY_BASE_ENV}
    try:
        for k in saved:
            os.environ.pop(k, None)
        assert comfy.swap_base_url() == comfy.DEFAULT_SWAP_BASE
        assert comfy.comfy_base_url() == comfy.DEFAULT_COMFY_BASE

        os.environ["SWAP_AUDIO_BASE_URL"] = "http://legacy:9/"
        assert comfy.swap_base_url() == "http://legacy:9"
        os.environ["SWAP_BASE_URL"] = "http://current:7/"
        assert comfy.swap_base_url() == "http://current:7"

        os.environ["COMFYUI_URL"] = "http://mc:1/"
        assert comfy.comfy_base_url() == "http://mc:1"
        os.environ["COMFY_BASE_URL"] = "http://tb:2/"
        assert comfy.comfy_base_url() == "http://tb:2"

        assert comfy.swap_base_url("http://set:3/") == "http://set:3"
        assert comfy.swap_base_url("http://set:3/").endswith("3/") is False  # rstrip
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


# --- probe -------------------------------------------------------------------

def test_probe_lists_running_models_including_starting():
    body = {"running": [
        {"model": "qwen-27B-Q2", "state": "ready"},
        {"model": "glm46v-vision", "state": "starting"},
    ]}
    with _stub_urlopen(lambda req, t: _Resp(json.dumps(body).encode())):
        assert comfy.probe("http://swap") == ["qwen-27B-Q2", "glm46v-vision"]


def test_probe_idle_swap_is_empty_list_not_none():
    with _stub_urlopen(lambda req, t: _Resp(b'{"running": []}')):
        assert comfy.probe("http://swap") == []


def test_probe_unreachable_or_garbage_is_none():
    def dead(req, t):
        raise _Unreachable("connection refused")

    with _stub_urlopen(dead):
        assert comfy.probe("http://swap") is None
    with _stub_urlopen(lambda req, t: _Resp(b"not json at all")):
        assert comfy.probe("http://swap") is None
    with _stub_urlopen(lambda req, t: _Resp(b'{"running": "busy"}')):
        assert comfy.probe("http://swap") is None


# --- prepare: the D4 case table ---------------------------------------------

def test_prepare_local_brain_unloads_gpu_models():
    """A running GPU model is VRAM-holding by definition: unload it."""
    with _stub_urlopen(_swap_handler(lambda unloaded:
            [] if unloaded else ["qwen-27B-Q2", "pocket_tts"])) as seen:
        report = comfy.prepare("http://swap", timeout_s=5)
    assert report is not None
    assert report["requested"] == ["qwen-27B-Q2"]  # pocket_tts spared
    assert report["cleared"] is True
    assert report["remaining"] == []
    posts = [r.full_url for r in seen if "/api/models/unload/" in r.full_url]
    assert posts == ["http://swap/api/models/unload/qwen-27B-Q2"]


def test_prepare_cloud_brain_with_cpu_complements_is_inert():
    """The user's scenario: swap up, only pocket_tts/embedding-class models,
    brain in the cloud. Nothing was unloaded, so no free is owed later."""
    with _stub_urlopen(_swap_handler(lambda unloaded: ["pocket_tts"])) as seen:
        report = comfy.prepare("http://swap")
    assert report is None
    assert not [r for r in seen if "/api/models/unload/" in r.full_url]


def test_prepare_swap_down_is_inert():
    def dead(req, t):
        raise _Unreachable("down")

    with _stub_urlopen(dead) as seen:
        assert comfy.prepare("http://swap") is None
    assert len(seen) == 1  # the probe, nothing else


def test_prepare_spare_list_is_configurable():
    """embedding is spared only when the caller says so (D4 knob)."""
    with _stub_urlopen(_swap_handler(lambda unloaded:
            [] if unloaded else ["embedding"])):
        report = comfy.prepare("http://swap")  # not in the default spare list
    assert report is not None and report["requested"] == ["embedding"]
    with _stub_urlopen(_swap_handler(lambda unloaded:
            [] if unloaded else ["embedding"])):
        report = comfy.prepare("http://swap",
                               spare_models=comfy.DEFAULT_SPARE_MODELS + ("embedding",))
    assert report is None  # extended spare list: inert, no free owed


# --- unload: fail-open semantics ---------------------------------------------

def test_unload_polls_until_models_settle():
    """The unload POST is non-blocking; the poll loop waits for /running."""
    with _stub_urlopen(_swap_handler(lambda unloaded:
            [] if unloaded else ["qwen-27B-Q2"])):
        report = comfy.unload("http://swap", ["qwen-27B-Q2"], timeout_s=5)
    assert report["cleared"] is True
    assert report["requested"] == ["qwen-27B-Q2"]
    assert report["errors"] == []


def test_unload_times_out_fail_open_with_remaining():
    """A model that never leaves is reported, never raised."""
    with _stub_urlopen(_swap_handler(lambda unloaded: ["qwen-27B-Q2"])):
        report = comfy.unload("http://swap", ["qwen-27B-Q2"], timeout_s=0.3)
    assert report["cleared"] is False
    assert report["remaining"] == ["qwen-27B-Q2"]
    assert report["elapsed_s"] >= 0.3


def test_unload_records_failed_posts_and_continues():
    def handler(req, t):
        url = req.full_url
        if "/api/models/unload/" in url:
            raise urllib.error.HTTPError(url, 500, "boom", {}, io.BytesIO(b""))
        return _Resp(json.dumps({"running": [
            {"model": "qwen-27B-Q2", "state": "ready"},
            {"model": "glm46v-vision", "state": "ready"},
        ]}).encode())

    with _stub_urlopen(handler):
        report = comfy.unload("http://swap",
                              ["qwen-27B-Q2", "glm46v-vision"], timeout_s=0.2)
    assert report["errors"] == ["qwen-27B-Q2", "glm46v-vision"]
    assert report["requested"] == ["qwen-27B-Q2", "glm46v-vision"]
    assert report["cleared"] is False  # both stayed; the report says so


def test_unload_swap_dying_midway_counts_as_cleared():
    """Swap gone after the POSTs: nothing of it can hold VRAM anymore."""
    calls = {"n": 0}

    def handler(req, t):
        if "/api/models/unload/" in req.full_url:
            calls["n"] += 1
            return _Resp(b"OK")
        raise _Unreachable("swap died")  # every probe fails

    with _stub_urlopen(handler):
        report = comfy.unload("http://swap", ["qwen-27B-Q2"], timeout_s=5)
    assert report["cleared"] is True
    assert report["remaining"] == []


def test_unload_empty_ids_is_a_no_op_report():
    report = comfy.unload("http://swap", [], timeout_s=1)
    assert report == {"requested": [], "cleared": True, "remaining": [],
                      "elapsed_s": 0.0, "errors": []}


# --- free ---------------------------------------------------------------------

def test_free_posts_the_payload_and_returns_true():
    captured = {}

    def handler(req, t):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data.decode())
        return _Resp(b'{"msg": "ok"}')

    with _stub_urlopen(handler):
        assert comfy.free("http://comfy:8188") is True
    assert captured["url"] == "http://comfy:8188/free"
    assert captured["body"] == {"unload_models": True, "free_memory": True}


def test_free_never_raises_on_failure():
    def dead(req, t):
        raise _Unreachable("comfy down")

    def http_err(req, t):
        raise urllib.error.HTTPError(req.full_url, 500, "boom", {}, io.BytesIO(b""))

    with _stub_urlopen(dead):
        assert comfy.free("http://comfy") is False
    with _stub_urlopen(http_err):
        assert comfy.free("http://comfy") is False


# --- is_heavy: both render routes ----------------------------------------------

def test_is_heavy_matches_mcp_render_tools_by_name():
    assert comfy.is_heavy("run_workflow", {"workflow_path": "x.json"}) is True
    assert comfy.is_heavy("generate_image", {"prompt": "cat"}) is True
    assert comfy.is_heavy("run_template", {"name": "default"}) is True


def test_is_heavy_ignores_non_render_tools():
    assert comfy.is_heavy("validate_workflow", {"workflow_path": "x.json"}) is False
    assert comfy.is_heavy("fetch_outputs", {"prompt_id": "p"}) is False
    assert comfy.is_heavy("job", {"action": "wait", "prompt_id": "p"}) is False
    assert comfy.is_heavy("partner_generate", {"model": "flux"}) is False  # hosted
    assert comfy.is_heavy("", None) is False


def test_is_heavy_matches_scripts_only_in_command_tools():
    args = {"command": "python scripts/run_batch.py --count 8"}
    assert comfy.is_heavy("terminal", args) is True
    assert comfy.is_heavy("execute_code", {"code": "run_batch.py"}) is True
    # the same text in any other tool is NOT a render (D3: file writes etc.)
    assert comfy.is_heavy("write_file", {"content": "run_batch.py"}) is False
    # and a command tool without a render script is not heavy either
    assert comfy.is_heavy("terminal", {"command": "ls -la"}) is False


def test_is_heavy_custom_lists_and_never_raises():
    assert comfy.is_heavy("render", {}, heavy_tools=("render",)) is True
    assert comfy.is_heavy("terminal", {"command": "mygen.py"},
                          script_patterns=("mygen.py",)) is True
    assert comfy.is_heavy("custom_exec", {"c": "x"},
                          cmd_tools=("custom_exec",),
                          script_patterns=("run_batch.py",)) is False

    class Weird:
        def __str__(self):
            raise ValueError("nope")

        def __repr__(self):
            raise ValueError("nope")

    assert comfy.is_heavy("terminal", Weird()) is False  # str() fallback path


# --- defaults are the decided ones ---------------------------------------------

def test_defaults_match_the_decided_design():
    assert comfy.DEFAULT_HEAVY_TOOLS == ("run_workflow", "generate_image", "run_template")
    assert comfy.DEFAULT_SPARE_MODELS == ("pocket_tts", "qwen3_asr")
    assert comfy.DEFAULT_SCRIPT_PATTERNS == ("run_workflow.py", "run_batch.py")
    assert comfy.DEFAULT_CMD_TOOLS == ("terminal", "execute_code")
    assert comfy.DEFAULT_UNLOAD_TIMEOUT == 30.0


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
