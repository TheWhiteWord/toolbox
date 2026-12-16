#!/usr/bin/env python3
"""Local voice bridge for Mistral Vibe (VS Code extension / vibe-acp).

Vibe's voice features always speak the Mistral wire protocol, against whatever
api_base their configured voice provider names:

  WS   /v1/audio/transcriptions/realtime   dictation (voxtral realtime protocol)
  POST /v1/audio/speech                     narration (JSON in, base64 WAV out)

This bridge implements both on top of llama-swap's OpenAI-style audio endpoints,
the same swap the Hermes plugin in toolbox/utils uses:

  POST /v1/audio/transcriptions   qwen3_asr — WAV uploads only, so the live
                                   PCM the extension streams is wrapped as
                                   WAV in memory (toolbox swap.transcribe_pcm)
  POST /v1/audio/speech            pocket_tts / qwen3_tts — always answers
                                   RIFF/WAVE whatever response_format asked

No API key: the Authorization header Vibe sends is accepted and ignored.
Run with: uv run --with aiohttp python vibe_voice_bridge.py

Environment:
  VOICE_BRIDGE_HOST          listen host           (default 127.0.0.1)
  VOICE_BRIDGE_PORT          listen port           (default 8766)
  SWAP_BASE_URL              llama-swap base       (default http://127.0.0.1:8080,
  SWAP_AUDIO_BASE_URL        older alias, same order as toolbox)
  VOICE_BRIDGE_STT_MODEL     swap model for WS STT (default qwen3_asr)
  VOICE_BRIDGE_TTS_MODEL     swap model when the request's is not served
                             (default pocket_tts)
  VOICE_BRIDGE_TTS_VOICE     voice used when the request's is unknown to swap
                             (default eve)
  VOICE_BRIDGE_STT_LANGUAGE  "en" (default) pins English; "" lets qwen3_asr
                             auto-detect the spoken language; "client" passes
                             through the language Vibe sends (its
                             voice.language setting).
  VOICE_BRIDGE_STT_CHUNK_SECONDS  live-caption window: every this many seconds
                             of audio a small swap POST emits one
                             transcription.text.delta fragment, so text builds
                             while dictating and the final end-time POST only
                             covers the tail — Vibe cancels a transcription
                             task whose drain (10 s) a whole-utterance POST
                             would blow on long dictations. 0 disables
                             partials (one whole-utterance POST at end).
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import os
import sys
import uuid
import wave
from typing import Any, Optional

from aiohttp import ClientSession, ClientTimeout, FormData, web

log = logging.getLogger("voice-bridge")

SWAP_ENV = ("SWAP_BASE_URL", "SWAP_AUDIO_BASE_URL")
DEFAULT_SWAP_BASE = "http://127.0.0.1:8080"


def swap_base() -> str:
    for name in SWAP_ENV:
        value = os.environ.get(name, "").strip()
        if value:
            return value.rstrip("/")
    return DEFAULT_SWAP_BASE


def env_str(name: str, default: str) -> str:
    value = os.environ.get(name, "")
    return value if value != "" or not default else default


def env_or_default(name: str, default: str) -> str:
    """The env value verbatim when set (even empty), else the default.

    Unlike env_str this lets VOICE_BRIDGE_STT_LANGUAGE="" mean "auto-detect"
    instead of falling back to the pinned default.
    """
    return os.environ.get(name, default)


def wav_from_pcm(pcm: bytes, rate: int) -> bytes:
    """Wrap raw int16 mono PCM as RIFF/WAVE — swap's STT takes WAV uploads only."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm[: len(pcm) - len(pcm) % 2])
    return buf.getvalue()


