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
        # The server takes WAV only, so the file path 400s on the compressed
        # clips platforms hand Hermes (webm/opus, ogg). The live path gets raw
        # PCM instead — wrapped as WAV in memory, no decoder needed — so the
        # provider offers a streaming session and Desktop dictation never
        # falls back to its webm blob. Needs ``stt.streaming: true``.
        "streams": True,
    },
}


# A schema default is what the settings form *shows*; it is not a runtime
# default. ``ctx.get_config`` returns the default its caller passes, so these
# constants are what the code actually falls back to — plugin.yaml mirrors them
# and a test keeps the two equal.
DEFAULT_TTS_MODEL = "pocket_tts"
DEFAULT_STT_MODEL = "qwen3_asr"
# qwen3_asr is only fully usable through the live PCM session (the server
# takes WAV uploads alone), so the apply asserts Hermes' streaming flag too.
DEFAULT_STT_STREAMING = True


def tts_voice_key(model_id: str) -> str:
    """Plugin settings key holding the voice for *model_id*.

    One key per model because a static ``config_schema`` cannot make one
    field's choices depend on another's value.
    """
    return f"voice_{model_id}"
