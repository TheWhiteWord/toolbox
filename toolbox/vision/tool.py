"""``vision_analyze_task`` agent tool: schema + handler.

Schema generates from the task registry (``tasks.py``) — the enum and the
task descriptions cannot drift from it — and is built without any network
call.

**The model is a user setting, not an agent parameter.** Choosing which
vision model runs is a machine-level decision, so it is made once in the
plugin config and never per call: there is no ``model`` property in the
schema, and a caller that sends one is ignored by the handler and flagged
by the dispatcher as an unknown argument. With nothing configured,
:func:`resolve_model` takes the first vision-capable id swap reports
(preferring :data:`~.vision.DEFAULT_MODEL`) so an install works before
anyone opens the settings.

Settings come from the plugin's ``config_schema`` through ``ctx.get_config``;
the resolver is bound at registration (:func:`bind_config`), so the logic
module stays Hermes-free. Unbound — unit tests, other applications — the
env-var fallback and the defaults below apply.

    base_url      llama-swap       (env SWAP_BASE_URL)
    vision_model  model id; empty = let swap's list decide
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
        # Empty means unset: resolve_model then reads swap's list. Forcing a
        # constant here would pin every install to a model it may not have.
        # Not "model": a plugin setting may not start with a core root
        # (hermes_cli/plugins_state.py:14 reserves model/plugins/security/settings).
        "vision_model": str(get("vision_model", "") or "").strip(),
    }


def schema() -> dict:
    """Build the tool schema: registry tasks only — built without network."""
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
            },
            "required": ["task", "images"],
        },
    }


def check_fn() -> bool:
    return True


def resolve_model(base_url: str, configured: str | None = None) -> str:
    """The vision model for one call, from the user's setting.

    A configured id is checked against swap's live list and refused with the
    valid ids when it is not vision-capable. With nothing configured the pick
    is the first vision-capable id swap reports (``DEFAULT_MODEL`` when
    present), so an install works before the user sets anything. When the
    list cannot be read nothing is refused — the chat call reports its own
    error, and a swap without perch metadata is not locked out.
    """
    chosen = str(configured or "").strip()
    try:
        available = list_vision_models(base_url)
    except VisionError:
        return chosen or DEFAULT_MODEL
    if chosen:
        if available and chosen not in available:
            raise VisionError(
                f"model '{chosen}' is not vision-capable (perch metadata); "
                f"available vision models: {', '.join(available)}")
        return chosen
    if not available:
        return DEFAULT_MODEL
    # list_vision_models sorts, so the pick is stable across calls.
    return DEFAULT_MODEL if DEFAULT_MODEL in available else available[0]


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
        model = resolve_model(cfg["base_url"], cfg["vision_model"])
        text = analyze(
            cfg["base_url"],
            task_id,
            images,
            model=model,
            instruction=args.get("instruction"),
        )
        return json.dumps({"task": task_id, "model": model, "text": text})
    except VisionError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})
