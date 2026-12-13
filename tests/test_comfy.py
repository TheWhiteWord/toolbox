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
    """Live sessions call the render tools registry-prefixed
    (``mcp__comfy_mcp__run_workflow``) — the guard must classify both forms."""
    assert comfy.is_heavy("run_workflow", {"workflow_path": "x.json"}) is True
    assert comfy.is_heavy("generate_image", {"prompt": "cat"}) is True
    assert comfy.is_heavy("run_template", {"name": "default"}) is True
    assert comfy.is_heavy("mcp__comfy_mcp__run_workflow",
                         {"workflow_path": "x.json"}) is True
    assert comfy.is_heavy("mcp__comfy_mcp__generate_image",
                         {"prompt": "cat"}) is True
    assert comfy.is_heavy("mcp__comfy_mcp__run_template",
                         {"name": "default"}) is True


def test_is_heavy_ignores_non_render_tools():
    assert comfy.is_heavy("validate_workflow", {"workflow_path": "x.json"}) is False
    assert comfy.is_heavy("fetch_outputs", {"prompt_id": "p"}) is False
    assert comfy.is_heavy("job", {"action": "wait", "prompt_id": "p"}) is False
    assert comfy.is_heavy("partner_generate", {"model": "flux"}) is False  # hosted
    # the prefixed forms of the same non-render tools
    assert comfy.is_heavy("mcp__comfy_mcp__validate_workflow",
                          {"workflow_path": "x.json"}) is False
    assert comfy.is_heavy("mcp__comfy_mcp__fetch_outputs",
                          {"prompt_id": "p"}) is False
    assert comfy.is_heavy("mcp__comfy_mcp__partner_generate",
                         {"model": "flux"}) is False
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
    assert comfy.DEFAULT_UNLOAD_TIMEOUT == 25.0  # under the 30 s hook budget
    assert comfy.DEFAULT_MCP_EXCLUDE == (
        "partner_*, list_partner_models, emit_partner_workflow, "
        "auth_*, update_comfyui, switch_comfyui_version")
    assert comfy.DEFAULT_MCP_SERVER == "comfy-mcp"
    assert comfy.DEFAULT_GUARD_ENABLED is True
    assert comfy.DEFAULT_FREE_AFTER is True
    assert comfy.DEFAULT_KEEP_LLM is False
    assert comfy.DEFAULT_BRIEF_ENABLED is True


def test_default_exclude_globs_hide_exactly_the_decided_tools():
    """The partner_* glob misses list_partner_models and
    emit_partner_workflow (neither starts with partner_) — this pin fails if
    a tool escapes the curated list, or a kept one gets caught by it."""
    import fnmatch

    patterns = [p.strip() for p in comfy.DEFAULT_MCP_EXCLUDE.split(",")]
    hidden = ["partner_generate", "partner_model_schema", "list_partner_models",
              "emit_partner_workflow", "auth_status", "auth_login",
              "update_comfyui", "switch_comfyui_version"]
    kept = ["run_workflow", "generate_image", "run_template", "job", "get_logs",
            "fetch_outputs", "system_stats", "server_info", "launch_comfyui",
            "stop_comfyui", "restart_comfyui", "validate_workflow",
            "list_workflow_slots", "set_workflow_slot", "list_workflow_notes",
            "vary_workflow", "search_templates", "get_template",
            "fetch_template", "nodes", "node_dependencies", "workflow_deps",
            "install_node", "search_models", "download_model", "download",
            "upload_file", "free_memory", "discover", "which", "project"]
    for tool in hidden:
        assert any(fnmatch.fnmatch(tool, p) for p in patterns), tool
    for tool in kept:
        assert not any(fnmatch.fnmatch(tool, p) for p in patterns), tool


# --- settings parsers -----------------------------------------------------------

def test_parse_list_takes_strings_sequences_or_nothing():
    assert comfy.parse_list("a, b ,c") == ("a", "b", "c")
    assert comfy.parse_list(["x", " y "]) == ("x", "y")
    assert comfy.parse_list("") == ()
    assert comfy.parse_list(" , ,") == ()
    assert comfy.parse_list(None, ("fallback",)) == ("fallback",)  # None keeps the caller default
    assert comfy.parse_list(42, ("fb",)) == ("fb",)  # unparseable -> fallback


