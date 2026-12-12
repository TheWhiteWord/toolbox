"""``tts_audiobook`` + ``tts_read`` agent tools: schemas + handlers.

Settings come from the plugin's ``config_schema`` through ``ctx.get_config``;
the resolver is bound at registration (:func:`bind_config`), so ``register()``
stays the only place that touches Hermes. Unbound — unit tests, other
applications — the env-var fallback and the defaults below apply.

    base_url     llama-swap                (env SWAP_BASE_URL)
    output_dir   where saved audio lands   ("" -> ~/Music)
    voice        tts_audiobook default     (qwen3_tts clone)
    voice_read   tts_read default          (pocket_tts catalog)

An unset voice falls back to the voice already configured for Hermes's own
speech (``tts.pocket_tts.voice`` / ``tts.qwen3_tts.voice``), then to the
constants below — one place to set a voice, not two.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .audiobook import (
    MAX_INPUT_CHARS,
    DEFAULT_MODEL,
    SpeechError,
    list_voices,
    read_file_text,
    save_audio,
    speech,
    synthesize_audiobook,
)

SWAP_BASE = os.environ.get("SWAP_BASE_URL", "http://127.0.0.1:8080")
DEFAULT_VOICE = "clara"
DEFAULT_VOICE_READ = "alba"


def default_output_dir() -> str:
    """Where audio lands when ``output_dir`` is not configured."""
    return str(Path.home() / "Music")


_CONFIG_GETTER = None
_CORE_GETTER = None


def bind_config(getter) -> None:
    """Bind a ``(key, default) -> value`` resolver at registration time."""
    global _CONFIG_GETTER
    _CONFIG_GETTER = getter


def bind_core_config(getter) -> None:
    """Bind a reader for core Hermes config paths (``tts.pocket_tts.voice``).

    Used only as a voice fallback, so a plugin setting always wins and an
    existing Hermes speech preference is honoured instead of silently
    replaced by our default.
    """
    global _CORE_GETTER
    _CORE_GETTER = getter

SCHEMA = {
    "name": "tts_audiobook",
    "description": (
        "High-quality audio file (WAV) from a long text — a story, chapter, or "
        "article worth an expressive read. Slower than tts_read. Returns "
        "output_path; deliver it as MEDIA:<path>."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "The text to speak. Provide exactly one of text or input_file.",
            },
            "input_file": {
                "type": "string",
                "description": "Text file to speak (.txt, .md, ...). Provide exactly one of text or input_file.",
            },
            "voice": {
                "type": "string",
                "description": "Named voice. Omit for the default.",
            },
            "title": {
                "type": "string",
                "description": "Filename hint for the saved file.",
            },
        },
        "required": [],
    },
}


SCHEMA_READ = {
    "name": "tts_read",
    "description": (
        "Audio file (WAV) of a text read aloud — for 'read this to me' jobs: "
        "an article, a document, in-chat text. Fast and light; prefer over "
        "tts_audiobook unless the piece deserves an expressive read. Returns "
        "output_path; deliver it as MEDIA:<path>."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "The text to read aloud. Provide exactly one of text or input_file.",
            },
            "input_file": {
                "type": "string",
                "description": "Text document to read aloud (.txt, .md, ...). Provide exactly one of text or input_file.",
            },
            "voice": {
                "type": "string",
                "description": "Named voice. Omit for the default.",
            },
            "title": {
                "type": "string",
                "description": "Filename hint for the saved file.",
            },
        },
        "required": [],
    },
}


def check_fn() -> bool:
    """Always dispatchable: defaults exist; the handler reports swap-unreachable
    errors clearly instead of gating at startup."""
    return True


def _config() -> dict:
    """Resolved settings for one call. Never raises: a broken or absent config
    falls through to the env/defaults, and the handler reports real backend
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
        "base_url": str(get("base_url", SWAP_BASE)).rstrip("/"),
        "output_dir": (str(Path(output_dir).expanduser()) if output_dir
                       else default_output_dir()),
        "voice": _voice(get("voice", None), "qwen3_tts", DEFAULT_VOICE),
        "voice_read": _voice(get("voice_read", None), "pocket_tts",
                             DEFAULT_VOICE_READ),
    }


