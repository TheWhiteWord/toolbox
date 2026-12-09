"""``vision_analyze_task`` agent tool: schema + handler.

Schema generates from the task registry (``tasks.py``) — the enum and the
task descriptions cannot drift from it — and the ``model`` parameter
enumerates the vision-capable ids read live from swap's ``/v1/models``
at registration time (perch metadata; does not start any model). When
swap does not answer at registration, the parameter degrades to a plain
string and call-time validation still guards it. Config (Hermes ``config.yaml``):

    toolbox_vision:
      base_url: http://127.0.0.1:8080   # llama-swap (default)
      model: glm46v-vision             # any swap vision model
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .vision import VisionError, analyze, list_vision_models

CONFIG_KEY = "toolbox_vision"
SWAP_BASE = os.environ.get("SWAP_BASE_URL", "http://127.0.0.1:8080")


def schema() -> dict:
    """Build the tool schema: registry tasks + live vision model ids."""
    from .tasks import TASKS

    cfg = _config()
    model_prop: dict = {
        "type": "string",
        "description": f"Named vision model. Omit for the default ({cfg['model']}).",
    }
    try:
        models = list_vision_models(cfg["base_url"])
    except VisionError:
        models = []
    if models:
        model_prop["enum"] = models
        if cfg["model"] in models:
            model_prop["default"] = cfg["model"]

    task_lines = [f"- {task_id}: {t['description']}" for task_id, t in TASKS.items()]
    return {
        "name": "vision_analyze_task",
        "description": (
            "Analyze image(s) with the local vision model using a curated "
            "task prompt. Tasks:\n" + "\n".join(task_lines) + "\n"
            "Returns the analysis text, written to be dropped into "
            "generation prompts or reference documents. One call per "
            "image set — deliver the output as-is; do not re-run or "
            "re-verify with your own vision."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "enum": list(TASKS),
                    "description": "Which analysis to run.",
                },
                "images": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Paths to image file(s) on disk. Two or more for continuity_check.",
                },
                "instruction": {
                    "type": "string",
                    "description": "Optional narrowing of the task to the case at hand (e.g. 'focus on the costume').",
                },
                "model": model_prop,
            },
            "required": ["task", "images"],
        },
    }


def check_fn() -> bool:
    return True


def _config() -> dict:
    base = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    try:
        import yaml

        data = yaml.safe_load(
            (base / "config.yaml").read_text(encoding="utf-8")) or {}
        block = data.get(CONFIG_KEY) or {}
    except Exception:  # noqa: BLE001 - unreadable config -> defaults
        block = {}
    return {
        "base_url": str(block.get("base_url") or SWAP_BASE).rstrip("/"),
        "model": str(block.get("model") or "glm46v-vision"),
    }


def _model_problem(base_url: str, model: str) -> str | None:
    """Fail-fast guard: error message when *model* is not vision-capable.

    Live list read per call (config-answered, cheap). When the list is
    unreachable or empty, stand down — the chat call surfaces its own
    error, and a swap without perch metadata must not be locked out.
    """
    try:
        available = list_vision_models(base_url)
    except VisionError:
        return None
    if available and model not in available:
        return (f"model '{model}' is not vision-capable (perch metadata); "
                f"available vision models: {', '.join(available)}")
    return None


def handle(args: dict, **kwargs) -> str:  # noqa: ARG001 - registry passes session kwargs
    try:
        cfg = _config()
        model = str(args.get("model") or cfg["model"])
        problem = _model_problem(cfg["base_url"], model)
        if problem:
            return json.dumps({"error": problem})
        text = analyze(
            cfg["base_url"],
            args["task"],
            args["images"],
            model=model,
            instruction=args.get("instruction"),
        )
        return json.dumps({"task": args["task"], "text": text})
    except VisionError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})
