"""toolbox-vision: curated image-analysis tasks on llama-swap's vision models.

Logic is Hermes-free in ``vision.py`` / ``tasks.py``; this package is the
plugin skin. ``tasks.py`` is the single source of truth — the tool schema
generates from it.
"""


def register(ctx) -> None:
    from .tool import check_fn, handle, schema

    ctx.register_tool(
        name="vision_analyze_task",
        toolset="vision",
        schema=schema(),
        handler=handle,
        check_fn=check_fn,
        emoji="👁️",
    )
