"""``tts_audiobook`` + ``tts_read`` agent tools: schemas + handlers.

Config (Hermes ``config.yaml``):

    toolbox_audio:
      base_url: http://127.0.0.1:8080   # llama-swap (default)
      output_dir: /home/davide/Music    # where saved audio lands
      voice: clara                     # tts_audiobook default (qwen3_tts clone)
      voice_read: alba                 # tts_read default (pocket_tts catalog)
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

CONFIG_KEY = "toolbox_audio"
SWAP_BASE = os.environ.get("SWAP_BASE_URL", "http://127.0.0.1:8080")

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
    """Read the ``toolbox_audio:`` block from Hermes config.yaml; defaults
    when missing/broken (handler surfaces real errors at call time)."""
    base = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    try:
        import yaml

        data = yaml.safe_load(
            (base / "config.yaml").read_text(encoding="utf-8")) or {}
        block = data.get(CONFIG_KEY) or {}
    except Exception:  # noqa: BLE001 - unreadable config -> defaults
        block = {}
    return {
        "base_url": str(block.get("base_url") or SWAP_BASE).rstrip("/"),
        "output_dir": str(block.get("output_dir") or "/home/davide/Music"),
        "voice": str(block.get("voice") or "clara"),
        "voice_read": str(block.get("voice_read") or "alba"),
    }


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
