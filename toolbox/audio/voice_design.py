"""VoiceDesign delivery: schema, config, handler, and synthesis.

Pure logic + plain HTTP — no Hermes imports and no cross-tool imports. This
module owns the VoiceDesign request/chunk/merge path independently.

- :func:`synthesize_voice_design` — chunk the script, POST each chunk with
  ``instruct`` to Qwen3 TTS VoiceDesign, merge the chunks.
- :func:`handle_voice_design` — validate ``name``/``instruct``/``text``,
  write ``<slug>.wav``, return the audio path only (no JSON card).
"""

from __future__ import annotations

import io
import json
import os
import re
import urllib.error
import urllib.request
import wave
from pathlib import Path

DEFAULT_BASE_URL = os.environ.get("SWAP_BASE_URL", "http://127.0.0.1:8080")
DEFAULT_VOICE_DESIGN_MODEL = "qwen3_tts_vd"
DEFAULT_BATCH_CHARS = 333
DEFAULT_SILENCE_MS = 150
_TIMEOUT = 600  # per-chunk; a long chunk on the GPU engine is slow


class VoiceDesignError(RuntimeError):
    """VoiceDesign synthesis call failed (unreachable, HTTP error, or non-audio)."""


def default_output_dir() -> str:
    """Where audio lands when ``output_dir`` is not configured."""
    return str(Path.home() / "Music")


def bind_config(getter) -> None:
    """Bind a ``(key, default) -> value`` resolver at registration time."""
    global _CONFIG_GETTER
    _CONFIG_GETTER = getter


_CONFIG_GETTER = None


SCHEMA_VOICE_DESIGN = {
    "name": "voice_design",
    "description": (
        "Synthesize a finished voice-design script with Qwen3 TTS VoiceDesign "
        "using the voice instruct, then write <name>.wav under the output "
        "folder. Returns the audio path only; no JSON card."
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
                "description": "VoiceDesign instruction (the description text).",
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
        "required": ["name", "instruct", "text"],
    },
}


def _non_empty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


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