def pick_cut(buffer: bytearray, start: int, target: int, end: int,
             rate: int) -> int:
    """Cut windows at a real pause near *target*, never through a word.

    Windowed transcription cuts audio wherever the window falls; cutting
    mid-word hurts the text. This searches a +/-1.5 s neighbourhood for a
    run of consecutive near-silent 20 ms frames — an actual pause between
    words or sentences — and cuts at its end. Without one (continuous
    speech), the blind target position stands: a pause that does not exist
    must not be invented, and the quietest phoneme is not a word boundary.
    """
    frame_bytes = max(2, int(rate * 0.02) * 2)   # one 20 ms s16le frame
    slack = int(rate * 1.5) * 2
    lo = max(start + int(rate * 0.75) * 2, target - slack)
    hi = min(end, target + slack)
    if hi - lo < 2 * frame_bytes:
        return min(target, end)
    view = memoryview(buffer)
    energies = []
    for pos in range(lo, hi - frame_bytes + 1, frame_bytes):
        energy = 0
        chunk = view[pos:pos + frame_bytes]
        for i in range(0, frame_bytes - 1, 4):  # every other sample is enough
            v = int.from_bytes(chunk[i:i + 2], "little", signed=True)
            energy += v * v
        energies.append((pos, energy))
    if not energies:
        return min(target, end)
    mean = sum(e for _, e in energies) / len(energies)
    if mean <= 0:
        return lo  # the whole neighbourhood is silence; cut where it starts
    quiet = 0.1 * mean
    run = 0
    for pos, energy in energies:
        if energy < quiet:
            run += 1
            if run >= 4:                     # ~80 ms of real pause
                return pos + frame_bytes
        else:
            run = 0
    return min(target, end)


class SwapClient:
    """The two llama-swap audio calls the bridge needs, nothing else."""

    def __init__(self, session: ClientSession) -> None:
        self._session = session

    async def speech(self, text: str, model: str, voice: Optional[str]) -> bytes:
        payload: dict[str, Any] = {"model": model, "input": text,
                                   "response_format": "wav"}
        if voice:
            payload["voice"] = voice
        async with self._session.post(f"{swap_base()}/v1/audio/speech",
                                      json=payload) as resp:
            body = await resp.read()
            if resp.status != 200:
                raise RuntimeError(f"swap speech -> HTTP {resp.status}: "
                                   f"{body[:300]!r}")
            return body

    async def transcribe(self, wav_bytes: bytes, model: str,
                         language: Optional[str]) -> str:
        form = FormData()
        form.add_field("model", model)
        if language:
            form.add_field("language", language)
        form.add_field("file", wav_bytes, filename="utterance.wav",
                       content_type="audio/wav")
        async with self._session.post(
                f"{swap_base()}/v1/audio/transcriptions", data=form) as resp:
            body = await resp.read()
            if resp.status != 200:
                raise RuntimeError(f"swap transcription -> HTTP {resp.status}: "
                                   f"{body[:300]!r}")
            try:
                return str(json.loads(body.decode("utf-8", "replace")).get("text") or "")
            except ValueError as exc:
                raise RuntimeError(f"unreadable swap answer: {exc}") from exc

    async def voices(self, model: str) -> list[str]:
        async with self._session.get(f"{swap_base()}/v1/audio/voices",
                                     params={"model": model}) as resp:
            if resp.status != 200:
                return []
            try:
                data = await resp.json(content_type=None)
            except Exception:  # noqa: BLE001 - availability, not correctness
                return []
            return [str(v) for v in (data.get("voices") or []) if str(v).strip()]


def stt_language(client_language: Optional[str]) -> Optional[str]:
    """Resolve the language swap gets: pinned, passthrough, or auto-detect."""
    setting = env_or_default("VOICE_BRIDGE_STT_LANGUAGE", "en")
    if setting == "client":
        return (client_language or "").strip() or None
    return setting.strip() or None


async def handle_health(request: web.Request) -> web.Response:
    return web.Response(text="OK")


async def handle_voices(request: web.Request) -> web.Response:
    swap: SwapClient = request.app["swap"]
    model = request.query.get("model") or "pocket_tts"
    return web.json_response({"voices": await swap.voices(model)})