def test_parse_timeout_is_a_positive_float_or_the_fallback():
    assert comfy.parse_timeout("25") == 25.0
    assert comfy.parse_timeout(" 8.5 ") == 8.5
    assert comfy.parse_timeout(30) == 30.0
    assert comfy.parse_timeout("soon") == comfy.DEFAULT_UNLOAD_TIMEOUT
    assert comfy.parse_timeout(None) == comfy.DEFAULT_UNLOAD_TIMEOUT
    assert comfy.parse_timeout("-1") == comfy.DEFAULT_UNLOAD_TIMEOUT
    assert comfy.parse_timeout("0") == comfy.DEFAULT_UNLOAD_TIMEOUT


def test_is_local_matches_provider_names_case_insensitively():
    assert comfy.is_local("llama-swap") is True
    assert comfy.is_local(" Llama-Swap ") is True
    assert comfy.is_local("nous") is False
    assert comfy.is_local("") is False
    assert comfy.is_local("swap", local_providers=("swap",)) is True
    assert "synchronously" in comfy.LOCAL_BRIEF  # the briefing says the essentials
    assert "free_memory" in comfy.LOCAL_BRIEF


# --- Guard: the hook handlers, end to end -----------------------------------------

def _plane(running_fn, freed_ok=True):
    """A stubbed swap+comfy plane; records every request it saw."""
    seen: list[str] = []

    def handler(req, timeout):
        url = req.full_url
        seen.append(url)
        if url.endswith("/running"):
            return _Resp(json.dumps({"running": [
                {"model": m, "state": "ready"} for m in running_fn()]}).encode())
        if "/api/models/unload/" in url:
            return _Resp(b"OK")
        if url.endswith("/free"):
            if not freed_ok:
                raise _Unreachable("comfy down")
            return _Resp(b'{"msg": "ok"}')
        raise AssertionError(f"unexpected call: {url}")

    return handler, seen


def test_guard_local_brain_cycle_unloads_frees_and_annotates():
    running = ["qwen-27B-Q2", "pocket_tts"]
    handler, seen = _plane(lambda: running)

    def handler2(req, timeout):
        if "/api/models/unload/" in req.full_url:
            running.remove("qwen-27B-Q2")
        return handler(req, timeout)

    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy",
                        unload_timeout_s=5)
    with _stub_urlopen(handler2):
        directive = guard.pre_tool_call(
            tool_name="run_workflow", args={"workflow_path": "x.json"},
            tool_call_id="c1", turn_id="t1")
        assert directive is None  # wait was absent; nothing to rewrite
        guard.post_tool_call(tool_name="run_workflow", tool_call_id="c1",
                             turn_id="t1", status="ok")
        out = guard.transform_tool_result(
            tool_name="run_workflow", result='{"status": "success"}',
            tool_call_id="c1", turn_id="t1")
    assert "vram-guard: unloaded qwen-27B-Q2 from llama-swap" in out
    assert "ComfyUI VRAM freed after the job" in out
    assert out.startswith('{"status": "success"}')  # original result preserved
    assert "pocket_tts" not in out  # spared models are not mentioned as unloaded
    assert any(u.endswith("/free") for u in seen)


def test_guard_cycle_fires_on_registry_prefixed_mcp_tool_name():
    """The live form of the render call: the tool arrives from Hermes's
    registry as ``mcp__<server>__<tool>`` — the cycle must still unload,
    free, and annotate (the bare-name-only match was the field bug)."""
    running = ["qwen-35B-A3B"]
    handler, seen = _plane(lambda: running)

    def handler2(req, timeout):
        if "/api/models/unload/" in req.full_url:
            running.remove("qwen-35B-A3B")
        return handler(req, timeout)

    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy",
                        unload_timeout_s=5)
    name = "mcp__comfy_mcp__run_workflow"
    with _stub_urlopen(handler2):
        assert guard.pre_tool_call(tool_name=name, args={"workflow_path": "x.json"},
                                   tool_call_id="p1", turn_id="t1") is None
        guard.post_tool_call(tool_name=name, tool_call_id="p1", turn_id="t1",
                             status="ok")
        out = guard.transform_tool_result(tool_name=name,
                                         result='{"status": "success"}',
                                         tool_call_id="p1", turn_id="t1")
    assert "vram-guard: unloaded qwen-35B-A3B" in out
    assert any("/api/models/unload/qwen-35B-A3B" in u for u in seen)
    assert any(u.endswith("/free") for u in seen)


