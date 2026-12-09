"""Vision: image analysis through llama-swap's chat completions.

Pure logic + plain HTTP — no Hermes imports, so apps import this module
directly while the plugin layer is only schemas + config.

- :data:`TASKS`-backed :func:`analyze` — one curated prompt per task id,
  images attached as data URLs; thinking/sampling defaults live in the
  registry, not as caller knobs.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_MODEL = "glm46v-vision"
_TIMEOUT = 600


class VisionError(RuntimeError):
    """Vision analysis call failed (unreachable, HTTP error, bad input)."""


def _data_url(image_path: str) -> str:
    """Encode a local image file as a data: URL for the wire."""
    p = Path(image_path).expanduser()
    if not p.is_file():
        raise VisionError(f"image not found: {image_path}")
    mime = mimetypes.guess_type(str(p))[0] or "image/png"
    # ponytail: whole-file read; multi-hundred-MB images need chunked or
    # resize handling if they ever appear.
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def list_vision_models(base_url: str) -> list[str]:
    """Vision-capable model ids from swap's ``GET /v1/models``, live.

    Reads the perch metadata convention: a model is vision-capable when
    ``metadata.kind == "vision"`` or ``metadata.vision`` is true (a chat
    model can carry the flag). Models hot-added to swap (SIGHUP) appear
    without any change here. Does not start any model.
    """
    try:
        with urllib.request.urlopen(f"{base_url}/v1/models", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001 - connectivity surface as VisionError
        raise VisionError(f"cannot list models from {base_url}: {exc}") from exc
    ids = [
        m.get("id")
        for m in data.get("data", [])
        if ((m.get("meta") or {}).get("llamaswap") or {}).get("kind") == "vision"
        or ((m.get("meta") or {}).get("llamaswap") or {}).get("vision") is True
    ]
    return sorted(i for i in ids if i)


def chat(base_url: str, model: str, messages: list[dict],
         thinking: bool, max_tokens: int, timeout: int = _TIMEOUT) -> str:
    """One ``POST /v1/chat/completions``; returns the assistant text.

    Thinking-off rides on ``reasoning_effort: "none"`` — the only
    thinking-off signal an OpenAI client has (verified live; see perch
    docs/inference-plane.md, LLM thinking semantics). Thinking-on sends
    no effort field and lets the template default.
    """
    payload: dict = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
    }
    if not thinking:
        payload["reasoning_effort"] = "none"

    req = urllib.request.Request(
        f"{base_url}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise VisionError(f"swap HTTP {exc.code} on chat/completions: {detail}") from exc
    except Exception as exc:  # noqa: BLE001 - connectivity surface as VisionError
        raise VisionError(f"swap unreachable at {base_url}: {exc}") from exc

    try:
        content = data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise VisionError(f"unexpected response shape: {json.dumps(data)[:300]}") from exc
    if data["choices"][0].get("finish_reason") == "length":
        content += "\n[truncated by max_tokens]"
    return content


def analyze(base_url: str, task_id: str, images: list[str], *,
            model: str = DEFAULT_MODEL, instruction: str | None = None,
            task_registry: dict | None = None) -> str:
    """Run one curated task over one or more images; returns the model text.

    *task_id* must exist in the registry (defaults to :data:`toolbox.vision.tasks.TASKS`).
    *instruction* narrows the task prompt to the case at hand (e.g.
    "focus on the costume continuity between these shots").
    """
    from .tasks import TASKS  # local import: tasks.py is content, this is mechanism

    registry = task_registry or TASKS
    task = registry.get(task_id)
    if task is None:
        raise VisionError(f"unknown task '{task_id}'. Available: {', '.join(sorted(registry))}")

    prompt = task["prompt"]
    if instruction:
        # Addendum last, labeled: instruction-first composition makes the
        # model treat the instruction as content to transcribe (verified
        # live on ocr_transcribe) — the task prompt must open the turn.
        prompt = f"{prompt}\n\nAdditional instruction for this case: {instruction.strip()}"

    messages = [{
        "role": "user",
        "content": [
            {"type": "text", "text": prompt},
            *[{"type": "image_url", "image_url": {"url": _data_url(p)}}
              for p in images],
        ],
    }]
    return chat(base_url, model, messages,
                thinking=task.get("thinking", False),
                max_tokens=task.get("max_tokens", 2048))
