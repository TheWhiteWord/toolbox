"""Shared primitives for voice tools — no qwen3 workflow, no Hermes.

Used by every voice tool: WAV validation, voice-id slugify, script-based
language detection, multipart upload/model listing, and atomic text writes.
Pipeline-specific orchestration lives with the tool (e.g. clone_voice.py).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
import urllib.error
import urllib.request
import wave
from pathlib import Path


class VoiceError(RuntimeError):
    """A voice operation failed (bad input, swap error, or write error)."""

# ── audio ──

def wav_info(path: str | Path) -> dict:
    """Validate a RIFF/WAVE PCM file and return its format + duration."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise VoiceError(f"input file not found: {path}")
    try:
        with wave.open(str(p)) as w:
            frames = w.getnframes()
            rate = w.getframerate()
            return {
                "path": str(p),
                "seconds": round(frames / rate, 3) if rate else 0.0,
                "sample_rate": rate,
                "channels": w.getnchannels(),
                "sample_width": w.getsampwidth(),
            }
    except (wave.Error, EOFError, OSError) as exc:
        raise VoiceError(f"not a readable PCM WAV: {path}: {exc}") from exc


# ── naming / language ──

def slugify_voice(name: str) -> str:
    """Voice id from free text: lowercase, ``[a-z0-9-]``, runs collapsed.

    Returns "" when nothing is left (caller decides whether that is fatal).
    """
    s = re.sub(r"[^a-z0-9]+", "-", str(name).strip().lower()).strip("-")
    return re.sub(r"-{2,}", "-", s)


_LANGUAGE_PATTERNS = (
    (re.compile("[\u3040-\u30FF]"), "ja"),   # kana
    (re.compile("[\uAC00-\uD7AF]"), "ko"),   # Hangul
    (re.compile("[\u4E00-\u9FFF]"), "zh"),   # Han
    (re.compile("[\u0400-\u04FF]"), "ru"),   # Cyrillic
    (re.compile("[\u0600-\u06FF]"), "ar"),   # Arabic
    (re.compile("[\u0370-\u03FF]"), "el"),   # Greek
)


def detect_language(text: str) -> str:
    """Best-effort language code for speech text.

    Script is a good enough signal for the common cases; pass an explicit
    code for anything ambiguous (e.g. a Latin-script language other than
    English).
    """
    sample = str(text)[:4000]
    for pattern, code in _LANGUAGE_PATTERNS:
        if pattern.search(sample):
            return code
    return "en"


# ── HTTP ──

def _multipart(fields: dict, file_path: str | Path) -> tuple[bytes, str]:
    """Encode a multipart form with one WAV upload (stdlib only)."""
    boundary = "----toolbox-audio-" + secrets.token_hex(8)
    chunks = []
    for name, value in fields.items():
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n"
            f"{value}\r\n".encode("utf-8")
        )
    filename = Path(file_path).name
    chunks.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
        f"filename=\"{filename}\"\r\nContent-Type: audio/wav\r\n\r\n".encode("utf-8")
    )
    chunks.append(Path(file_path).read_bytes())
    chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _post_multipart(base_url: str, path: str, fields: dict,
                    file_path: str | Path, timeout: int) -> dict:
    body, content_type = _multipart(fields, file_path)
    req = urllib.request.Request(
        f"{base_url}{path}", data=body,
        headers={"Content-Type": content_type},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise VoiceError(f"HTTP {exc.code} from {path}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001 - connectivity surface as VoiceError
        raise VoiceError(f"cannot reach {base_url} ({path}): {exc}") from exc
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError as exc:
        raise VoiceError(f"non-JSON response from {path}: {raw[:200]!r}") from exc


def _model_ids(base_url: str, timeout: int = 5) -> set[str]:
    try:
        with urllib.request.urlopen(f"{base_url}/v1/models", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        return {str(m["id"]) for m in data.get("data", []) if m.get("id")}
    except Exception as exc:  # noqa: BLE001 - connectivity surface as VoiceError
        raise VoiceError(f"cannot list swap models at {base_url}: {exc}") from exc


# ── atomic writes ──

def _atomic_write(path: Path, text: str) -> None:
    """Replace *path* atomically, preserving its mode."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


