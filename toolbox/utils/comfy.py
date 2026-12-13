"""ComfyUI VRAM guard transport — plain HTTP, no Hermes imports.

Coordinates the one 16 GiB card between llama-swap models and ComfyUI renders:

    GET  swap  /running                which models are up (``[]`` = idle)
    POST swap  /api/models/unload/{id} unload one model, non-blocking
    POST comfy /free                   drop loaded models + release VRAM

Nothing here raises. An unreachable endpoint means *inert*, not failure: the
guard never turns a tool call into an error, and never holds one open either.

The VRAM signal is which models are **running**, never whether swap is up:
swap often serves only CPU complements (pocket_tts, qwen3_asr) while the brain
is in the cloud, and those hold RAM, not VRAM. :func:`prepare` spares them;
everything else running is VRAM-holding by definition and gets unloaded
before a render. A report with a non-empty ``requested`` list is the signal
that a post-render free is owed.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Optional

DEFAULT_SWAP_BASE = "http://127.0.0.1:8080"
# Same env names as swap.py so one shell override retargets both transports.
SWAP_BASE_ENV = ("SWAP_BASE_URL", "SWAP_AUDIO_BASE_URL")
DEFAULT_COMFY_BASE = "http://127.0.0.1:8188"
# COMFYUI_URL is comfy-mcp's own knob; COMFY_BASE_URL is the toolbox name and
# wins, mirroring the swap precedence.
COMFY_BASE_ENV = ("COMFY_BASE_URL", "COMFYUI_URL")

# Render tools that load models on the local GPU (comfy-mcp 0.10.0).
# partner_generate is deliberately absent: it runs on the partner's
# infrastructure and never touches this machine's VRAM.
DEFAULT_HEAVY_TOOLS = ("run_workflow", "generate_image", "run_template")
# Skill scripts that render when launched from a command-bearing tool.
DEFAULT_SCRIPT_PATTERNS = ("run_workflow.py", "run_batch.py")
# The only tools whose args are scanned for a render script: a file write
# that merely mentions run_workflow.py must not unload the brain.
DEFAULT_CMD_TOOLS = ("terminal", "execute_code")
# Swap models spared by the pre-render unload: CPU models hold RAM, not VRAM.
# The persistent embedding model is NOT spared (reloads in ~1 s; see
# oom-guard.md) — extend this tuple via settings if that ever matters more.
DEFAULT_SPARE_MODELS = ("pocket_tts", "qwen3_asr")
# Patience ceiling for the post-unload poll. Real settles take under a
# second (per-id unload is ~50 ms); the ceiling only matters for a wedged
# child. It stays under Hermes' 30 s hook budget so a wedged model trips the
# guard's own fail-open first, not the fail-closed hook timeout.
DEFAULT_UNLOAD_TIMEOUT = 25.0
POLL_INTERVAL = 0.2

# Guard behaviour defaults (plugin.yaml mirrors these; a test pins the two).
DEFAULT_COMFY_ENABLED = True
DEFAULT_GUARD_ENABLED = True
DEFAULT_FREE_AFTER = True
DEFAULT_KEEP_LLM = False
DEFAULT_BRIEF_ENABLED = True
# Hermes providers whose model runs on this machine's GPU: a session on one
# of these is a "local brain" for the briefing (D7).
DEFAULT_LOCAL_PROVIDERS = ("llama-swap",)
# The MCP server this profile's ComfyUI tools come from, and the curated
# toolset (D6): paid partner infra — the partner_* glob catches
# partner_generate/partner_model_schema but NOT list_partner_models nor
# emit_partner_workflow (both are named explicitly) — account auth, and
# install maintenance (the user's discipline — the agent asks, never does).
# free_memory stays visible: a cloud brain has no guard freeing for it, and
# locally a manual free is at worst a no-op after the guard's own.
DEFAULT_MCP_SERVER = "comfy-mcp"
DEFAULT_MCP_EXCLUDE = (
    "partner_*, list_partner_models, emit_partner_workflow, auth_*, "
    "update_comfyui, switch_comfyui_version"
)


def parse_list(value: Any, fallback: tuple[str, ...] = ()) -> tuple[str, ...]:
    """A comma-separated settings string, or an already-sequence, to a tuple.

    Empty items drop; an all-empty value yields the empty tuple so callers
    can treat it as "unset". Never raises.
    """
    if value is None:
        return fallback
    if isinstance(value, str):
        items = value.split(",")
    else:
        try:
            items = list(value)
        except Exception:  # noqa: BLE001 - settings must never crash a hook
            return fallback
    out = []
    for item in items:
        text = str(item or "").strip()
        if text:
            out.append(text)
    return tuple(out)


def parse_timeout(value: Any, fallback: float = DEFAULT_UNLOAD_TIMEOUT) -> float:
    """A positive float from a settings string. Never raises."""
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return fallback
    return number if number > 0 else fallback


def swap_base_url(configured: str = "") -> str:
    """Explicit setting, then env, then loopback."""
    for source in (configured, *(os.environ.get(n, "") for n in SWAP_BASE_ENV)):
        value = str(source or "").strip()
        if value:
            return value.rstrip("/")
    return DEFAULT_SWAP_BASE


def comfy_base_url(configured: str = "") -> str:
    """Explicit setting, then env, then loopback."""
    for source in (configured, *(os.environ.get(n, "") for n in COMFY_BASE_ENV)):
        value = str(source or "").strip()
        if value:
            return value.rstrip("/")
    return DEFAULT_COMFY_BASE


def _request(base_url: str, path: str, *, payload: Optional[dict] = None,
             method: str = "GET", timeout: float = 5) -> tuple[bool, bytes]:
    """One HTTP call that can only succeed or report failure. Never raises."""
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
        method = "POST"
    elif method == "POST":
        data = b""
    req = urllib.request.Request(
        f"{str(base_url).rstrip('/')}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return getattr(resp, "status", 200) == 200, resp.read()
    except urllib.error.HTTPError as exc:
        try:
            exc.read()  # drain the connection
        except Exception:  # noqa: BLE001 - draining is best-effort
            pass
        return False, b""
    except Exception:  # noqa: BLE001 - connectivity must never raise here
        return False, b""


def probe(swap_base: str, timeout: float = 2) -> Optional[list[str]]:
    """Model ids currently up in swap; ``[]`` when idle, ``None`` when unreachable.

    Entries in ``starting`` state count: they already hold memory.
    """
    ok, body = _request(swap_base, "/running", timeout=timeout)
    if not ok:
        return None
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError:
        return None
    running = data.get("running") if isinstance(data, dict) else None
    if not isinstance(running, list):
        return None
    ids = []
    for entry in running:
        model = entry.get("model") if isinstance(entry, dict) else None
        if str(model or "").strip():
            ids.append(str(model))
    return ids


def unload(swap_base: str, model_ids: list[str],
           timeout_s: float = DEFAULT_UNLOAD_TIMEOUT) -> dict[str, Any]:
    """Unload *model_ids* from swap and wait for them to settle. Fail-open.

    Returns a report regardless of outcome; never raises. A swap that dies
    mid-unload counts as cleared — nothing of it can hold VRAM anymore.

    ``requested`` is what was asked to leave (the post-render-free signal);
    ``remaining`` what was still up when *timeout_s* ran out; ``errors`` the
    ids whose unload call itself failed.
    """
    started = time.monotonic()
    requested = [str(m).strip() for m in model_ids if str(m).strip()]
    errors = []
    for model_id in requested:
        ok, _ = _request(swap_base, f"/api/models/unload/{model_id}", method="POST")
        if not ok:
            errors.append(model_id)
    remaining = list(requested)
    deadline = started + max(0.0, timeout_s)
    while remaining and time.monotonic() < deadline:
        running = probe(swap_base)
        if running is None:
            remaining = []
            break
        remaining = [m for m in remaining if m in running]
        if remaining:
            time.sleep(POLL_INTERVAL)
    return {
        "requested": requested,
        "cleared": not remaining,
        "remaining": remaining,
        "elapsed_s": round(time.monotonic() - started, 3),
        "errors": errors,
    }


def prepare(swap_base: str,
            spare_models: tuple[str, ...] = DEFAULT_SPARE_MODELS,
            timeout_s: float = DEFAULT_UNLOAD_TIMEOUT) -> Optional[dict[str, Any]]:
    """The pre-render step: unload every running model not on the spare list.

    ``None`` means nothing to do — swap down, or only spared models up — and
    the guard stays inert: no post-render free is owed, ComfyUI keeps the
    card. Otherwise the :func:`unload` report; its non-empty ``requested``
    list is what the caller remembers as "free after the render".
    """
    running = probe(swap_base)
    if not running:
        return None
    spare = {str(m).strip() for m in spare_models}
    targets = [m for m in running if m not in spare]
    if not targets:
        return None
    return unload(swap_base, targets, timeout_s)


def free(comfy_base: str, timeout: float = 5) -> bool:
    """Tell ComfyUI to drop loaded models and release VRAM (``POST /free``).

    The flags are consumed by the worker's idle branch, so a free posted
    while another job still runs lands when the queue drains — batch jobs
    are cleaned only once they all complete. Never raises.
    """
    ok, _ = _request(comfy_base, "/free",
                     payload={"unload_models": True, "free_memory": True},
                     timeout=timeout)
    return ok


def is_heavy(tool_name: str, args: Any,
             heavy_tools: tuple[str, ...] = DEFAULT_HEAVY_TOOLS,
             script_patterns: tuple[str, ...] = DEFAULT_SCRIPT_PATTERNS,
             cmd_tools: tuple[str, ...] = DEFAULT_CMD_TOOLS) -> bool:
    """True when this tool call runs models on the local GPU.

    Either a comfy-mcp render tool by name, or a command-bearing tool
    (``terminal`` / ``execute_code``) whose arguments launch one of the
    render scripts. Patterns do not count for any other tool, so a file write
    that merely mentions ``run_workflow.py`` is not heavy. Never raises.

    Render tools arrive registry-prefixed in live sessions
    (``mcp__comfy_mcp__run_workflow``), so the heavy match runs on the bare
    name after the last ``__``. ``cmd_tools`` stays an exact native-name
    match: terminal / execute_code are Hermes built-ins and never prefixed.
    """
    name = str(tool_name or "")
    bare = name.rsplit("__", 1)[-1]
    if name in heavy_tools or bare in heavy_tools:
        return True
    if name not in cmd_tools:
        return False
    try:
        text = json.dumps(args, default=str)
    except Exception:  # noqa: BLE001 - matching must never break a tool call
        try:
            text = str(args)
        except Exception:  # noqa: BLE001 - an object whose repr raises
            return False
    return any(p and p in text for p in script_patterns)


def is_local(provider: str,
             local_providers: tuple[str, ...] = DEFAULT_LOCAL_PROVIDERS) -> bool:
    """True when *provider* is one whose model runs on this machine's GPU."""
    name = str(provider or "").strip().lower()
    return name in {str(p or "").strip().lower() for p in local_providers}