async def handle_speech(request: web.Request) -> web.Response:
    """Mistral's /v1/audio/speech: JSON in, {"audio_data": base64 wav} out."""
    swap: SwapClient = request.app["swap"]
    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001 - bad body is a 400, not a crash
        return web.json_response({"message": f"invalid JSON body: {exc}"},
                                 status=400)
    text = str(body.get("input") or "").strip()
    if not text:
        return web.json_response({"message": "empty input"}, status=400)

    requested_model = str(body.get("model") or "")
    default_model = env_or_default("VOICE_BRIDGE_TTS_MODEL", "pocket_tts")
    default_voice = env_or_default("VOICE_BRIDGE_TTS_VOICE", "eve")
    voice = str(body.get("voice_id") or body.get("voice") or "").strip() or None

    # The extension may name a voice swap does not serve (a leftover Mistral
    # narrator voice). Try as asked, then the requested model without a voice,
    # then the defaults — so narration works before anyone edits settings.
    attempts: list[tuple[str, Optional[str]]] = []
    if requested_model and voice:
        attempts.append((requested_model, voice))
    if requested_model:
        attempts.append((requested_model, None))
    attempts.append((default_model, default_voice))

    last_error = "no attempt made"
    for model, try_voice in attempts:
        try:
            audio = await swap.speech(text, model, try_voice)
        except Exception as exc:  # noqa: BLE001 - fall through to the next combo
            last_error = str(exc)
            log.warning("speech attempt model=%s voice=%s failed: %s",
                        model, try_voice, exc)
            continue
        return web.json_response({"audio_data": base64.b64encode(audio).decode("ascii")})
    return web.json_response({"message": last_error}, status=502)


async def handle_realtime(request: web.Request) -> web.WebSocketResponse:
    """Mistral's realtime transcription protocol, backed by swap POSTs.

    Vibe's client connects, waits for session.created, sends session.update,
    then input_audio.append chunks followed by input_audio.flush and
    input_audio.end, and consumes events until transcription.done. The swap
    backend recognizes whole files only, so audio is buffered — but not into
    one file: while recording, every CHUNK_SECONDS of audio is POSTed as its
    own WAV and the text arrives as a transcription.text.delta fragment (the
    extension appends fragments live). At end only the untranscribed tail is
    POSTed, because Vibe drains a stopped transcription task after 10 s —
    a whole-utterance POST on a long dictation would be cancelled mid-flight.
    """
    swap: SwapClient = request.app["swap"]
    stt_model = env_or_default("VOICE_BRIDGE_STT_MODEL", "qwen3_asr")
    requested = request.query.get("model") or stt_model
    chunk_seconds = float(env_or_default("VOICE_BRIDGE_STT_CHUNK_SECONDS", "5"))

    ws = web.WebSocketResponse()
    await ws.prepare(request)

    session: dict[str, Any] = {
        "model": requested,
        "audio_format": {"encoding": "pcm_s16le", "sample_rate": 16000},
        "language": None,
        "request_id": str(uuid.uuid4()),
        "target_streaming_delay_ms": None,
    }
    buffer = bytearray()
    fragments: list[str] = []   # emitted delta texts, joined for the final done
    cursor = 0                  # buffer bytes already covered by a fragment
    finishing = False           # end seen: stop slicing new windows
    failed = False              # swap unreachable mid-session: partials stop

    async def send(message: dict[str, Any]) -> None:
        await ws.send_str(json.dumps(message))

    def sample_rate() -> int:
        return int((session.get("audio_format") or {}).get("sample_rate") or 16000)

    async def transcribe_slice(start: int, end: int) -> str:
        rate = sample_rate()
        return await swap.transcribe(wav_from_pcm(bytes(buffer[start:end]), rate),
                                      stt_model, stt_language(session.get("language")))

    async def emit_fragment(text: str) -> None:
        fragments.append(text)
        if text:
            await send({"type": "transcription.text.delta", "text": text})

    await send({"type": "session.created", "session": session})

    async def pump() -> None:
        """Slice windows off the buffer and emit their text as deltas."""
        nonlocal cursor, failed
        while not finishing and not failed:
            await asyncio.sleep(0.25)
            rate = sample_rate()
            window_bytes = int(chunk_seconds * rate) * 2  # s16le mono
            if window_bytes <= 0 or len(buffer) - cursor < window_bytes:
                continue
            end = pick_cut(buffer, cursor, cursor + window_bytes,
                           len(buffer), rate)
            try:
                await emit_fragment(await transcribe_slice(cursor, end))
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - keep the session alive
                log.warning("partial transcription failed: %s", exc)
                failed = True
            else:
                cursor = end

    pump_task: Optional[asyncio.Task] = None
    if chunk_seconds > 0:
        pump_task = asyncio.create_task(pump())

    async def finish() -> None:
        """Transcribe the remaining tail, then the final done event."""
        nonlocal finishing, cursor
        finishing = True
        if pump_task is not None:
            pump_task.cancel()
            try:
                await pump_task
            except asyncio.CancelledError:
                pass
        if not buffer:
            await send({"type": "transcription.done", "model": requested,
                        "text": ""})
            return
        try:
            if cursor < len(buffer):
                await emit_fragment(await transcribe_slice(cursor, len(buffer)))
                cursor = len(buffer)
        except Exception as exc:  # noqa: BLE001 - the client shows the message
            log.error("transcription failed: %s", exc)
            await send({"type": "error",
                       "error": {"code": 502, "message": str(exc)}})
            await send({"type": "transcription.done", "model": requested,
                        "text": ""})
            return
        text = " ".join(fragment for fragment in fragments if fragment)
        await send({"type": "transcription.done", "model": requested,
                    "text": text})

    try:
        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                payload = msg.data
            elif msg.type == web.WSMsgType.BINARY:
                payload = msg.data.decode("utf-8", "replace")
            else:
                continue
            try:
                message = json.loads(payload)
            except ValueError:
                continue
            kind = message.get("type")
            if kind == "input_audio.append":
                chunk = message.get("audio")
                if isinstance(chunk, str) and chunk:
                    try:
                        buffer.extend(base64.b64decode(chunk))
                    except Exception:  # noqa: BLE001 - a bad chunk is skipped
                        log.warning("dropping undecodable audio chunk")
            elif kind == "input_audio.flush":
                # Swap recognizes whole utterances; the final end right after
                # carries the single transcription, so flush is a no-op here.
                continue
            elif kind == "input_audio.end":
                await finish()
                break
            elif kind == "session.update":
                payload_session = message.get("session")
                if isinstance(payload_session, dict):
                    if isinstance(payload_session.get("audio_format"), dict):
                        session["audio_format"] = payload_session["audio_format"]
                    if payload_session.get("language") is not None:
                        session["language"] = payload_session.get("language")
                    if payload_session.get("target_streaming_delay_ms") is not None:
                        session["target_streaming_delay_ms"] = \
                            payload_session.get("target_streaming_delay_ms")
                await send({"type": "session.updated", "session": session})
            # Unknown types (future protocol additions) are ignored.
    except asyncio.CancelledError:
        raise
    finally:
        # A close without input_audio.end means the user cancelled the
        # recording: the answer would reach nobody, so just stop the pump
        # and let the socket close — no wasted transcription.
        if pump_task is not None:
            pump_task.cancel()
            try:
                await pump_task
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001 - already going away
                pass
    return ws


