"""Hermes provider adapters over :mod:`swap` — no agent tools here.

Which models exist is :mod:`models`; this module turns each entry into a
provider instance. Names stay the swap model ids, so ``tts.provider`` /
``stt.provider`` select them, and the base URL is injected by ``register()``
rather than read from a module global.
"""
from __future__ import annotations

import os
from typing import Any, Iterator, Optional

from agent.transcription_provider import TranscriptionProvider, TranscriptionStreamSession
from agent.tts_provider import TTSProvider

from . import swap
from .models import STT_MODELS, TTS_MODELS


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


def core_provider(section: str) -> str:
    """``<section>.provider`` — which provider Hermes is configured to use."""
    try:
        from hermes_cli.config import load_config
        node = (load_config() or {}).get(section)
        return str((node or {}).get("provider") or "").strip() if isinstance(node, dict) else ""
    except Exception:  # noqa: BLE001 - a config read must not break registration
        return ""


class _SwapTTS(TTSProvider):
    """Base for the swap TTS models: one POST per speak.

    Everything model-specific comes from :data:`models.TTS_MODELS`, so a new
    model needs no new class — only an entry and a manifest choice.
    """

    model_id: str = ""

    def __init__(self, base_url: str, voice: str = "") -> None:
        self.base_url = base_url
        self.voice = voice

    @property
    def _spec(self) -> dict:
        return TTS_MODELS[self.model_id]

    @property
    def name(self) -> str:
        return self.model_id

    @property
    def display_name(self) -> str:
        return self._spec["display_name"]

    @property
    def streams_pcm(self) -> bool:  # read per call, so it may follow config
        return bool(self._spec["streams_pcm"])

    @property
    def stream_sample_rate(self) -> Optional[int]:
        return self._spec["stream_sample_rate"]

    def get_setup_schema(self) -> dict[str, Any]:
        return {"name": self.display_name, "badge": self._spec["badge"],
                "tag": self._spec["tag"], "env_vars": []}

    def is_available(self) -> bool:
        return swap.health(self.base_url)

    def list_voices(self) -> list[dict[str, Any]]:
        try:
            return [{"id": v, "display": v}
                    for v in swap.voices(self.base_url, self.model_id)]
        except swap.SwapError:
            return []

    def _voice(self, explicit: Optional[str]) -> Optional[str]:
        """Explicit, then this plugin's setting, then ``tts.<model>.voice``,
        then the model's default, then swap's first voice.

        The catalog is fetched only when nothing else decides, so the common
        path costs no extra request.
        """
        chosen = swap.pick_voice(explicit, self.voice,
                                 _core_section("tts", self.model_id, "voice"),
                                 self._spec.get("default_voice"))
        if chosen:
            return chosen
        return swap.pick_voice(available=[v["id"] for v in self.list_voices()])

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


class _SwapASR(TranscriptionProvider):
    """Base for the swap transcription models."""

    model_id: str = ""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    @property
    def _spec(self) -> dict:
        return STT_MODELS[self.model_id]

    @property
    def name(self) -> str:
        return self.model_id

    @property
    def display_name(self) -> str:
        return self._spec["display_name"]

    @property
    def streaming_capable(self) -> bool:
        # Only the live path dodges the server's WAV-only upload limit: the
        # session receives raw PCM and wraps it as WAV in memory.
        return bool(self._spec.get("streams"))

    def get_setup_schema(self) -> dict[str, Any]:
        return {"name": self.display_name, "badge": self._spec["badge"],
                "tag": self._spec["tag"], "env_vars": []}

    def is_available(self) -> bool:
        return swap.health(self.base_url)

    def _language(self, explicit: Optional[str]) -> Optional[str]:
        return explicit or _core_section("stt", self.model_id, "language") or None

    def open_stream_session(self, *, language: Optional[str] = None,
                            prompt: Optional[str] = None) -> TranscriptionStreamSession:
        """One live utterance: PCM in, one transcription POST at finalize.

        The server has no streaming wire, so nothing is sent until
        :meth:`_SwapASRSession.finalize` — the audio is buffered as raw PCM
        and posted once, wrapped as WAV. *prompt* has no field on this
        endpoint and is ignored.
        """
        return _SwapASRSession(self, language=self._language(language))

    def transcribe(self, file_path: str, *, model: Optional[str] = None,
                   language: Optional[str] = None,
                   **extra: Any) -> dict[str, Any]:
        try:
            text = swap.transcribe(
                self.base_url, file_path, model=self.model_id,
                language=self._language(language),
            )
            return swap.ok_envelope(text, self.name)
        except Exception as exc:  # noqa: BLE001 - the ABC forbids raising
            return swap.error_envelope(self.name, exc)


class _SwapASRSession(TranscriptionStreamSession):
    """Buffer one utterance of 16 kHz mono PCM; transcribe it at finalize.

    Hermes' wrapper already resamples the mic's rate to 16 kHz before
    :meth:`push_audio`, so the buffer is WAV-ready as-is. No partials: the
    backend recognizes whole files only, so live captions stay empty and the
    transcript lands with the final envelope.
    """

    def __init__(self, owner: "_SwapASR", *, language: Optional[str] = None) -> None:
        self._owner = owner
        self._language = language
        self._chunks: list[bytes] = []

    def push_audio(self, chunk: bytes) -> None:
        if chunk:
            self._chunks.append(chunk)

    def partial_transcript(self) -> str:
        return ""

    def finalize(self) -> dict[str, Any]:
        try:
            text = swap.transcribe_pcm(self._owner.base_url,
                                       b"".join(self._chunks),
                                       model=self._owner.model_id,
                                       language=self._language)
            return swap.ok_envelope(text, self._owner.name)
        except Exception as exc:  # noqa: BLE001 - the session contract forbids raising
            return swap.error_envelope(self._owner.name, exc)


_CLASSES: dict[str, type] = {}


def _class_for(model_id: str) -> type:
    """One class per model id, built from the registry and cached, so a new
    model needs no new class and ``isinstance`` stays stable per model."""
    if model_id not in _CLASSES:
        base = _SwapTTS if model_id in TTS_MODELS else _SwapASR
        name = "".join(part.capitalize() for part in model_id.split("_"))
        _CLASSES[model_id] = type(name, (base,), {"model_id": model_id})
    return _CLASSES[model_id]


def all_providers(base_url: str, voices: dict[str, str] | None = None,
                  stt_model: str = "") -> list[Any]:
    """Every provider this plugin registers: all TTS models, then the selected
    STT model (all of them when *stt_model* is empty).

    All TTS models register because ``hermes tools`` is what picks between
    them; STT has no plugin picker there, so the plugin's own setting decides.
    """
    voices = voices or {}
    wanted_stt = ([stt_model] if stt_model in STT_MODELS else [])
    built = []
    for model_id in list(TTS_MODELS) + (wanted_stt or list(STT_MODELS)):
        cls = _class_for(model_id)
        built.append(cls(base_url, voices.get(model_id, ""))
                     if issubclass(cls, _SwapTTS) else cls(base_url))
    return built


def is_transcription(provider: Any) -> bool:
    """Which registrar to call — TTS and transcription have separate ones."""
    return isinstance(provider, TranscriptionProvider)
