"""toolbox-vision: curated image-analysis tasks on llama-swap's vision models.

``tasks.py`` is the single source of truth — the tool schema generates from
it, so the task enum and its descriptions cannot drift from the prompts.
Logic is Hermes-free in ``vision.py``; this package is the plugin skin:
schema + config + thin handler.

Settings live in the manifest's ``config_schema`` and are read through
``ctx.get_config`` — bound into ``tool.py`` here before the schema is built,
because the schema carries the configured default model.
"""

from __future__ import annotations


def register(ctx) -> None:
    from . import tool
    from .tool import check_fn, handle, schema

    tool.bind_config(lambda key, default: ctx.get_config(key, default))

    ctx.register_tool(
        name="vision_analyze_task",
        toolset="vision",
        schema=schema(),
        handler=handle,
        check_fn=check_fn,
        emoji="👁️",
    )
