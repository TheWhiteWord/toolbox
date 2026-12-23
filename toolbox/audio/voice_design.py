"""VoiceDesign delivery: schema, config, handler, and synthesis.

Pure logic + plain HTTP — no Hermes imports, so apps import this module
directly while the plugin layer (:mod:`tool`/:mod:`__init__`) stays the
skin. It reuses the audiobook chunk/merge/HTTP primitives.

- :func:`synthesize_voice_design` — chunk the script, send the ``instruct`` to ``qwen3_tts_vd``, merge the chunks.
- :func:`handle_voice_design` — validate ``name``/``instruct``/``text``,
  write ``<slug>.wav``, return the audio path only (no JSON card).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .audiobook import (
    DEFAULT_BATCH_CHARS,
    DEFAULT_SILENCE_MS,
    safe_join,
    slugify,
    synthesize_audiobook,
)

DEFAULT_BASE_URL = os.environ.get("SWAP_BASE_URL", "http://127.0.0.1:8080")
DEFAULT_VOICE_DESIGN_MODEL = "qwen3_tts_vd"

_CONFIG_GETTER = None


def default_output_dir() -> str:
    """Where audio lands when ``output_dir`` is not configured."""
    return str(Path.home() / "Music")


def bind_config(getter) -> None:
    """Bind a ``(key, default) -> value`` resolver at registration time."""
    global _CONFIG_GETTER
    _CONFIG_GETTER = getter


SCHEMA_VOICE_DESIGN = {
    "name": "voice_design",
    "description": (
        "Synthesize a finished voice-design script with Qwen3 TTS VoiceDesign "
        "using th voice instruct, then write "
        "<name>.wav under the output folder. Returns the audio path only; no "
        "JSON card."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "Character name; used for the slugified filename.",
            },
            "instruct": {
                "type": "string",
                "description": (
                    "VoiceDesign instruct."
                ),
            },
            "text": {
                "type": "string",
                "description": "Final spoken script.",
            },
            "model": {
                "type": "string",
                "description": (
                    "Optional swap model override. Default: delivery_model "
                    "(qwen3_tts_vd)."
                ),
            },
            "output_dir": {
                "type": "string",
                "description": (
                    "Optional output folder. Default: plugin output_dir "
                    "(~/Music)."
                ),
            },
        },
        "required": ["name", "instruct", "script"],
    },
}


def _non_empty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _as_dict(value) -> dict | None:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _delivery_config() -> dict:
    """Resolved delivery settings. Never raises; the handler reports backend
    errors at call time."""
    def get(key, default):
        getter = _CONFIG_GETTER
        if getter is None:
            return default
        try:
            value = getter(key, default)
        except Exception:  # noqa: BLE001 - config must not raise at call time
            return default
        return default if value is None else value

    output_dir = str(get("output_dir", "") or "").strip()
    return {
        "base_url": str(get("base_url", DEFAULT_BASE_URL)).rstrip("/"),
        "output_dir": (str(Path(output_dir).expanduser()) if output_dir
                       else default_output_dir()),
        "delivery_model": str(get("delivery_model",
                                 DEFAULT_VOICE_DESIGN_MODEL)),
    }


def synthesize_voice_design(base_url: str, text: str, instruct: str, *,
                            model: str = DEFAULT_VOICE_DESIGN_MODEL,
                            batch_chars: int = DEFAULT_BATCH_CHARS,
                            silence_ms: int = DEFAULT_SILENCE_MS) -> bytes:
    """VoiceDesign synthesis: ``instruct`` sets the voice, ``text`` is spoken.

    Chunks like the audiobook path so a long script stays within the server's
    comfortable request size; every chunk uses the same instruct.
    """
    return synthesize_audiobook(
        base_url, text, model=model, instruct=instruct,
        batch_chars=batch_chars, silence_ms=silence_ms,
    )


def handle_voice_design(args: dict, **kwargs) -> str:  # noqa: ARG001
    """Write <name>.wav for a finished voice-design script.

    The audio is the final script synthesized with Qwen3 TTS VoiceDesign,
    using the description text as the voice instruct. Returns the audio
    path only; no JSON card is written. Never raises raw.
    """
    try:
        name = str(args.get("name") or "").strip()
        instruct = str(args.get("instruct") or "").strip()
        text = str(args.get("text") or "").strip()
        if not name:
            raise ValueError("provide 'name' (the character name)")
        if instruct is None or not _non_empty_str(instruct):
            raise ValueError(
                "'instruct' must be a non-empty string "
                "(the VoiceDesign instruct)"
            )
        if not text:
            raise ValueError("provide 'text' (the final spoken text)")

        cfg = _delivery_config()
        model = str(args.get("model") or cfg["delivery_model"])
        output_dir = Path(str(args.get("output_dir") or cfg["output_dir"])).expanduser()
        stem = slugify(name)
        if not stem:
            raise ValueError("'name' must contain at least one letter or number")

        wav = synthesize_voice_design(
            cfg["base_url"], text, instruct, model=model,
        )
        output_dir.mkdir(parents=True, exist_ok=True)
        audio_path = safe_join(output_dir, f"{stem}.wav")
        audio_path.write_bytes(wav)
        return str(audio_path)
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})