def test_guard_cloud_brain_is_fully_silent():
    handler, seen = _plane(lambda: ["pocket_tts"])  # CPU complements only
    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy")
    with _stub_urlopen(handler):
        assert guard.pre_tool_call(tool_name="generate_image",
                                   args={"prompt": "cat"},
                                   tool_call_id="c1") is None
        guard.post_tool_call(tool_name="generate_image", tool_call_id="c1")
        out = guard.transform_tool_result(tool_name="generate_image",
                                         result="ok", tool_call_id="c1")
    assert out is None
    assert not any("/free" in u or "/unload" in u for u in seen)


def test_guard_forces_wait_false_synchronous_and_says_so():
    running = ["qwen-27B-Q2"]
    handler, seen = _plane(lambda: running)

    def handler2(req, timeout):
        if "/api/models/unload/" in req.full_url:
            running.remove("qwen-27B-Q2")
        return handler(req, timeout)

    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy")
    with _stub_urlopen(handler2):
        directive = guard.pre_tool_call(tool_name="run_workflow",
                                        args={"wait": False},
                                        tool_call_id="c9")
        assert directive == {"action": "modify", "args": {"wait": True}}
        guard.post_tool_call(tool_name="run_workflow", tool_call_id="c9")
        out = guard.transform_tool_result(tool_name="run_workflow",
                                         result="done", tool_call_id="c9")
    assert "wait=False was rewritten to wait=True" in out


def test_guard_wait_false_passes_through_when_nothing_was_unloaded():
    """Cloud brain: async submit is harmless, so it is not rewritten."""
    handler, _seen = _plane(lambda: [])
    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy")
    with _stub_urlopen(handler):
        assert guard.pre_tool_call(tool_name="run_workflow",
                                   args={"wait": False},
                                   tool_call_id="c1") is None


def test_guard_blocked_call_never_frees():
    running = ["qwen-27B-Q2"]
    handler, seen = _plane(lambda: running)

    def handler2(req, timeout):
        if "/api/models/unload/" in req.full_url:
            running.remove("qwen-27B-Q2")
        return handler(req, timeout)

    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy")
    with _stub_urlopen(handler2):
        guard.pre_tool_call(tool_name="run_template", args={}, tool_call_id="c1")
        guard.post_tool_call(tool_name="run_template", tool_call_id="c1",
                             status="blocked")
        out = guard.transform_tool_result(tool_name="run_template",
                                         result="blocked by policy",
                                         tool_call_id="c1")
    assert not any(u.endswith("/free") for u in seen)
    assert "freed" not in out  # annotation says unload only


def test_guard_reports_a_failed_free():
    running = ["qwen-27B-Q2"]
    handler, _seen = _plane(lambda: running, freed_ok=False)

    def handler2(req, timeout):
        if "/api/models/unload/" in req.full_url:
            running.remove("qwen-27B-Q2")
        return handler(req, timeout)

    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy")
    with _stub_urlopen(handler2):
        guard.pre_tool_call(tool_name="run_workflow", args={}, tool_call_id="c1")
        guard.post_tool_call(tool_name="run_workflow", tool_call_id="c1")
        out = guard.transform_tool_result(tool_name="run_workflow",
                                         result="done", tool_call_id="c1")
    assert "ComfyUI VRAM free failed" in out


def test_guard_frees_when_transform_fires_before_post():
    """The live dispatch order on the registry/terminal paths: the transform
    runs (and owns the entry) before the executor's post — the free must
    still happen exactly once, and the annotation must carry it."""
    running = ["qwen-27B-Q2"]
    handler, seen = _plane(lambda: running)

    def handler2(req, timeout):
        if "/api/models/unload/" in req.full_url:
            running.remove("qwen-27B-Q2")
        return handler(req, timeout)

    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy")
    name = "mcp__comfy_mcp__run_workflow"
    with _stub_urlopen(handler2):
        guard.pre_tool_call(tool_name=name, args={"workflow_path": "x.json"},
                           tool_call_id="c1")
        out = guard.transform_tool_result(tool_name=name,
                                         result='{"status": "success"}',
                                         tool_call_id="c1", status="success")
        guard.post_tool_call(tool_name=name, tool_call_id="c1",
                             status="success")
    assert "ComfyUI VRAM freed after the job" in out
    assert len([u for u in seen if u.endswith("/free")]) == 1  # idempotent


