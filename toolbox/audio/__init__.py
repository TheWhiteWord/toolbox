"""toolbox-audio: agent tools on llama-swap's audio models.

Five tools, all writing under a configured folder and returning a path:
- ``tts_audiobook`` — long-form expressive read via the qwen3_tts clone
  engine, chunked client-side and merged with a silence gap.
- ``tts_read`` — fast CPU read-aloud via pocket_tts; the server chunks long
  text itself, so one call is enough.
- ``clone_voice`` — install a new qwen3_tts voice from a WAV reference clip
  (transcribe with qwen3_asr, align with the forced aligner, write the
  reference + prompt_text entry, update swap's capabilities.voices).
- ``voice_design`` — compose a description, a ten-trait linguistic identity,
  and a single-speaker script; verify/refine them with kev (optional) and
  return the workflow JSON + report for cloning later.
- ``voice_design_deliver`` — synthesize the final script with Qwen3 TTS
  VoiceDesign from the description, then write ``<name>.wav`` and a
  ``<name>.json`` character card (description, identity, script; no request).
- The bundled ``voice-design`` skill is the agent-side description → identity
  → script → verification path, with complete JSON Schema contracts under
  ``schema/``, registered explicitly in ``register(ctx)``.

Logic is Hermes-free in ``audiobook.py``/``voice_common.py``/``clone_voice.py``/
``voice_design.py``; this package is the plugin skin: schemas + config + thin
handlers. All speech goes through llama-swap's OpenAI-style ``/v1/audio/speech``
and transcription/alignment endpoints — no Toolbox API, no API key, no separate
server. Swap must be running.
"""

from __future__ import annotations

from pathlib import Path


def _core_config(key: str, default=""):
    """Read a core Hermes config path (``tts.pocket_tts.voice``).

    Voice fallback only: Hermes already has a speech configuration, and a
    plugin that silently replaces the voice set there is a surprise. Walks
    ``load_config()`` because ``get_config_value`` is schema-gated and prints
    rather than returns for keys it does not know.
    """
    try:
        from hermes_cli.config import load_config
    except ImportError:
        return default
    try:
        node = load_config() or {}
        for part in key.split("."):
            if not isinstance(node, dict):
                return default
            node = node.get(part)
            if node is None:
                return default
        return default if node in (None, "") else node
    except Exception:  # noqa: BLE001 - a config read must not break register()
        return default


def register(ctx) -> None:
    from . import tool
    from .tool import (
        SCHEMA, SCHEMA_READ, SCHEMA_VOICE, SCHEMA_VOICE_DESIGN,
        SCHEMA_VOICE_DESIGN_DELIVER, check_fn, handle, handle_clone_voice,
        handle_read, handle_voice_design, handle_voice_design_deliver,
    )

    tool.bind_config(lambda key, default: ctx.get_config(key, default))
    tool.bind_core_config(_core_config)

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
    ctx.register_tool(
        name="clone_voice",
        toolset="clone_voice",
        schema=SCHEMA_VOICE,
        handler=handle_clone_voice,
        check_fn=check_fn,
        emoji="🎙️",
    )
    ctx.register_tool(
        name="voice_design",
        toolset="voice_design",
        schema=SCHEMA_VOICE_DESIGN,
        handler=handle_voice_design,
        check_fn=check_fn,
        emoji="🎭",
    )
    ctx.register_tool(
        name="voice_design_deliver",
        toolset="voice_design_deliver",
        schema=SCHEMA_VOICE_DESIGN_DELIVER,
        handler=handle_voice_design_deliver,
        check_fn=check_fn,
        emoji="📦",
    )
    _register_skills(ctx)


def _register_skills(ctx) -> None:
    """Register the bundled voice-design skill.

    A ``plugin.yaml`` plugin's ``skills/`` directory is never scanned — only
    portable ``plugin.json`` packages get automatic discovery — so each skill
    has to be registered explicitly, resolvable as ``toolbox-audio:voice-design``.
    """
    try:
        for md in sorted((Path(__file__).parent / "skills").glob("*/SKILL.md")):
            ctx.register_skill(md.parent.name, md)
    except Exception:  # noqa: BLE001 - a broken skill must not fail the plugin
        pass
