"""toolbox-audio: agent tools on llama-swap's audio models.

Two tools, both writing a WAV to ``output_dir`` and returning its path:
- ``tts_audiobook`` — long-form expressive read via the qwen3_tts clone
  engine, chunked client-side and merged with a silence gap.
- ``tts_read`` — fast CPU read-aloud via pocket_tts; the server chunks long
  text itself, so one call is enough.

Logic is Hermes-free in ``audiobook.py``; this package is the plugin skin:
schemas + config + thin handlers. All speech goes through llama-swap's
OpenAI-style ``/v1/audio/speech`` — no Toolbox API, no API key, no separate
server. Swap must be running.

Settings live in the manifest's ``config_schema`` and are read through
``ctx.get_config`` — bound into ``tool.py`` here, so the logic module never
imports Hermes and stays runnable in tests.
"""

from __future__ import annotations


def register(ctx) -> None:
    from . import tool
    from .tool import SCHEMA, SCHEMA_READ, check_fn, handle, handle_read

    tool.bind_config(lambda key, default: ctx.get_config(key, default))

    ctx.register_tool(
        name="tts_audiobook",
        toolset="audiobook",
        schema=SCHEMA,
        handler=handle,
        check_fn=check_fn,
        emoji="📖",
    )
    ctx.register_tool(
        name="tts_read",
        toolset="tts_read",
        schema=SCHEMA_READ,
        handler=handle_read,
        check_fn=check_fn,
        emoji="🗣️",
    )
