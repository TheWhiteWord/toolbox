"""``vision_analyze_task`` agent tool: schema + handler.

Schema generates from the task registry (``tasks.py``) — the enum and the
task descriptions cannot drift from it. Config (Hermes ``config.yaml``):

    toolbox_vision:
      base_url: http://127.0.0.1:8080   # llama-swap (default)
      model: glm46v-vision             # any swap vision model
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .vision import VisionError, analyze

CONFIG_KEY = "toolbox_vision"
SWAP_BASE = os.environ.get("SWAP_BASE_URL", "http://127.0.0.1:8080")


def _schema() -> dict:
    """Build the tool schema from the registry."""
    from .tasks import TASKS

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
                "model": {
                    "type": "string",
                    "description": "Named vision model. Omit for the default.",
                },
            },
            "required": ["task", "images"],
        },
    }


SCHEMA = _schema()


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


def handle(args: dict, **kwargs) -> str:  # noqa: ARG001 - registry passes session kwargs
    try:
        cfg = _config()
        text = analyze(
            cfg["base_url"],
            args["task"],
            args["images"],
            model=args.get("model") or cfg["model"],
            instruction=args.get("instruction"),
        )
        return json.dumps({"task": args["task"], "text": text})
    except VisionError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})
