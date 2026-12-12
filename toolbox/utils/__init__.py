"""toolbox-utils: capabilities that complement Hermes without exposing tools.

Today that is llama-swap's audio: ``pocket_tts`` and ``qwen3_tts`` register as
TTS providers, ``qwen3_asr`` as a transcription provider. Nothing here adds an
agent tool — the surface is Hermes's own ``tts.provider`` / ``stt.provider``
picker, and the agents keep using the built-in speech tools.

That is why this is a separate category from ``toolbox/audio``: installing
audio tools and replacing the machine's voice are two different decisions, and
Hermes toggles plugins per profile.

Settings come from ``config_schema`` through ``ctx.get_config`` and are read
once here, then injected into the providers, so no module global is touched at
call time.

    base_url            llama-swap   ("" -> env SWAP_BASE_URL /
                                      SWAP_AUDIO_BASE_URL, then loopback)
    voice_<tts model>   that model's voice  ("" -> tts.<model>.voice, then the
                                      model's default: eve / bella)
    stt_model           which transcription model registers

Which TTS model *runs* is ``tts.provider``, set from ``hermes tools`` — it
lists these providers. It lists no plugin STT provider (its rows are built
in), so ``stt_model`` exists as the only in-plugin control there.

A voice set here wins over ``tts.<model>.voice``; leaving it empty keeps
Hermes's own value authoritative, so the two never fight silently. The
transcription language is core-only (``stt.<model>.language``) because no
plugin setting duplicates it.
"""
from __future__ import annotations

import logging

from .swap import default_base

logger = logging.getLogger(__name__)


def register(ctx) -> None:
    from . import providers
    from .models import STT_MODELS, TTS_MODELS, tts_voice_key

    def get(key, default):
        try:
            value = ctx.get_config(key, default)
        except Exception:  # noqa: BLE001 - config must not break registration
            return default
        return default if value is None else value

    base_url = str(get("base_url", "") or "").strip().rstrip("/") or default_base()
    # One voice setting per model: a static config_schema cannot make one
    # field's choices depend on another's value.
    voices = {model_id: str(get(tts_voice_key(model_id), "") or "").strip()
              for model_id in TTS_MODELS}
    stt_model = str(get("stt_model", "") or "").strip()
    # Deselecting the model Hermes is configured to use would stop STT working
    # with no other sign, so say it once at load instead.
    configured_stt = providers.core_provider("stt")
    if (stt_model in STT_MODELS and configured_stt in STT_MODELS
            and configured_stt != stt_model):
        logger.warning(
            "toolbox-utils: stt.provider is %r but stt_model is %r, so %r will "
            "not register and Hermes will not use it. Make the two agree.",
            configured_stt, stt_model, configured_stt)

    for provider in providers.all_providers(base_url, voices, stt_model):
        if providers.is_transcription(provider):
            ctx.register_transcription_provider(provider)
        else:
            ctx.register_tts_provider(provider)
