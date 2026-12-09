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
        "Synthesize a long file (or long in-chat text) into a high-quality audio "
        "file (WAV) using the local qwen3_tts clone engine — the 'audiobook' "
        "path. Use this when you want an expressive, higher-quality read of a "
        "longer piece (e.g. a chapter or story); use the profile's TTS "
        "provider for short replies. Provide 'text' for text already in the "
        "conversation, or 'input_file' for text in a file (.txt, .md, ...). "
        "The text is split into sentence-aligned chunks, synthesized in one "
        "consistent voice, and merged into a single WAV saved to the "
        "configured output folder; return the output_path as MEDIA:<path> so "
        "it plays inline. Slower than plain TTS (GPU engine, chunk-by-chunk)."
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
                "description": "Path to a text file (.txt, .md, ...) to read and speak. Provide exactly one of text or input_file.",
            },
            "voice": {
                "type": "string",
                "description": (
                    "Voice id. Omit (or 'default') for the configured voice. "
                    "Any clone voice registered in the swap config (e.g. "
                    "'bella', 'clara'). Available voices: GET /v1/audio/voices."
                ),
            },
            "batch_chars": {
                "type": "integer",
                "description": (
                    "Optional chunk size (chars), sentence-aligned. Default "
                    "333. Only change if you hit engine context limits."
                ),
            },
            "title": {
                "type": "string",
                "description": "Optional filename hint for the saved audio (extension added automatically).",
            },
        },
        "required": [],
    },
}


SCHEMA_READ = {
    "name": "tts_read",
    "description": (
        "Turn text into a listenable audio file (WAV) using the fast CPU "
        "TTS engine (pocket_tts) — for 'read this to me' jobs: an article, a "
        "document, in-chat text. Much faster and lighter than tts_audiobook "
        "(no GPU, never evicts the local LLM) at lower narration quality. "
        "Provide 'text' directly, or 'input_file' for a document "
        "(.txt, .md, ...). The WAV is saved to the configured output folder; "
        "return the output_path as MEDIA:<path> so it plays inline. Use "
        "tts_audiobook instead for high-quality long narration (stories, "
        "chapters) in a clone voice."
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
                "description": "Path to a text document (.txt, .md, ...) to read aloud. Provide exactly one of text or input_file.",
            },
            "voice": {
                "type": "string",
                "description": (
                    "Voice id. Omit (or 'default') for the configured voice. "
                    "pocket_tts catalog voices (e.g. 'alba', 'anna'). "
                    "Available voices: GET /v1/audio/voices."
                ),
            },
            "title": {
                "type": "string",
                "description": "Optional filename hint for the saved audio (extension added automatically).",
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
        wav = synthesize_audiobook(
            cfg["base_url"], text,
            voice=voice_id,
            batch_chars=int(args.get("batch_chars") or 333),
        )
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