def split_text(text: str, max_chars: int, min_chunk_chars: int | None = None) -> list[str]:
    """Split *text* into chunks that never break mid-sentence."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    min_len = min_chunk_chars if min_chunk_chars is not None else max(80, max_chars // 2)
    raw_segments: list[str] = []

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]

    def _append_segment(segment: str) -> None:
        if segment.strip():
            raw_segments.append(segment.strip())

    for para in paragraphs:
        if len(para) <= max_chars:
            _append_segment(para)
            continue
        sentence_parts = re.split(r"([.!?\n]+)", para)
        for i in range(0, len(sentence_parts) - 1, 2):
            _append_segment(f"{sentence_parts[i]}{sentence_parts[i + 1]}")
        if len(sentence_parts) % 2 != 0 and sentence_parts[-1].strip():
            _append_segment(sentence_parts[-1])

    chunks: list[str] = []
    buffer = ""
    for segment in raw_segments:
        candidate = f"{buffer} {segment}".strip() if buffer else segment

        if len(candidate) <= max_chars:
            buffer = candidate
            if len(buffer) >= min_len:
                chunks.append(buffer)
                buffer = ""
            continue

        if buffer:
            chunks.append(buffer)
            buffer = ""

        if len(segment) <= max_chars:
            buffer = segment
            continue

        word_chunk = ""
        for word in segment.split(" "):
            word_candidate = f"{word_chunk} {word}".strip()
            if len(word_candidate) <= max_chars:
                word_chunk = word_candidate
            else:
                if word_chunk:
                    chunks.append(word_chunk)
                word_chunk = word
        if word_chunk:
            chunks.append(word_chunk)

    if buffer:
        chunks.append(buffer)

    return [c for c in chunks if c]


def merge_wavs(chunks: list[bytes], silence_ms: int) -> bytes:
    """Concatenate chunk WAVs, inserting *silence_ms* of silence between them."""
    if not chunks:
        raise ValueError("No audio chunks to merge.")
    if len(chunks) == 1:
        return chunks[0]

    fmt: tuple[int, int, int] | None = None
    frames: list[bytes] = []
    for chunk in chunks:
        with wave.open(io.BytesIO(chunk)) as w:
            p = (w.getnchannels(), w.getsampwidth(), w.getframerate())
            if fmt is None:
                fmt = p
            elif p != fmt:
                raise ValueError(f"format mismatch while merging: {p} vs {fmt}")
            frames.append(w.readframes(w.getnframes()))

    if fmt is None:
        raise ValueError("No audio chunks to merge.")

    nchannels, sampwidth, rate = fmt
    silence = b"\x00" * int(rate * silence_ms / 1000.0) * nchannels * sampwidth
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(nchannels)
        w.setsampwidth(sampwidth)
        w.setframerate(rate)
        for i, f in enumerate(frames):
            w.writeframes(f)
            if i < len(frames) - 1:
                w.writeframes(silence)
    return out.getvalue()


def _speech(base_url: str, text: str, *, model: str, instruct: str,
            timeout: int = _TIMEOUT) -> bytes:
    """One VoiceDesign ``POST /v1/audio/speech`` call; returns WAV bytes."""
    payload = {"model": model, "input": text, "instruct": instruct}
    req = urllib.request.Request(
        f"{base_url}/v1/audio/speech",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content_type = resp.headers.get("content-type", "")
            body = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise VoiceDesignError(
            f"swap HTTP {exc.code} on /v1/audio/speech: {detail}"
        ) from exc
    except Exception as exc:  # noqa: BLE001 - connectivity surface as VoiceDesignError
        raise VoiceDesignError(f"swap unreachable at {base_url}: {exc}") from exc
    if not content_type.startswith("audio/"):
        raise VoiceDesignError(f"non-audio response ({content_type}): {body[:200]!r}")
    return body


def synthesize_voice_design(base_url: str, text: str, instruct: str, *,
                            model: str = DEFAULT_VOICE_DESIGN_MODEL,
                            batch_chars: int = DEFAULT_BATCH_CHARS,
                            silence_ms: int = DEFAULT_SILENCE_MS) -> bytes:
    """VoiceDesign synthesis: ``instruct`` sets the voice, ``text`` is spoken."""
    chunks = split_text(text, batch_chars)
    if not chunks:
        raise ValueError("No text to synthesize.")
    wavs = [
        _speech(base_url, chunk, model=model, instruct=instruct, timeout=_TIMEOUT)
        for chunk in chunks
    ]
    return merge_wavs(wavs, silence_ms)


def slugify(title: str) -> str:
    """Free-text filename hint -> safe slug ('' -> 'tts')."""
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", str(title).strip().lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s).strip("-")
    return s or "tts"


def safe_join(root: Path, name: str) -> Path:
    """Join *name* under *root*, refusing traversal and absolute paths."""
    name = name.strip().replace("\\", "/")
    if not name or name in (".", ".."):
        raise ValueError("empty or dot filename")
    if name.startswith("/") or "://" in name:
        raise ValueError(f"absolute or URL path not allowed: {name!r}")
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"unsafe path: {name!r}")
    root_resolved = root.resolve()
    candidate = (root_resolved / name).resolve()
    if not candidate.is_relative_to(root_resolved):
        raise ValueError(f"path escapes output dir: {name!r}")
    return candidate


def handle_voice_design(args: dict, **kwargs) -> str:  # noqa: ARG001
    """Write <name>.wav for a finished voice-design script.

    The audio is the final script synthesized with Qwen3 TTS VoiceDesign,
    using the voice instruct. Returns the audio path only; no JSON card is
    written. Never raises raw.
    """
    try:
        name = str(args.get("name") or "").strip()
        instruct = str(args.get("instruct") or "").strip()
        text = str(args.get("text") or "").strip()
        if not name:
            raise ValueError("provide 'name' (the character name)")
        if not _non_empty_str(instruct):
            raise ValueError(
                "'instruct' must be a non-empty string (the VoiceDesign instruct)"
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