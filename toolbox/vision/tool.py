"""``vision_analyze_task`` agent tool: schema + handler.

Schema generates from the task registry (``tasks.py``) — the enum and the
task descriptions cannot drift from it — and the ``model`` parameter
enumerates the vision-capable ids read live from swap's ``/v1/models``
(perch metadata; does not start any model). When swap does not answer,
the parameter degrades to a plain string and call-time validation still
guards it. This is the one registration-time network call in the repo;
see README "Deliberate choices".

Settings come from the plugin's ``config_schema`` through ``ctx.get_config``;
the resolver is bound at registration (:func:`bind_config`), so the logic
module stays Hermes-free. Unbound — unit tests, other applications — the
env-var fallback and the defaults below apply.

    base_url   llama-swap          (env SWAP_BASE_URL)
    model      default vision model
"""
from __future__ import annotations

import json
import os

from .vision import DEFAULT_MODEL, VisionError, analyze, list_vision_models

SWAP_BASE = os.environ.get("SWAP_BASE_URL", "http://127.0.0.1:8080")


_CONFIG_GETTER = None


def bind_config(getter) -> None:
    """Bind a ``(key, default) -> value`` resolver at registration time."""
    global _CONFIG_GETTER
    _CONFIG_GETTER = getter


def _config() -> dict:
    """Resolved settings for one call. Never raises: a broken or absent config
    falls through to the env/defaults."""
    def get(key, default):
        getter = _CONFIG_GETTER
        if getter is None:
            return default
        try:
            value = getter(key, default)
        except Exception:  # noqa: BLE001 - config must not raise at call time
            return default
        return default if value is None else value

    return {
        "base_url": str(get("base_url", SWAP_BASE)).rstrip("/"),
        "model": str(get("model", DEFAULT_MODEL) or DEFAULT_MODEL),
    }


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
        task_id = str(args.get("task") or "").strip()
        images = [str(p) for p in (args.get("images") or []) if str(p).strip()]
        # Indexing the dict here would surface a bare "'images'" to the agent.
        if not task_id:
            return json.dumps({"error": "task is required; one of the ids in the "
                                        "schema's task enum"})
        if not images:
            return json.dumps({"error": "images is required; pass one or more "
                                        "image file paths"})
        model = str(args.get("model") or cfg["model"])
        problem = _model_problem(cfg["base_url"], model)
        if problem:
            return json.dumps({"error": problem})
        text = analyze(
            cfg["base_url"],
            task_id,
            images,
            model=model,
            instruction=args.get("instruction"),
        )
        return json.dumps({"task": task_id, "text": text})
    except VisionError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})