def _voice(configured, provider: str, fallback: str) -> str:
    """Precedence: this plugin's setting, then Hermes's own speech config
    (``tts.<provider>.voice``), then our constant."""
    value = str(configured or "").strip()
    if value:
        return value
    core = _CORE_GETTER
    if core is not None:
        try:
            inherited = str(core(f"tts.{provider}.voice", "") or "").strip()
        except Exception:  # noqa: BLE001 - a core read must not raise
            inherited = ""
        if inherited:
            return inherited
    return fallback


def read_input_text(args: dict) -> str:
    """Resolve text from ``text`` XOR ``input_file`` (exactly one)."""
    text = (args.get("text") or "").strip()
    input_file = (args.get("input_file") or "").strip()
    if text and input_file:
        raise ValueError("provide exactly one of 'text' or 'input_file', not both")
    if text:
        return text
    if input_file:
        return read_file_text(input_file)
    raise ValueError("provide either 'text' (in-chat) or 'input_file' (a file)")


def resolve_voice(base_url: str, voice: str | None,
                  model: str = DEFAULT_MODEL) -> str | None:
    """Validate a voice id against swap's live voice list; raise with the
    available ids on mismatch. ``default``/empty -> None."""
    v = (voice or "").strip().lower()
    if not v or v == "default":
        return None
    voices = list_voices(base_url, model)
    if v in [x.lower() for x in voices]:
        return v
    available = ", ".join(voices) or "default"
    raise ValueError(f"unknown voice '{voice}' for model {model}. "
                     f"Available voices: {available}")


def handle_read(args: dict, **kwargs) -> str:  # noqa: ARG001 - registry passes session kwargs
    """Fast CPU read: one swap call (pocket_tts chunks long text server-side),
    save to output dir. No GPU, never evicts the resident LLM."""
    try:
        text = read_input_text(args)
        if len(text) > MAX_INPUT_CHARS:
            raise ValueError(
                f"text too long: {len(text)} chars (max {MAX_INPUT_CHARS}). "
                "Split it into smaller pieces and call again."
            )
        cfg = _config()
        requested = args.get("voice")
        if not requested or str(requested).strip().lower() == "default":
            requested = cfg["voice_read"]
        voice_id = resolve_voice(cfg["base_url"], requested, model="pocket_tts")
        wav = speech(cfg["base_url"], text, model="pocket_tts", voice=voice_id)
        path = save_audio(Path(cfg["output_dir"]), voice_id or "default",
                          args.get("title"), wav)
        return json.dumps({
            "output_path": str(path),
            "voice": voice_id or "default",
            "chars": len(text),
            "bytes": len(wav),
        })
    except SpeechError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})


def handle(args: dict, **kwargs) -> str:  # noqa: ARG001 - registry passes session kwargs
    try:
        text = read_input_text(args)
        if len(text) > MAX_INPUT_CHARS:
            raise ValueError(
                f"text too long: {len(text)} chars (max {MAX_INPUT_CHARS}). "
                "Split it into smaller pieces and call again."
            )
        cfg = _config()
        requested = args.get("voice")
        if not requested or str(requested).strip().lower() == "default":
            requested = cfg["voice"]
        voice_id = resolve_voice(cfg["base_url"], requested)
        wav = synthesize_audiobook(cfg["base_url"], text, voice=voice_id)
        path = save_audio(Path(cfg["output_dir"]), voice_id or "default",
                          args.get("title"), wav)
        return json.dumps({
            "output_path": str(path),
            "voice": voice_id or "default",
            "chars": len(text),
            "bytes": len(wav),
        })
    except SpeechError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})