# The session briefing (D7 layer 1): what a local-brain agent must know about
# the shared card. Facts only — the guard itself needs no cooperation.
LOCAL_BRIEF = (
    "You are running on a LOCAL model (llama-swap) that shares one GPU with "
    "ComfyUI. Three consequences:\n"
    "1. Renders run synchronously (wait=True): there is no 'while it "
    "renders' — your turn waits inside the tool call and the finished outputs "
    "arrive in the result.\n"
    "2. VRAM between you and ComfyUI is managed FOR YOU (local models unload "
    "before a render, ComfyUI memory frees after) — a manual free_memory is "
    "harmless but never needed while you are the one on the card.\n"
    "3. Short delays around renders are model reloads, not errors. "
    "Monitoring and inspection tools use no VRAM and are always available."
)

_STATE_LIMIT = 32


class Guard:
    """The VRAM guard's per-process hook handlers. Hermes-free and testable.

    The plugin layer registers the methods as ``pre_tool_call`` /
    ``post_tool_call`` / ``transform_tool_result`` callbacks; Hermes passes
    the payload kwargs, and anything undeclared lands in the catch-all.
    Every method never raises and degrades to "do nothing".

    State is one entry per heavy call — the pre-report — keyed the same way
    by post and transform, so the free and the annotation belong to the
    exact call that unloaded. A call that found nothing to unload (cloud
    brain, CPU-only complements) leaves no entry: no free owed, nothing to
    say (D4). Live dispatch may fire transform BEFORE post (and the transform
    owns the entry), so the free is settled idempotently by whichever runs
    first (:meth:`_settle`).
    """

    def __init__(self, *, swap_base: str, comfy_base: str,
                 heavy_tools: tuple[str, ...] = DEFAULT_HEAVY_TOOLS,
                 script_patterns: tuple[str, ...] = DEFAULT_SCRIPT_PATTERNS,
                 cmd_tools: tuple[str, ...] = DEFAULT_CMD_TOOLS,
                 spare_models: tuple[str, ...] = DEFAULT_SPARE_MODELS,
                 unload_timeout_s: float = DEFAULT_UNLOAD_TIMEOUT,
                 keep_llm: bool = DEFAULT_KEEP_LLM,
                 free_after: bool = DEFAULT_FREE_AFTER):
        self.swap_base = swap_base
        self.comfy_base = comfy_base
        self.heavy_tools = tuple(heavy_tools)
        self.script_patterns = tuple(script_patterns)
        self.cmd_tools = tuple(cmd_tools)
        self.spare_models = tuple(spare_models)
        self.unload_timeout_s = unload_timeout_s
        self.keep_llm = keep_llm
        self.free_after = free_after
        self._state: dict[str, dict[str, Any]] = {}

    def _key(self, tool_call_id: str, turn_id: str, tool_name: str) -> str:
        return str(tool_call_id or "") or f"{turn_id or ''}:{tool_name or ''}"

    def _remember(self, key: str, entry: dict[str, Any]) -> None:
        self._state[key] = entry
        while len(self._state) > _STATE_LIMIT:
            self._state.pop(next(iter(self._state)), None)

    def pre_tool_call(self, tool_name: str = "", args: Any = None,
                      tool_call_id: str = "", turn_id: str = "",
                      **_kw) -> Optional[dict[str, Any]]:
        """Heavy call starting: unload VRAM holders; force synchronous waits.

        Returns a ``modify`` directive only when ``wait=False`` had to be
        rewritten to ``wait=True`` — which happens only when something was
        actually unloaded, i.e. on a local brain (D7 layer 3: transparent,
        never silent — the result annotation reports it).
        """
        try:
            if not is_heavy(tool_name, args, self.heavy_tools,
                            self.script_patterns, self.cmd_tools):
                return None
            report = None if self.keep_llm else prepare(
                self.swap_base, self.spare_models, self.unload_timeout_s)
            if report is None:
                return None  # cloud / idle / swap down: nothing to manage
            forced = isinstance(args, dict) and args.get("wait") is False
            self._remember(self._key(tool_call_id, turn_id, tool_name),
                           {"report": report, "forced_wait": forced, "freed": None})
            if forced:
                return {"action": "modify", "args": {"wait": True}}
            return None
        except Exception:  # noqa: BLE001 - a hook must never break a tool call
            return None

    def _settle(self, entry: dict[str, Any], status: Any) -> None:
        """Post-render free — once per entry, whichever hook reaches it first.

        Live dispatch does not guarantee post-before-transform (the registry
        and terminal paths fire ``transform_tool_result`` first, and the
        transform owns the state entry), so both hooks may attempt the free;
        the flags make it idempotent. A blocked call never dispatched, so it
        loaded nothing to free (``owed=False`` — not a failed free).
        """
        if entry.get("freed") is not None or entry.get("owed") is False:
            return
        if status == "blocked" or not (
                self.free_after and entry["report"].get("requested")):
            entry["owed"] = False  # nothing owed; freed stays None (no line)
            return
        entry["freed"] = free(self.comfy_base)

    def post_tool_call(self, tool_name: str = "", tool_call_id: str = "",
                       turn_id: str = "", status: str = None,
                       **_kw) -> None:
        """Heavy call over: free ComfyUI when the pre-step unloaded something.

        A blocked call never dispatched, so it loaded nothing to free. Never
        raises; a failed free is reported through the annotation. The entry
        stays for the transform to consume (or the state cap to evict).
        """
        try:
            entry = self._state.get(self._key(tool_call_id, turn_id, tool_name))
            if not entry:
                return
            self._settle(entry, status)
        except Exception:  # noqa: BLE001 - observer hooks stay silent
            return

    def transform_tool_result(self, tool_name: str = "", result: Any = None,
                              tool_call_id: str = "", turn_id: str = "",
                              status: str = None, **_kw) -> Optional[str]:
        """Append the guard's one-line report to a heavy call's result.

        The first string return wins in Hermes, so this only speaks for the
        calls it managed (an entry in state); anything else returns None and
        the result passes through untouched. The free is settled here too:
        on the live dispatch paths this hook can run BEFORE ``post_tool_call``
        (and owns the entry), so a non-string result must still free.
        """
        try:
            key = self._key(tool_call_id, turn_id, tool_name)
            entry = self._state.pop(key, None)
            if not entry:
                return None
            self._settle(entry, status)
            if not isinstance(result, str):
                return None
            line = self._annotate(entry)
            return f"{result}\n\n{line}" if line else None
        except Exception:  # noqa: BLE001 - fail-open: return the original
            return None

    def _annotate(self, entry: dict[str, Any]) -> Optional[str]:
        report = entry.get("report") or {}
        parts: list[str] = []
        unloaded = report.get("requested") or []
        if unloaded:
            note = "vram-guard: unloaded " + ", ".join(unloaded) + \
                   " from llama-swap before this job"
            if report.get("remaining"):
                note += " (still up: " + ", ".join(report["remaining"]) + ")"
            parts.append(note)
        if entry.get("forced_wait"):
            parts.append("wait=False was rewritten to wait=True: on a local "
                         "GPU the render must stay synchronous")
        freed = entry.get("freed")
        if freed is True:
            parts.append("ComfyUI VRAM freed after the job; your next reply "
                         "may pay a short model reload")
        elif freed is False:
            parts.append("ComfyUI VRAM free failed (server unreachable?) — "
                         "mention it if local models misbehave next")
        return "[toolbox-utils: " + "; ".join(parts) + "]" if parts else None
