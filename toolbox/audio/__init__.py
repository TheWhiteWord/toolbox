"""toolbox-audio: agent tools on llama-swap's audio models.

First tool: ``tts_audiobook`` — high-quality long-file read through the
qwen3_tts clone engine. Logic is Hermes-free in ``audiobook.py``; this
package is the plugin skin: schemas + config + thin handlers.

All audio goes through llama-swap's OpenAI-style ``/v1/audio/speech`` —
no Toolbox API, no API key, no separate server. Swap must be running.
"""

from __future__ import annotations


def register(ctx) -> None:
    from .tool import SCHEMA, check_fn, handle

    ctx.register_tool(
        name="tts_audiobook",
        toolset="audiobook",
        schema=SCHEMA,
        handler=handle,
        check_fn=check_fn,
        emoji="📖",
    )
