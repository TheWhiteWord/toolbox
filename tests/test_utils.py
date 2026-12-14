"""Checks for the utils category — `python tests/test_utils.py`.

No Hermes, no network: the HTTP layer is exercised through a stubbed
`urllib.request.urlopen`. `providers.py` imports the Hermes provider ABCs, so
it is covered by `hermes plugins validate` and a live run instead; the policy
it applies (voice precedence, envelopes) lives in `swap.py`, tested here.
"""
from __future__ import annotations

import io
import json
import os
import sys
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolbox.utils import apply, swap  # noqa: E402

MANIFEST = Path(__file__).resolve().parents[1] / "toolbox/utils/plugin.yaml"
TMP = Path("/tmp")


class _Resp(io.BytesIO):
    """Minimal urlopen response: context manager, .status, iteration."""

    def __init__(self, body: bytes, status: int = 200):
        super().__init__(body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@contextmanager
def _stub_urlopen(handler):
    """Patch urlopen; yields the list of requests seen."""
    seen: list = []
    real = urllib.request.urlopen

    def fake(req, timeout=None):
        seen.append(req)
        return handler(req, timeout)

    urllib.request.urlopen = fake
    try:
        yield seen
    finally:
        urllib.request.urlopen = real


def _capture(payload: dict, body: bytes = b"RIFF"):
    def handler(req, timeout):
        if getattr(req, "data", None):
            payload.update(json.loads(req.data.decode()))
        return _Resp(body)
    return handler


def test_default_base_prefers_swap_base_url():
    saved = {k: os.environ.get(k) for k in swap.BASE_ENV}
    try:
        for k in swap.BASE_ENV:
            os.environ.pop(k, None)
        assert swap.default_base() == swap.DEFAULT_BASE

        os.environ["SWAP_AUDIO_BASE_URL"] = "http://legacy:9/"
        assert swap.default_base() == "http://legacy:9"  # legacy name still works

        os.environ["SWAP_BASE_URL"] = "http://current:7/"
        assert swap.default_base() == "http://current:7"  # and the toolbox name wins
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def test_speech_asks_for_wav_and_carries_the_voice():
    payload: dict = {}
    with _stub_urlopen(_capture(payload, b"RIFFxxxx")):
        audio = swap.speech("http://x", "hello", model="pocket_tts", voice="eve")
    assert audio == b"RIFFxxxx"
    assert payload == {"model": "pocket_tts", "input": "hello",
                       "response_format": "wav", "voice": "eve"}


def test_speech_omits_voice_when_none():
    payload: dict = {}
    with _stub_urlopen(_capture(payload)):
        swap.speech("http://x", "hi", model="qwen3_tts", voice=None)
    assert "voice" not in payload


def test_voices_parses_the_catalog_and_drops_empties():
    body = json.dumps({"voices": ["alba", "eve", "", "  "]}).encode()
    with _stub_urlopen(lambda req, timeout: _Resp(body)):
        assert swap.voices("http://x", "pocket_tts") == ["alba", "eve"]


def test_voices_raises_swap_error_on_a_bad_answer():
    with _stub_urlopen(lambda req, timeout: _Resp(b"not json")):
        try:
            swap.voices("http://x", "pocket_tts")
        except swap.SwapError as exc:
            assert "unreadable voice list" in str(exc)
        else:
            raise AssertionError("expected SwapError")


def test_health_is_cached_and_never_raises():
    swap._health_cache.clear()
    with _stub_urlopen(lambda req, timeout: _Resp(b"ok")) as seen:
        assert swap.health("http://cache-test", ttl=60) is True
        assert swap.health("http://cache-test", ttl=60) is True
        assert len(seen) == 1  # second call answered from the cache
        assert swap.health("http://cache-test", ttl=0) is True
        assert len(seen) == 2  # ttl=0 forces a fresh probe

    def boom(req, timeout):
        raise OSError("connection refused")

    swap._health_cache.clear()
    with _stub_urlopen(boom):
        assert swap.health("http://down", ttl=0) is False
    swap._health_cache.clear()


def test_pick_voice_precedence():
    # the caller's order decides; the catalog is only the last resort
    assert swap.pick_voice("jean", "eve") == "jean"
    assert swap.pick_voice(None, "eve") == "eve"
    assert swap.pick_voice("", "", available=["alba", "eve"]) == "alba"
    assert swap.pick_voice(None, None) is None
    assert swap.pick_voice("  ", "  ", available=["x"]) == "x"
    # a model default beats the catalog, which is why qwen lands on bella
    assert swap.pick_voice(None, "bella", available=["alba"]) == "bella"


def test_transcribe_builds_a_multipart_body_and_returns_text():
    seen: dict = {}

    def handler(req, timeout):
        seen["body"] = req.data
        seen["ctype"] = req.headers.get("Content-type", "")
        return _Resp(json.dumps({"text": "hello world"}).encode())

    audio_file = TMP / "tb_utils_test.mp3"
    audio_file.write_bytes(b"ID3fakeaudio")
    try:
        with _stub_urlopen(handler):
            text = swap.transcribe("http://x", str(audio_file),
                                   model="qwen3_asr", language="en")
        assert text == "hello world"
        body = seen["body"]
        assert b'name="model"\r\n\r\nqwen3_asr' in body
        assert b'name="language"\r\n\r\nen' in body
        assert b'filename="tb_utils_test.mp3"' in body
        assert b"Content-Type: audio/mpeg" in body  # mime from the extension
        assert b"ID3fakeaudio" in body
        assert "multipart/form-data; boundary=" in seen["ctype"]
    finally:
        audio_file.unlink(missing_ok=True)


def test_transcribe_omits_language_when_not_given():
    seen: dict = {}

    def handler(req, timeout):
        seen["body"] = req.data
        return _Resp(json.dumps({"text": ""}).encode())

    f = TMP / "tb_utils_test.wav"
    f.write_bytes(b"RIFF")
    try:
        with _stub_urlopen(handler):
            assert swap.transcribe("http://x", str(f)) == ""
        assert b'name="language"' not in seen["body"]
        assert b"Content-Type: audio/wav" in seen["body"]
    finally:
        f.unlink(missing_ok=True)


def test_transcribe_raises_swap_error_on_http_failure():
    def handler(req, timeout):
        raise urllib.error.HTTPError("http://x", 415, "Unsupported", {},
                                     io.BytesIO(b"unsupported audio"))

    f = TMP / "tb_utils_err.wav"
    f.write_bytes(b"RIFF")
    try:
        with _stub_urlopen(handler):
            swap.transcribe("http://x", str(f))
    except swap.SwapError as exc:
        assert "415" in str(exc) and "unsupported audio" in str(exc)
    else:
        raise AssertionError("expected SwapError")
    finally:
        f.unlink(missing_ok=True)


def test_transcribe_pcm_wraps_pcm_as_a_16k_wav_upload():
    """The live path must hit the wire as a WAV upload — the server 400s on
    anything else, and PCM arrives from Hermes' session already at 16 kHz."""
    seen: dict = {}

    def handler(req, timeout):
        seen["body"] = req.data
        return _Resp(json.dumps({"text": "hi there"}).encode())

    pcm = bytes(range(256)) * 4  # 1024 bytes of int16 samples
    with _stub_urlopen(handler):
        text = swap.transcribe_pcm("http://x", pcm, model="qwen3_asr", language="en")
    assert text == "hi there"
    body = seen["body"]
    assert b'name="model"\r\n\r\nqwen3_asr' in body
    assert b'name="language"\r\n\r\nen' in body
    assert b'filename="utterance.wav"' in body
    assert b"Content-Type: audio/wav" in body
    # the payload between the wav header and the closing boundary is a real
    # 16 kHz mono s16le RIFF/WAVE holding exactly the pushed samples
    import wave

    start = body.index(b"RIFF")
    end = body.index(b"\r\n--", start)
    with wave.open(io.BytesIO(body[start:end]), "rb") as wf:
        assert wf.getframerate() == 16000
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.readframes(wf.getnframes()) == pcm


def test_transcribe_pcm_omits_language_when_not_given():
    seen: dict = {}

    def handler(req, timeout):
        seen["body"] = req.data
        return _Resp(json.dumps({"text": ""}).encode())

    with _stub_urlopen(handler):
        swap.transcribe_pcm("http://x", b"\x00\x01", model="qwen3_asr")
    assert b'name="language"' not in seen["body"]


def test_wav_from_pcm_drops_a_lone_trailing_byte():
    import wave

    wrapped = swap.wav_from_pcm(b"\x01\x02\x03", rate=16000)
    with wave.open(io.BytesIO(wrapped), "rb") as wf:
        assert wf.getframerate() == 16000
        assert wf.readframes(wf.getnframes()) == b"\x01\x02"  # odd tail dropped


def test_envelopes_match_the_transcription_abc():
    assert swap.ok_envelope("text", "qwen3_asr") == {
        "success": True, "transcript": "text", "provider": "qwen3_asr"}
    bad = swap.error_envelope("qwen3_asr", ValueError("nope"))
    assert bad["success"] is False and bad["transcript"] == ""
    assert bad["provider"] == "qwen3_asr" and "nope" in bad["error"]


def test_stream_yields_decoded_deltas_and_stops_at_done():
    import base64

    chunk = base64.b64encode(b"\x01\x02").decode()
    lines = [
        b'data: {"type": "speech.audio.delta", "audio": "%s"}\n' % chunk.encode(),
        b'data: {"type": "speech.started"}\n',
        b"data: [DONE]\n",
        b'data: {"type": "speech.audio.delta", "audio": "%s"}\n' % chunk.encode(),
    ]

    class Stream(_Resp):
        def __iter__(self):
            return iter(lines)

    with _stub_urlopen(lambda req, timeout: Stream(b"")):
        out = list(swap.stream_pcm("http://x", "hi", model="pocket_tts"))
    assert out == [b"\x01\x02"]  # a delta after [DONE] is never yielded


def test_manifest_mirrors_the_model_registry():
    """Hand-mirrored choices must agree with models.py, or a picker lies."""
    import yaml
    from toolbox.utils.models import TTS_MODELS, STT_MODELS, tts_voice_key

    schema = yaml.safe_load(MANIFEST.read_text())["config_schema"]
    for model_id, spec in TTS_MODELS.items():
        key = tts_voice_key(model_id)
        assert key in schema, key
        assert schema[key]["choices"] == spec["voices"], model_id
        assert spec["default_voice"] in spec["voices"], model_id
    # a voice picker exists for every TTS model and for nothing else
    voice_keys = {k for k in schema if k.startswith("voice_")}
    assert voice_keys == {tts_voice_key(m) for m in TTS_MODELS}
    # the model pickers mirror the registries, defaults included
    assert schema["stt_model"]["choices"] == list(STT_MODELS)
    assert schema["stt_model"]["default"] in STT_MODELS
    assert schema["tts_model"]["choices"] == list(TTS_MODELS)
    assert schema["tts_model"]["default"] in TTS_MODELS
    # the runtime defaults are code (get_config ignores schema defaults)
    from toolbox.utils.models import DEFAULT_STT_MODEL, DEFAULT_TTS_MODEL
    assert schema["tts_model"]["default"] == DEFAULT_TTS_MODEL
    assert schema["stt_model"]["default"] == DEFAULT_STT_MODEL
    # models are addressed by their swap ids
    assert all(m.islower() for m in list(TTS_MODELS) + list(STT_MODELS))


def test_desired_maps_settings_to_core_paths():
    from toolbox.utils.models import TTS_MODELS

    # defaults: both models, no voice, streaming on, so nothing about
    # existing voices moves
    assert apply.desired({"tts_model": "pocket_tts", "stt_model": "qwen3_asr"}) == {
        "tts.provider": "pocket_tts", "stt.provider": "qwen3_asr",
        "stt.streaming": True}
    # an explicit voice is pushed too, so Hermes' own view agrees
    assert apply.desired({"tts_model": "qwen3_tts", "voice_qwen3_tts": "clara"}) == {
        "tts.provider": "qwen3_tts", "tts.qwen3_tts.voice": "clara"}
    # empty, unknown and missing values are skipped, never written as blanks
    assert apply.desired({}) == {}
    assert apply.desired({"tts_model": "nope", "stt_model": "nope"}) == {}
    assert apply.desired({"tts_model": "pocket_tts", "voice_pocket_tts": " "}) == {
        "tts.provider": "pocket_tts"}
    # the streaming flag follows the STT model: off is an opt-out, and no
    # STT model means the plugin owns no stt key at all
    assert apply.desired({"stt_model": "qwen3_asr", "stt_streaming": False}) == {
        "stt.provider": "qwen3_asr"}
    assert apply.desired({"stt_model": "qwen3_asr", "stt_streaming": "off"}) == {
        "stt.provider": "qwen3_asr"}
    # every registered model can be selected
    for model_id in TTS_MODELS:
        assert apply.desired({"tts_model": model_id})["tts.provider"] == model_id


def test_changes_reports_only_what_would_move():
    wanted = {"tts.provider": "qwen3_tts", "stt.provider": "qwen3_asr"}
    cfg = {"tts": {"provider": "pocket_tts"}, "stt": {"provider": "qwen3_asr"}}
    assert apply.changes(cfg, wanted) == [("tts.provider", "pocket_tts", "qwen3_tts")]
    # already correct -> nothing to write (so a rerun is a no-op)
    aligned = {"tts": {"provider": "qwen3_tts"}, "stt": {"provider": "qwen3_asr"}}
    assert apply.changes(aligned, wanted) == []
    # a missing section reads as None rather than raising
    assert apply.changes({}, {"tts.provider": "pocket_tts"}) == [
        ("tts.provider", None, "pocket_tts")]


def test_desired_with_defaults_applies_both_providers():
    """With no plugin settings saved, the registry defaults still apply —
    ctx.get_config returns the caller's default, never the schema's."""
    from toolbox.utils.models import DEFAULT_STT_MODEL, DEFAULT_TTS_MODEL

    assert apply.desired({"tts_model": DEFAULT_TTS_MODEL,
                          "stt_model": DEFAULT_STT_MODEL}) == {
        "tts.provider": DEFAULT_TTS_MODEL, "stt.provider": DEFAULT_STT_MODEL,
        "stt.streaming": True}


def test_manifest_mirrors_the_stt_streaming_default():
    """The streaming switch's schema default is display-only; the code
    fallback in ``_settings`` must agree with it."""
    import yaml

    from toolbox.utils.models import DEFAULT_STT_STREAMING

    schema = yaml.safe_load(MANIFEST.read_text())["config_schema"]
    assert schema["stt_streaming"]["type"] == "bool"
    assert schema["stt_streaming"]["default"] is DEFAULT_STT_STREAMING


def test_truthy_accepts_what_a_settings_store_may_hold():
    """The toggle arrives as a YAML bool, or as text if it was typed by hand."""
    from toolbox.utils import _truthy

    for yes in (True, "true", "1", "yes", "on", "TRUE", " On "):
        assert _truthy(yes) is True, yes
    for no in (False, None, "", "0", "false", "no", "off", "maybe"):
        assert _truthy(no) is False, no


def test_enforce_model_is_on_and_matches_the_code_default():
    """On is what makes a stray native switch repair itself; the manifest
    default and the fallback in ``register()`` must be the same value."""
    import yaml

    from toolbox.utils import DEFAULT_ENFORCE_MODEL

    schema = yaml.safe_load(MANIFEST.read_text())["config_schema"]
    assert schema["enforce_model"]["type"] == "bool"
    assert schema["enforce_model"]["default"] is True
    assert schema["enforce_model"]["default"] is DEFAULT_ENFORCE_MODEL


def test_component_masters_are_on_and_match_the_code_defaults():
    """`audio_enabled` / `comfy_enabled` are the per-profile 'install only this
    part' switches; on is the whole-plugin behavior, and the manifest defaults
    must mirror the code fallbacks."""
    import yaml

    from toolbox.utils import DEFAULT_AUDIO_ENABLED, comfy

    schema = yaml.safe_load(MANIFEST.read_text())["config_schema"]
    for key, default in (("audio_enabled", DEFAULT_AUDIO_ENABLED),
                         ("comfy_enabled", comfy.DEFAULT_COMFY_ENABLED)):
        assert schema[key]["type"] == "bool"
        assert schema[key]["default"] is True
        assert schema[key]["default"] is default, key


def test_manifest_declares_every_hook_it_registers():
    """`validate` fails on a hook registered but not declared, and the probe
    only sees what register() does with the default settings — so with
    `enforce_model` and the guard on, every hook below is mandatory."""
    import yaml

    manifest = yaml.safe_load(MANIFEST.read_text())
    assert manifest["provides_hooks"] == [
        "on_session_start", "pre_tool_call", "post_tool_call",
        "transform_tool_result", "pre_llm_call"]


def test_manifest_mirrors_the_comfy_defaults():
    """The settings form shows schema defaults; the code falls back to its own
    constants — a test keeps the two equal, as for the audio models."""
    import yaml

    from toolbox.utils import comfy

    schema = yaml.safe_load(MANIFEST.read_text())["config_schema"]
    pins = {
        "comfy_guard_enabled": comfy.DEFAULT_GUARD_ENABLED,
        "comfy_free_after": comfy.DEFAULT_FREE_AFTER,
        "comfy_keep_llm": comfy.DEFAULT_KEEP_LLM,
        "comfy_brief_enabled": comfy.DEFAULT_BRIEF_ENABLED,
        "comfy_mcp_server": comfy.DEFAULT_MCP_SERVER,
        "comfy_mcp_exclude": comfy.DEFAULT_MCP_EXCLUDE,
        "comfy_heavy_tools": ",".join(comfy.DEFAULT_HEAVY_TOOLS),
        "comfy_script_patterns": ",".join(comfy.DEFAULT_SCRIPT_PATTERNS),
        "comfy_cmd_tools": ",".join(comfy.DEFAULT_CMD_TOOLS),
        "comfy_spare_models": ",".join(comfy.DEFAULT_SPARE_MODELS),
        "comfy_local_providers": ",".join(comfy.DEFAULT_LOCAL_PROVIDERS),
        "comfy_unload_timeout_s": str(int(comfy.DEFAULT_UNLOAD_TIMEOUT)),
    }
    for key, value in pins.items():
        assert schema[key]["default"] == value, key
    # an empty default is what lets the env names take effect
    assert schema["comfy_swap_base_url"]["default"] == ""
    assert schema["comfy_base_url"]["default"] == ""


def test_comfy_filter_owns_only_a_configured_list():
    """D6: the filter write exists only when server and patterns are set, so
    an emptied setting never removes what the user curated by hand."""
    assert apply.comfy_filter({}) == {}
    assert apply.comfy_filter({"comfy_mcp_server": "comfy-mcp"}) == {}
    assert apply.comfy_filter({"comfy_mcp_exclude": "partner_*"}) == {}
    assert apply.comfy_filter({"comfy_mcp_server": "comfy-mcp",
                               "comfy_mcp_exclude": "partner_*"}) == {
        "mcp_servers.comfy-mcp.tools.exclude": ["partner_*"]}
    assert apply.comfy_filter({"comfy_mcp_server": "comfy-mcp",
                               "comfy_mcp_exclude": " partner_generate , emit_partner_workflow "}) == {
        "mcp_servers.comfy-mcp.tools.exclude":
            ["partner_generate", "emit_partner_workflow"]}
    # and it flows through desired() with the other owned paths
    assert apply.desired({"tts_model": "pocket_tts",
                          "comfy_mcp_server": "comfy-mcp",
                          "comfy_mcp_exclude": "partner_*"}) == {
        "tts.provider": "pocket_tts",
        "mcp_servers.comfy-mcp.tools.exclude": ["partner_*"]}


def test_manifest_declares_no_tools_and_a_safe_config_key():
    """No tools by design, and no reserved config root (get_config raises)."""
    import yaml

    manifest = yaml.safe_load(MANIFEST.read_text())
    assert manifest["manifest_version"] == 2
    assert manifest["name"] == "toolbox-utils"
    assert not manifest.get("provides_tools")
    reserved = {"model", "plugins", "security", "settings"}
    schema = manifest["config_schema"]
    assert not [k for k in schema if k.split(".")[0].lower() in reserved]
    # an empty default is what lets the env var take effect
    assert schema["base_url"]["default"] == ""


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
