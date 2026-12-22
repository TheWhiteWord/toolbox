"""Audiobook: long-text speech through llama-swap, chunk by chunk.

Pure logic + plain HTTP — no Hermes imports, so apps import this module
directly while the plugin layer (``__init__.py``) is only schemas + config.

- :func:`split_text` — sentence-aligned chunking (never breaks mid-sentence)
- :func:`merge_wavs` — concatenate chunk WAVs with a silence gap (stdlib wave)
- :func:`synthesize_audiobook` — chunk loop over swap's ``/v1/audio/speech``
- :func:`synthesize_voice_design` — same chunk loop with a VoiceDesign
  ``instruct`` (the voice is designed per request; no reference WAV)
- :func:`save_audio` / :func:`safe_join` / :func:`slugify` — output writing
"""
from __future__ import annotations

import io
import json
import re
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

DEFAULT_MODEL = "qwen3_tts"
DEFAULT_VOICE_DESIGN_MODEL = "qwen3_tts_vd"
DEFAULT_BATCH_CHARS = 333
DEFAULT_SILENCE_MS = 150
MAX_INPUT_CHARS = 20_000
_TIMEOUT = 600  # per-chunk; a long chunk on the GPU engine is slow


class SpeechError(RuntimeError):
    """Swap speech call failed (unreachable, HTTP error, or non-audio reply)."""


def split_text(text: str, max_chars: int, min_chunk_chars: int | None = None) -> list[str]:
    """Split *text* into chunks that never break mid-sentence.

    Layered boundaries, most-natural first:
      1. paragraph breaks (blank lines) — prefer chunk ends at paragraph ends
      2. sentence boundaries (``.!?`` + newlines) within an oversized paragraph
      3. word boundaries within an oversized sentence
      4. an oversized single word stands as its own chunk
    """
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
        # Newlines count as boundaries too, so poetry lines stay intact.
        sentence_parts = re.split(r"([.!?\n]+)", para)
        for i in range(0, len(sentence_parts) - 1, 2):
            _append_segment(f"{sentence_parts[i]}{sentence_parts[i + 1]}")
        if len(sentence_parts) % 2 != 0 and sentence_parts[-1].strip():
            _append_segment(sentence_parts[-1])

    # Pack segments into chunks; never exceed max_chars per chunk.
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
    """Concatenate chunk WAVs, inserting *silence_ms* of silence between them.

    All chunks must share one format (channels, sample width, rate) — the
    speech endpoint always emits the same format per model, so this holds.
    A single chunk is returned as-is.
    """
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


def _speech_payload(model: str, text: str, voice: str | None,
                    instruct: str | None) -> dict:
    payload: dict = {"model": model, "input": text}
    if voice:
        payload["voice"] = voice
    if instruct:
        payload["instruct"] = instruct
    return payload


def _reject_voice_and_instruct(voice: str | None, instruct: str | None) -> None:
    """VoiceDesign uses ``instruct``; clone/Base uses ``voice``.

    The two are mutually exclusive. Sending both would leave the selected
    voice vs. the instruction ambiguous (some engines let the instruction
    win), so refuse the combination instead of guessing.
    """
    if voice and instruct:
        raise ValueError(
            "voice and instruct are mutually exclusive: use 'voice' for an "
            "existing/clone voice or 'instruct' for VoiceDesign, not both"
        )


