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
DEFAULT_UNLOAD_TIMEOUT = 30.0
POLL_INTERVAL = 0.2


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
    """
    name = str(tool_name or "")
    if name in heavy_tools:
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
