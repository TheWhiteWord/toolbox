"""Hermes provider adapters over :mod:`swap` — no agent tools here.

Three registrations, all named by swap's model ids so the core config selects
them: ``tts.provider: pocket_tts`` / ``qwen3_tts`` and ``stt.provider:
qwen3_asr``. The base URL is injected by ``register()``; nothing is read from a
module global.
"""
from __future__ import annotations

import os
from typing import Any, Iterator, Optional

from agent.transcription_provider import TranscriptionProvider
from agent.tts_provider import TTSProvider

from . import swap

STREAM_SAMPLE_RATE = 24000


def _core_section(section: str, provider: str, key: str) -> str:
    """One value from ``<section>.<provider>.<key>`` — where Hermes's own
    pickers write (``tts.pocket_tts.voice``, ``stt.qwen3_asr.language``).

    Read through ``load_config`` rather than the private
    ``tools.tts_tool._load_tts_config`` (catalog rule 9), so one setting serves
    both Hermes and the toolbox audio tools.
    """
    try:
        from hermes_cli.config import load_config
        node = ((load_config() or {}).get(section) or {}).get(provider)
        return str((node or {}).get(key) or "").strip() if isinstance(node, dict) else ""
    except Exception:  # noqa: BLE001 - a config read must not break a provider
        return ""


def _core_voice(provider: str) -> str:
    return _core_section("tts", provider, "voice")


def _core_language(provider: str) -> str:
    return _core_section("stt", provider, "language")


class _SwapTTS(TTSProvider):
    """Base for the two swap TTS models: one POST per speak."""

    model_id: str = ""
    # Raw int16 mono PCM the SSE deltas carry (verified live on audiocpp 0.9.7).
    streams_pcm = True
    stream_sample_rate: Optional[int] = STREAM_SAMPLE_RATE

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    @property
    def name(self) -> str:
        return self.model_id

    def is_available(self) -> bool:
        return swap.health(self.base_url)

    def list_voices(self) -> list[dict[str, Any]]:
        try:
            return [{"id": v, "display": v}
                    for v in swap.voices(self.base_url, self.model_id)]
        except swap.SwapError:
            return []

    def _voice(self, explicit: Optional[str]) -> Optional[str]:
        """Explicit, then ``tts.<model>.voice``, then swap's first voice — the
        catalog is only fetched when there is nothing to go on."""
        configured = _core_voice(self.name)
        if explicit or configured:
            return swap.pick_voice(explicit, configured)
        return swap.pick_voice(None, None, [v["id"] for v in self.list_voices()])

    def stream(self, text: str, *, voice: Optional[str] = None,
               model: Optional[str] = None, format: str = "pcm",
               **extra: Any) -> Iterator[bytes]:
        yield from swap.stream_pcm(self.base_url, text, model=self.model_id,
                                   voice=self._voice(voice))

    def synthesize(self, text: str, output_path: str, *,
                   voice: Optional[str] = None, model: Optional[str] = None,
                   speed: Optional[float] = None, format: str = "wav",
                   **extra: Any) -> str:
        audio = swap.speech(self.base_url, text, model=self.model_id,
                            voice=self._voice(voice))
        # The endpoint ignores response_format and always emits RIFF/WAVE, so
        # the written file carries .wav whatever extension it was handed.
        path = (output_path if output_path.endswith(".wav")
                else os.path.splitext(output_path)[0] + ".wav")
        with open(path, "wb") as fh:
            fh.write(audio)
        return path


class PocketTTS(_SwapTTS):
    """pocket_tts: CPU, 26 packaged voices, no VRAM pressure, streams."""

    model_id = "pocket_tts"

    @property
    def display_name(self) -> str:
        return "PocketTTS (swap · CPU)"

    def get_setup_schema(self) -> dict[str, Any]:
        return {"name": self.display_name, "badge": "local · free",
                "tag": "packaged voices, zero VRAM pressure; served by llama-swap",
                "env_vars": []}


class Qwen3TTS(_SwapTTS):
    """qwen3_tts: GPU ICL voice cloning; offline mode, so no streaming."""

    model_id = "qwen3_tts"
    # Its swap entry launches offline-mode; stream() would 400. Flip together
    # with a --mode streaming in the swap config if ever wanted.
    streams_pcm = False
    stream_sample_rate = None

    @property
    def display_name(self) -> str:
        return "Qwen3 TTS clone (swap · GPU)"

    def get_setup_schema(self) -> dict[str, Any]:
        return {"name": self.display_name, "badge": "local · free",
                "tag": "ICL voice cloning (bella, clara); evicts a loaded LLM "
                       "while speaking",
                "env_vars": []}


class Qwen3ASR(TranscriptionProvider):
    """qwen3_asr: file transcription over swap's OpenAI-shaped endpoint."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    @property
    def name(self) -> str:
        return "qwen3_asr"

    @property
    def display_name(self) -> str:
        return "Qwen3 ASR (swap · CPU)"

    def is_available(self) -> bool:
        return swap.health(self.base_url)

    def transcribe(self, file_path: str, *, model: Optional[str] = None,
                   language: Optional[str] = None,
                   **extra: Any) -> dict[str, Any]:
        try:
            text = swap.transcribe(self.base_url, file_path,
                                   model=(model or self.name),
                                   language=(language or _core_language(self.name)
                                             or None))
            return swap.ok_envelope(text, self.name)
        except Exception as exc:  # noqa: BLE001 - the ABC forbids raising
            return swap.error_envelope(self.name, exc)


def all_providers(base_url: str) -> list[Any]:
    """Every provider this plugin registers, in registration order."""
    return [PocketTTS(base_url), Qwen3TTS(base_url), Qwen3ASR(base_url)]