def build_app(swap: SwapClient) -> web.Application:
    app = web.Application()
    app["swap"] = swap
    app.router.add_get("/health", handle_health)
    app.router.add_get("/v1/audio/voices", handle_voices)
    app.router.add_post("/v1/audio/speech", handle_speech)
    app.router.add_get("/v1/audio/transcriptions/realtime", handle_realtime)
    return app


async def main() -> None:
    logging.basicConfig(level=os.environ.get("VOICE_BRIDGE_LOG_LEVEL", "INFO"),
                        stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(message)s")
    host = env_str("VOICE_BRIDGE_HOST", "127.0.0.1")
    port = int(env_str("VOICE_BRIDGE_PORT", "8766"))
    session = ClientSession(timeout=ClientTimeout(total=600))
    swap = SwapClient(session)
    app = build_app(swap)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()
    log.info("voice bridge on http://%s:%d -> swap %s (stt=%s tts=%s voice=%s lang=%s chunk=%ss)",
             host, port, swap_base(),
             env_or_default("VOICE_BRIDGE_STT_MODEL", "qwen3_asr"),
             env_or_default("VOICE_BRIDGE_TTS_MODEL", "pocket_tts"),
             env_or_default("VOICE_BRIDGE_TTS_VOICE", "eve"),
             env_or_default("VOICE_BRIDGE_STT_LANGUAGE", "en"),
             env_or_default("VOICE_BRIDGE_STT_CHUNK_SECONDS", "5"))
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await runner.cleanup()
        await session.close()


if __name__ == "__main__":
    asyncio.run(main())
