"""llama-swap audio endpoints — plain HTTP, no Hermes imports.

Shared by the three providers in :mod:`providers` and testable on its own:

    POST /v1/audio/speech           text -> RIFF/WAVE 24 kHz mono (bytes)
    POST /v1/audio/speech (SSE)     text -> base64 int16 PCM deltas
    POST /v1/audio/transcriptions   file -> {"text": ...}
    GET  /v1/audio/voices?model=…   -> {"voices": [...]}, from config capabilities
    GET  /health                    -> liveness, starts no model

The speech endpoint ignores ``response_format`` and always answers RIFF/WAVE,
so callers name the file ``.wav`` whatever they asked for.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Iterator, Optional

DEFAULT_BASE = "http://127.0.0.1:8080"
# SWAP_BASE_URL is the toolbox name; SWAP_AUDIO_BASE_URL is the older one from
# the standalone plugin, kept so an existing shell profile keeps working.
BASE_ENV = ("SWAP_BASE_URL", "SWAP_AUDIO_BASE_URL")
DEFAULT_TIMEOUT = 600
HEALTH_TTL = 60.0

_health_cache: dict[str, tuple[float, bool]] = {}
_health_lock = threading.Lock()


class SwapError(RuntimeError):
    """A swap audio call failed: unreachable, HTTP error, or an unreadable answer."""


def default_base() -> str:
    """Configured env base, else loopback."""
    for name in BASE_ENV:
        value = os.environ.get(name, "").strip()
        if value:
            return value.rstrip("/")
    return DEFAULT_BASE


def _get(base_url: str, path: str, timeout: int) -> bytes:
    try:
        with urllib.request.urlopen(f"{base_url}{path}", timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise SwapError(f"GET {path} -> HTTP {exc.code}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001 - connectivity surfaces as SwapError
        raise SwapError(f"cannot reach {base_url}: {exc}") from exc


def _post(base_url: str, path: str, payload: dict, timeout: int) -> bytes:
    req = urllib.request.Request(
        f"{base_url}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise SwapError(f"POST {path} -> HTTP {exc.code}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001 - connectivity surfaces as SwapError
        raise SwapError(f"cannot reach {base_url}: {exc}") from exc


def health(base_url: str, ttl: float = HEALTH_TTL, timeout: int = 1) -> bool:
    """Liveness of swap, cached for *ttl* seconds. Starts no model.

    The provider picker calls this on every paint and the provider ABC asks
    for no network call at all, so the answer is cached and a miss is cheap.
    ``ttl=0`` forces a fresh probe.
    """
    if ttl > 0:
        with _health_lock:
            hit = _health_cache.get(base_url)
        if hit is not None and (time.monotonic() - hit[0]) < ttl:
            return hit[1]
    try:
        with urllib.request.urlopen(f"{base_url}/health", timeout=timeout) as resp:
            ok = getattr(resp, "status", 200) == 200
    except Exception:  # noqa: BLE001 - availability must never raise
        ok = False
    if ttl > 0:
        with _health_lock:
            _health_cache[base_url] = (time.monotonic(), ok)
    return ok


def speech(base_url: str, text: str, *, model: str, voice: Optional[str] = None,
           timeout: int = DEFAULT_TIMEOUT) -> bytes:
    """Synthesize *text* to WAV bytes in one call."""
    payload: dict[str, Any] = {"model": model, "input": text,
                               "response_format": "wav"}
    if voice:
        payload["voice"] = voice
    return _post(base_url, "/v1/audio/speech", payload, timeout)


def voices(base_url: str, model: str, timeout: int = 5) -> list[str]:
    """Voice ids swap reports for *model*, answered from config capabilities."""
    raw = _get(base_url, f"/v1/audio/voices?model={model}", timeout)
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError as exc:
        raise SwapError(f"unreadable voice list from {base_url}: {exc}") from exc
    return [str(v) for v in (data.get("voices") or []) if str(v).strip()]


def stream_pcm(base_url: str, text: str, *, model: str,
               voice: Optional[str] = None,
               timeout: int = DEFAULT_TIMEOUT) -> Iterator[bytes]:
    """Yield raw int16 PCM as the server generates it (SSE deltas).

    Needs the model launched in streaming mode; an offline-mode server refuses
    ``stream_format`` and the caller falls back to :func:`speech`.
    """
    import base64

    payload: dict[str, Any] = {"model": model, "input": text, "stream_format": "sse"}
    if voice:
        payload["voice"] = voice
    req = urllib.request.Request(
        f"{base_url}/v1/audio/speech",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Accept": "text/event-stream"},
    )
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - connectivity surfaces as SwapError
        raise SwapError(f"cannot stream from {base_url}: {exc}") from exc
    with resp:
        for raw in resp:
            line = raw.strip()
            if not line.startswith(b"data: "):
                continue
            data = line[6:]
            if data == b"[DONE]":
                return
            try:
                event = json.loads(data)
            except ValueError:
                continue
            chunk = event.get("audio")
            if event.get("type") == "speech.audio.delta" and chunk:
                yield base64.b64decode(chunk)


def _mime_for(path: str) -> str:
    lower = path.lower()
    for suffix, mime in ((".mp3", "audio/mpeg"), (".mpga", "audio/mpeg"),
                         (".ogg", "audio/ogg"), (".m4a", "audio/mp4"),
                         (".flac", "audio/flac"), (".webm", "audio/webm")):
        if lower.endswith(suffix):
            return mime
    return "audio/wav"


def transcribe(base_url: str, file_path: str, *, model: str = "qwen3_asr",
               language: Optional[str] = None,
               timeout: int = DEFAULT_TIMEOUT) -> str:
    """Transcribe one audio file; returns the text. Raises on failure."""
    boundary = "swap-audio-" + os.urandom(8).hex()
    with open(file_path, "rb") as fh:
        audio = fh.read()

    def field(name: str, value: str) -> bytes:
        return (f"--{boundary}\r\nContent-Disposition: form-data; "
                f'name="{name}"\r\n\r\n{value}\r\n').encode("utf-8")

    body = field("model", model)
    if language:
        body += field("language", language)
    body += (f"--{boundary}\r\nContent-Disposition: form-data; "
             f'name="file"; filename="{os.path.basename(file_path)}"\r\n'
             f"Content-Type: {_mime_for(file_path)}\r\n\r\n").encode("utf-8")
    body += audio + b"\r\n" + f"--{boundary}--\r\n".encode("utf-8")

    req = urllib.request.Request(
        f"{base_url}/v1/audio/transcriptions", data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise SwapError(f"transcription -> HTTP {exc.code}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001 - connectivity surfaces as SwapError
        raise SwapError(f"cannot transcribe via {base_url}: {exc}") from exc
    return str(data.get("text") or "")


def pick_voice(*candidates: Optional[str],
               available: Optional[list[str]] = None) -> Optional[str]:
    """The first non-empty candidate, else the first available voice.

    Precedence is the caller's order (explicit, plugin setting, core config,
    the model's own default); ``available`` is only consulted as a last
    resort, so nothing pays for the catalog unless it has to.
    """
    for candidate in candidates:
        value = str(candidate or "").strip()
        if value:
            return value
    return available[0] if available else None


def ok_envelope(text: str, provider: str) -> dict[str, Any]:
    """Transcription success envelope (the ABC's contract)."""
    return {"success": True, "transcript": text, "provider": provider}


def error_envelope(provider: str, exc: BaseException) -> dict[str, Any]:
    """Transcription failure envelope; ``transcribe`` must never raise."""
    return {"success": False, "transcript": "", "provider": provider,
            "error": str(exc)}
