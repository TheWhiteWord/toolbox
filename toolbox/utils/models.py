"""The swap models this plugin serves, in one place.

Adding a model is one entry here plus its id in ``plugin.yaml``'s ``choices``.
The manifest is mirrored by hand because Hermes reads a plugin's
``config_schema`` statically — no hook fills a picker from a backend — so
``tests/test_utils.py`` asserts the two agree.

``voices`` is what the config form offers. It cannot come from swap at load
time; :meth:`swap.voices` still reads the live catalog at call time, so a model
that gains a voice before this list is updated is caught by the error message,
not silently ignored.
"""

TTS_MODELS: dict[str, dict] = {
    "pocket_tts": {
        "display_name": "PocketTTS (swap · CPU)",
        "badge": "local · free",
        "tag": "packaged voices, zero VRAM pressure; served by llama-swap",
        "streams_pcm": True,
        "stream_sample_rate": 24000,
        "default_voice": "eve",
        "voices": [
            "alba", "anna", "azelma", "bill_boerst", "caro_davy", "charles",
            "cosette", "eponine", "estelle", "eve", "fantine", "george",
            "giovanni", "jane", "javert", "jean", "juergen", "lola", "marius",
            "mary", "michael", "paul", "peter_yearsley", "rafael",
            "stuart_bell", "vera",
        ],
    },
    "qwen3_tts": {
        "display_name": "Qwen3 TTS clone (swap · GPU)",
        "badge": "local · free",
        "tag": "ICL voice cloning; evicts a loaded LLM while speaking",
        "streams_pcm": False,   # its swap entry runs offline-mode; stream() 400s
        "stream_sample_rate": None,
        "default_voice": "bella",
        "voices": ["bella", "clara"],
    },
}

STT_MODELS: dict[str, dict] = {
    "qwen3_asr": {
        "display_name": "Qwen3 ASR (swap · CPU)",
        "badge": "local · free",
        "tag": "file transcription over swap's OpenAI-shaped endpoint",
    },
}


def tts_voice_key(model_id: str) -> str:
    """Plugin settings key holding the voice for *model_id*.

    One key per model because a static ``config_schema`` cannot make one
    field's choices depend on another's value.
    """
    return f"voice_{model_id}"
