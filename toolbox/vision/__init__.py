"""toolbox-vision: curated image-analysis tasks on llama-swap's vision models.

Logic is Hermes-free in ``vision.py`` / ``tasks.py``; this package is the
plugin skin. ``tasks.py`` is the single source of truth — the tool schema
generates from it.
"""


def register(ctx) -> None:
    from .tool import SCHEMA, check_fn, handle

    ctx.register_tool(
        name="vision_analyze_task",
        toolset="vision",
        schema=SCHEMA,
        handler=handle,
        check_fn=check_fn,
        emoji="👁️",
    )
