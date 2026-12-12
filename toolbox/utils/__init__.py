"""toolbox-utils: capabilities that complement Hermes without exposing tools.

Today that is llama-swap's audio: ``pocket_tts`` and ``qwen3_tts`` register as
TTS providers, ``qwen3_asr`` as a transcription provider. Nothing here adds an
agent tool — the surface is Hermes's own ``tts.provider`` / ``stt.provider``
picker, and the agents keep using the built-in speech tools.

That is why this is a separate category from ``toolbox/audio``: installing
audio tools and replacing the machine's voice are two different decisions, and
Hermes toggles plugins per profile.

Settings come from ``config_schema`` through ``ctx.get_config``; the base URL
is resolved once here and injected into the providers, so no module global is
read at call time.

    base_url   llama-swap   ("" -> env SWAP_BASE_URL / SWAP_AUDIO_BASE_URL,
                             then http://127.0.0.1:8080)

The voice (``tts.<model>.voice``) and the transcription language
(``stt.qwen3_asr.language``) come from Hermes's own tts/stt config, not from
here: those are the fields its pickers write.
"""
from __future__ import annotations

from .swap import default_base


def register(ctx) -> None:
    from . import providers

    def get(key, default):
        try:
            value = ctx.get_config(key, default)
        except Exception:  # noqa: BLE001 - config must not break registration
            return default
        return default if value is None else value

    base_url = str(get("base_url", "") or "").strip().rstrip("/") or default_base()

    for provider in providers.all_providers(base_url):
        if isinstance(provider, providers.Qwen3ASR):
            ctx.register_transcription_provider(provider)
        else:
            ctx.register_tts_provider(provider)