def speech(base_url: str, text: str, model: str = DEFAULT_MODEL,
           voice: str | None = None, instruct: str | None = None,
           timeout: int = _TIMEOUT) -> bytes:
    """One ``POST /v1/audio/speech`` call; returns WAV bytes.

    Long text is fine on pocket_tts: the server chunks it at sentence
    boundaries and concatenates into one result (audiocpp model_specs,
    pocket_tts.md:146). No client-side split needed.

    ``instruct`` is the Qwen3 VoiceDesign style/voice instruction. It is
    omitted for Base/clone requests, whose voice comes from ``voice``.
    ``voice`` and ``instruct`` are mutually exclusive.
    """
    _reject_voice_and_instruct(voice, instruct)
    payload = _speech_payload(model, text, voice, instruct)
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
        raise SpeechError(f"swap HTTP {exc.code} on /v1/audio/speech: {detail}") from exc
    except Exception as exc:  # noqa: BLE001 - connectivity surface as SpeechError
        raise SpeechError(f"swap unreachable at {base_url}: {exc}") from exc
    if not content_type.startswith("audio/"):
        raise SpeechError(f"non-audio response ({content_type}): {body[:200]!r}")
    return body


def read_file_text(path: str) -> str:
    """Read a document (.txt, .md, ...) to text for speech."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise ValueError(f"input file not found: {path}")
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc


def list_voices(base_url: str, model: str = DEFAULT_MODEL) -> list[str]:
    """Voice ids from ``GET /v1/audio/voices`` — answered from swap config,
    does not start the model."""
    try:
        with urllib.request.urlopen(
            f"{base_url}/v1/audio/voices?model={model}", timeout=5,
        ) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001 - connectivity surface as SpeechError
        raise SpeechError(f"cannot list voices from {base_url}: {exc}") from exc
    return [str(v) for v in data.get("voices", [])]


def synthesize_audiobook(base_url: str, text: str, *,
                          model: str = DEFAULT_MODEL,
                          voice: str | None = None,
                          instruct: str | None = None,
                          batch_chars: int = DEFAULT_BATCH_CHARS,
                          silence_ms: int = DEFAULT_SILENCE_MS) -> bytes:
    """High-quality long-file read: split, synthesize each chunk in the same
    voice, merge with a silence gap. Returns the merged WAV bytes.

    ``voice`` and ``instruct`` are mutually exclusive: ``tts_audiobook``
    passes a voice, ``voice_design_deliver`` passes an instruct without a
    voice. Supplying both raises instead of letting the instruction override
    the selected voice.
    """
    _reject_voice_and_instruct(voice, instruct)
    chunks = split_text(text, batch_chars)
    if not chunks:
        raise ValueError("No text to synthesize.")
    # ponytail: sequential chunks — the model is one process behind swap;
    # parallelize only if a measured long render is too slow.
    wavs = [speech(base_url, c, model, voice, instruct) for c in chunks]
    return merge_wavs(wavs, silence_ms)


def synthesize_voice_design(base_url: str, text: str, instruct: str, *,
                            model: str = DEFAULT_VOICE_DESIGN_MODEL,
                            batch_chars: int = DEFAULT_BATCH_CHARS,
                            silence_ms: int = DEFAULT_SILENCE_MS) -> bytes:
    """VoiceDesign synthesis: ``instruct`` sets the voice, ``text`` is spoken.

    Chunks like the audiobook path so a long script stays within the server's
    comfortable request size; every chunk uses the same instruction.
    """
    return synthesize_audiobook(
        base_url, text, model=model, instruct=instruct,
        batch_chars=batch_chars, silence_ms=silence_ms,
    )


def slugify(title: str) -> str:
    """Free-text filename hint -> safe slug ('' -> 'tts')."""
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", str(title).strip().lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s).strip("-")
    return s or "tts"


def safe_join(root: Path, name: str) -> Path:
    """Join *name* under *root*, refusing traversal and absolute paths.

    The agent supplies only a filename hint; the write boundary lives here.
    """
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


def save_audio(root: Path, voice: str, title: str | None, wav: bytes) -> Path:
    """Write *wav* under *root* with a safe slugged name; return the path."""
    root.mkdir(parents=True, exist_ok=True)
    default_name = f"tts_{voice or 'default'}_{time.strftime('%Y%m%d-%H%M%S')}"
    path = safe_join(root, f"{slugify(title or default_name)}.wav")
    path.write_bytes(wav)
    return path