def test_guard_frees_on_a_dict_result_even_without_a_post():
    """The MCP render path: the result reaches the hooks as a dict, so the
    transform returns None (no annotation) — but the free must still settle,
    or ComfyUI keeps the card and the local brain can never reload."""
    running = ["qwen-27B-Q2"]
    handler, seen = _plane(lambda: running)

    def handler2(req, timeout):
        if "/api/models/unload/" in req.full_url:
            running.remove("qwen-27B-Q2")
        return handler(req, timeout)

    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy")
    name = "mcp__comfy_mcp__run_workflow"
    with _stub_urlopen(handler2):
        guard.pre_tool_call(tool_name=name, args={}, tool_call_id="d1")
        out = guard.transform_tool_result(tool_name=name,
                                         result={"outputs": []},
                                         tool_call_id="d1", status="success")
    assert out is None  # the dict was not stringified into an annotation
    assert any(u.endswith("/free") for u in seen)  # but the free fired


def test_guard_keep_llm_disables_the_unload_and_everything_downstream():
    handler, seen = _plane(lambda: ["qwen-27B-Q2"])
    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy",
                        keep_llm=True)
    with _stub_urlopen(handler):
        assert guard.pre_tool_call(tool_name="run_workflow",
                                   args={"wait": False},
                                   tool_call_id="c1") is None
        guard.post_tool_call(tool_name="run_workflow", tool_call_id="c1")
        assert guard.transform_tool_result(tool_name="run_workflow",
                                           result="done",
                                           tool_call_id="c1") is None
    assert not any("/unload" in u or u.endswith("/free") for u in seen)


def test_guard_state_is_bounded_and_keyed_per_call():
    handler, _seen = _plane(lambda: ["qwen-27B-Q2"])
    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy",
                        unload_timeout_s=0.0)
    with _stub_urlopen(handler):
        for i in range(40):
            guard.pre_tool_call(tool_name="run_workflow", args={},
                                tool_call_id=f"c{i}")
    assert len(guard._state) == comfy._STATE_LIMIT  # noqa: SLF001 - the bound is the contract


def test_guard_never_raises_on_any_input():
    def dead(req, t):
        raise _Unreachable("plane gone")

    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy")
    with _stub_urlopen(dead):
        assert guard.pre_tool_call(tool_name="run_workflow", args=None) is None
        guard.post_tool_call(tool_name="run_workflow", args=None, status="ok")
        assert guard.transform_tool_result(tool_name="run_workflow",
                                            result=None) is None
    assert guard.pre_tool_call(tool_name="terminal", args="not-a-dict") is None
    assert guard.pre_tool_call() is None  # no kwargs at all


def test_guard_annotates_only_string_results():
    """Non-string results pass through untouched (the hook contract is
    'first string return wins' — mangling a dict result would corrupt it)."""
    running = ["qwen-27B-Q2"]
    handler, _seen = _plane(lambda: running)

    def handler2(req, timeout):
        if "/api/models/unload/" in req.full_url:
            running.remove("qwen-27B-Q2")
        return handler(req, timeout)

    guard = comfy.Guard(swap_base="http://swap", comfy_base="http://comfy")
    with _stub_urlopen(handler2):
        guard.pre_tool_call(tool_name="run_workflow", args={}, tool_call_id="c1")
        guard.post_tool_call(tool_name="run_workflow", tool_call_id="c1")
        out = guard.transform_tool_result(tool_name="run_workflow",
                                         result={"outputs": []},
                                         tool_call_id="c1")
    assert out is None  # the dict was not stringified into an annotation


def test_register_comfy_stands_down_when_the_component_is_off():
    """The per-profile master switch: `comfy_enabled` false installs no guard
    hooks and no briefing hook. Default (unset) is the full behavior."""
    from toolbox.utils import register_comfy

    class _Ctx:
        def __init__(self):
            self.hooks = []

        def register_hook(self, name, fn):
            self.hooks.append(name)

    off = _Ctx()
    register_comfy(off, {"comfy_enabled": False}.get)
    assert off.hooks == []

    default = _Ctx()
    register_comfy(default, {}.get)
    assert sorted(default.hooks) == [
        "post_tool_call", "pre_llm_call", "pre_tool_call",
        "transform_tool_result"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
