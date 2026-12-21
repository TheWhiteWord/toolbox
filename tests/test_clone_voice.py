"""Checks for the clone_voice pipeline — runnable as `python tests/test_clone_voice.py`
or under pytest. No Hermes, no network: swap and the aligner are faked.
"""
from __future__ import annotations

import array
import io
import json
import math
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolbox.audio import clone_voice, tool  # noqa: E402
from toolbox.audio.clone_voice import (  # noqa: E402
    add_capability,
    read_prompt_entries,
    register_voice,
    upsert_prompt_text,
)
from toolbox.audio.voice_common import VoiceError  # noqa: E402


def _tmpdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="toolbox-voice-test-"))


def _wav_bytes(seconds: float = 0.5, rate: int = 24000, freq: int = 440) -> bytes:
    count = int(rate * seconds)
    samples = array.array(
        "h",
        (int(8000 * math.sin(2 * math.pi * freq * i / rate)) for i in range(count)),
    )
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return buf.getvalue()


def _write_config(path: Path, voices=("bella", "clara"), unit: int = 2) -> Path:
    """Minimal swap config with a qwen3_tts capabilities.voices list."""
    g = lambda n: " " * (unit * n)  # noqa: E731
    lines = [
        (0, "models:"),
        (1, "qwen3_tts:"),
        (2, 'name: "qwen3_tts"'),
        (2, "capabilities:"),
        (3, "in:"),
        (4, "- text"),
        (3, "out:"),
        (4, "- audio"),
        (3, "voices:"),
    ]
    lines += [(4, f"- {v}") for v in voices]
    path.write_text("".join(f"{g(indent)}{text}\n" for indent, text in lines))
    return path


def _fakes(transcript: str = "Hello world.", words=None, calls: list | None = None):
    words = words if words is not None else [
        {"word": "Hello", "start": 0.0, "end": 0.4},
        {"word": "world", "start": 0.5, "end": 0.9},
    ]

    def transcribe_fn(base_url, audio_path, *, model, language, timeout):
        if calls is not None:
            calls.append("transcribe")
        return transcript

    def align_fn(base_url, audio_path, text, *, model, language, timeout):
        if calls is not None:
            calls.append("align")
        return {"words": words, "timing": {"wall_ms": 10}}

    return transcribe_fn, align_fn


_NO_MODELS = lambda base_url, required: None  # noqa: E731


def _install(root: Path, name: str = "testvoice", transcript: str = "Hello world."):
    """Create a clip, config and fakes for one registration."""
    voices = root / "voices"
    voices.mkdir(exist_ok=True)
    src = root / f"{name}.wav"
    src.write_bytes(_wav_bytes(0.3))
    cfg = _write_config(root / "config.yaml")
    calls: list[str] = []
    tf, af = _fakes(transcript=transcript, calls=calls)
    return src, cfg, voices, tf, af, calls

def test_register_voice_rejects_non_wav_before_network():
    root = _tmpdir()
    txt = root / "note.txt"
    txt.write_text("hello", encoding="utf-8")
    cfg = _write_config(root / "config.yaml")
    calls: list[str] = []
    tf, af = _fakes(calls=calls)
    try:
        register_voice(
            txt, name="x", base_url="http://swap", voices_dir=root / "voices",
            swap_config=cfg, transcribe_fn=tf, align_fn=af, models_fn=_NO_MODELS,
        )
    except VoiceError as exc:
        assert "WAV" in str(exc)
    else:
        raise AssertionError("non-WAV must raise")
    assert calls == []


def test_register_voice_enforces_max_seconds():
    root = _tmpdir()
    src = root / "long.wav"
    src.write_bytes(_wav_bytes(seconds=2.0))
    cfg = _write_config(root / "config.yaml")
    calls: list[str] = []
    tf, af = _fakes(calls=calls)
    try:
        register_voice(
            src, name="long", base_url="http://swap", voices_dir=root / "voices",
            swap_config=cfg, max_seconds=1, transcribe_fn=tf, align_fn=af, models_fn=_NO_MODELS,
        )
    except VoiceError as exc:
        assert "max 1s" in str(exc)
    else:
        raise AssertionError("over-long clip must raise")
    assert calls == []


def test_register_voice_budget_exceeded():
    root = _tmpdir()
    src = root / "slow.wav"
    src.write_bytes(_wav_bytes(0.3))
    cfg = _write_config(root / "config.yaml")
    voices = root / "voices"
    voices.mkdir()

    def slow_transcribe(base_url, audio_path, *, model, language, timeout):
        time.sleep(0.5)
        return "Hello world."

    def never_align(*args, **kwargs):
        raise AssertionError("align must not run after the budget")

    try:
        register_voice(
            src, name="slow", base_url="http://swap", voices_dir=voices,
            swap_config=cfg, budget_seconds=0.2, transcribe_fn=slow_transcribe,
            align_fn=never_align, models_fn=_NO_MODELS,
        )
    except VoiceError as exc:
        assert "budget" in str(exc)
    else:
        raise AssertionError("budget exhaustion must raise")
    assert not (voices / "slow.wav").exists()
    assert not (voices / "slow.json").exists()


def test_handler_passes_budget_to_register_voice():
    root = _tmpdir()
    cfg = _write_config(root / "config.yaml")
    captured: dict = {}
    original = tool.register_voice

    def fake_register(**kwargs):
        captured.update(kwargs)
        return {"name": "wired", "existing": False}

    tool.bind_config(lambda key, default: {
        "base_url": "http://swap",
        "voices_dir": str(root / "voices"),
        "swap_config": str(cfg),
        "timeout_s": 42,
    }.get(key, default))
    setattr(tool, "register_voice", fake_register)
    try:
        out = json.loads(tool.handle_clone_voice({"input_file": str(root / "clip.wav")}))
    finally:
        setattr(tool, "register_voice", original)
        tool._CONFIG_GETTER = None
    assert captured["budget_seconds"] == 42
    assert out["name"] == "wired"


def test_register_voice_rejects_empty_transcript_before_aligning():
    root = _tmpdir()
    src, cfg, voices, tf, af, calls = _install(root, transcript="   ")
    try:
        register_voice(
            src, name="x", base_url="http://swap", voices_dir=voices,
            swap_config=cfg, transcribe_fn=tf, align_fn=af, models_fn=_NO_MODELS,
        )
    except VoiceError as exc:
        assert "empty transcript" in str(exc)
    else:
        raise AssertionError("empty transcript must raise")
    assert calls == ["transcribe"]
    assert not (voices / "x.wav").exists()
    assert not (voices / "prompt_text").exists()


def test_register_voice_rejects_align_without_words():
    root = _tmpdir()
    src, cfg, voices, tf, af, calls = _install(root)
    af = lambda *a, **k: {"words": []}  # noqa: E731
    try:
        register_voice(
            src, name="x", base_url="http://swap", voices_dir=voices,
            swap_config=cfg, transcribe_fn=tf, align_fn=af, models_fn=_NO_MODELS,
        )
    except VoiceError as exc:
        assert "no word timestamps" in str(exc)
    else:
        raise AssertionError("empty alignment must raise")
    assert not (voices / "x.wav").exists()


# ── prompt_text ───────────────────────────────────────────────────────────

def test_upsert_prompt_text_appends_replaces_and_flattens():
    root = _tmpdir()
    path = root / "prompt_text"
    assert upsert_prompt_text(path, "alice", "Hello\nworld") is True
    assert read_prompt_entries(path) == [("alice", "Hello world")]

    assert upsert_prompt_text(path, "bob", "Second line") is True
    assert read_prompt_entries(path) == [
        ("alice", "Hello world"),
        ("bob", "Second line"),
    ]

    # Equal after flattening -> no rewrite, returns False.
    assert upsert_prompt_text(path, "alice", "Hello   world") is False
    assert read_prompt_entries(path) == [
        ("alice", "Hello world"),
        ("bob", "Second line"),
    ]

    assert upsert_prompt_text(path, "bob", "Second line!") is True
    assert read_prompt_entries(path)[1] == ("bob", "Second line!")
    assert path.read_text().count("\n") == 2


# ── llama-swap capabilities.voices ────────────────────────────────────────

def test_add_capability_appends_and_preserves_comments():
    root = _tmpdir()
    cfg = root / "config.yaml"
    cfg.write_text(
        "models:\n"
        "  qwen3_tts:\n"
        "    capabilities:\n"
        "      voices:\n"
        "        # keep me\n"
        "        - bella\n"
        "        - clara\n"
        "  other:\n"
        "    name: x\n"
    )
    result = add_capability(cfg, "qwen3_tts", "testvoice")
    assert result["updated"] is True
    assert result["already_listed"] is False
    assert Path(result["backup"]).is_file()

    text = cfg.read_text()
    assert "        # keep me\n" in text
    assert text.count("- testvoice") == 1
    assert add_capability(cfg, "qwen3_tts", "testvoice")["already_listed"] is True


def test_add_capability_empty_list_inserts():
    root = _tmpdir()
    cfg = root / "config.yaml"
    cfg.write_text(
        "models:\n"
        "  qwen3_tts:\n"
        "    capabilities:\n"
        "      voices:\n"
        "  other:\n"
        "    name: x\n"
    )
    result = add_capability(cfg, "qwen3_tts", "testvoice")
    assert result["updated"] is True
    assert "        - testvoice\n" in cfg.read_text()


def test_add_capability_missing_model_raises_and_leaves_file():
    root = _tmpdir()
    cfg = _write_config(root / "config.yaml")
    before = cfg.read_text()
    try:
        add_capability(cfg, "no_such_model", "testvoice")
    except VoiceError as exc:
        assert "not found" in str(exc)
    else:
        raise AssertionError("missing model must raise")
    assert cfg.read_text() == before


def test_add_capability_requires_voices_list():
    root = _tmpdir()
    cfg = root / "config.yaml"
    cfg.write_text(
        "models:\n"
        "  qwen3_tts:\n"
        "    capabilities:\n"
        "      in:\n"
        "        - text\n"
        "      out:\n"
        "        - audio\n"
    )
    before = cfg.read_text()
    try:
        add_capability(cfg, "qwen3_tts", "testvoice")
    except VoiceError as exc:
        assert "voices" in str(exc)
    else:
        raise AssertionError("missing voices list must raise")
    assert cfg.read_text() == before


def test_add_capability_handles_4space_indent():
    root = _tmpdir()
    cfg = _write_config(root / "config.yaml", unit=4)
    result = add_capability(cfg, "qwen3_tts", "testvoice")
    assert result["updated"] is True
    assert " " * 16 + "- testvoice\n" in cfg.read_text()


def test_add_capability_real_swap_config_shape():
    """The real config's qwen3_tts block must be editable without surprises."""
    real = Path(clone_voice.DEFAULT_SWAP_CONFIG)
    if not real.is_file():
        return
    root = _tmpdir()
    cfg = root / "config.yaml"
    cfg.write_text(real.read_text(encoding="utf-8"))
    result = add_capability(cfg, "qwen3_tts", "zzz-test-voice")
    assert result["updated"] is True
    assert "        - zzz-test-voice\n" in cfg.read_text()


# ── end-to-end with faked transport ───────────────────────────────────────

def test_aligner_receives_detected_language_when_omitted():
    root = _tmpdir()
    src, cfg, voices, tf, _af, _calls = _install(root)
    seen = {}

    def align_fn(base_url, audio_path, text, *, model, language, timeout):
        seen["language"] = language
        return {"words": [{"word": "Hello", "start": 0.0, "end": 0.4}]}

    result = register_voice(
        src, name="langtest", base_url="http://swap", voices_dir=voices,
        swap_config=cfg, transcribe_fn=tf, align_fn=align_fn, models_fn=_NO_MODELS,
    )
    assert result["language"] == "en"
    assert seen["language"] == "en"


def test_register_voice_installs_files_and_capabilities():
    root = _tmpdir()
    src, cfg, voices, tf, af, calls = _install(root)
    result = register_voice(
        src, name="testvoice", base_url="http://swap",
        voices_dir=voices, swap_config=cfg, transcribe_fn=tf, align_fn=af, models_fn=_NO_MODELS,
    )
    assert result["name"] == "testvoice"
    assert result["word_count"] == 2
    assert result["prompt_text_updated"] is True
    assert result["capabilities_updated"] is True
    assert result["reload_required"] is True
    assert calls == ["transcribe", "align"]

    assert (voices / "testvoice.wav").read_bytes() == src.read_bytes()
    payload = json.loads((voices / "testvoice.json").read_text())
    assert payload["transcript"] == "Hello world."
    assert payload["word_count"] == 2
    assert len(payload["words"]) == 2
    assert payload["audio"]["sample_rate"] == 24000
    assert "testvoice|Hello world." in (voices / "prompt_text").read_text()
    assert "- testvoice" in cfg.read_text()
    assert Path(result["swap_config_backup"]).is_file()


def test_register_voice_is_idempotent_for_same_clip():
    root = _tmpdir()
    src, cfg, voices, tf, af, calls = _install(root)
    first = register_voice(
        src, name="testvoice", base_url="http://swap",
        voices_dir=voices, swap_config=cfg, transcribe_fn=tf, align_fn=af, models_fn=_NO_MODELS,
    )
    assert first["existing"] is False

    calls.clear()
    second = register_voice(
        src, name="testvoice", base_url="http://swap",
        voices_dir=voices, swap_config=cfg, transcribe_fn=tf, align_fn=af, models_fn=_NO_MODELS,
    )
    assert second["existing"] is True
    assert second["prompt_text_updated"] is False
    assert second["capabilities_updated"] is False
    assert calls == []  # no ASR/align repeat


def test_register_voice_refuses_different_clip_without_overwrite():
    root = _tmpdir()
    src_a, cfg, voices, tf, af, _ = _install(root, transcript="Hello world.")
    first = register_voice(
        src_a, name="testvoice", base_url="http://swap",
        voices_dir=voices, swap_config=cfg, transcribe_fn=tf, align_fn=af, models_fn=_NO_MODELS,
    )
    assert first["name"] == "testvoice"

    src_b = root / "other.wav"
    src_b.write_bytes(_wav_bytes(seconds=0.4, freq=660))
    tf_b, af_b = _fakes(transcript="Something else.")
    try:
        register_voice(
            src_b, name="testvoice", base_url="http://swap",
            voices_dir=voices, swap_config=cfg, transcribe_fn=tf_b, align_fn=af_b, models_fn=_NO_MODELS,
        )
    except VoiceError as exc:
        assert "different" in str(exc)
    else:
        raise AssertionError("different clip must refuse without overwrite")
    assert (voices / "testvoice.wav").read_bytes() == src_a.read_bytes()
    assert "Hello world." in (voices / "prompt_text").read_text()


def test_register_voice_overwrite_replaces_prompt_and_wav():
    root = _tmpdir()
    src_a, cfg, voices, tf, af, _ = _install(root, transcript="Hello world.")
    register_voice(
        src_a, name="testvoice", base_url="http://swap",
        voices_dir=voices, swap_config=cfg, transcribe_fn=tf, align_fn=af, models_fn=_NO_MODELS,
    )

    src_b = root / "other.wav"
    src_b.write_bytes(_wav_bytes(seconds=0.4, freq=660))
    tf_b, af_b = _fakes(transcript="Hello other.")
    result = register_voice(
        src_b, name="testvoice", overwrite=True, base_url="http://swap",
        voices_dir=voices, swap_config=cfg, transcribe_fn=tf_b, align_fn=af_b, models_fn=_NO_MODELS,
    )
    assert result["prompt_text_updated"] is True
    assert (voices / "testvoice.wav").read_bytes() == src_b.read_bytes()
    text = (voices / "prompt_text").read_text()
    assert "testvoice|Hello other." in text
    assert "Hello world." not in text
    assert text.count("testvoice|") == 1


def test_register_voice_fails_before_writing_when_config_missing():
    root = _tmpdir()
    src, _cfg, voices, tf, af, calls = _install(root)
    try:
        register_voice(
            src, name="x", base_url="http://swap", voices_dir=voices,
            swap_config=root / "missing.yaml", transcribe_fn=tf, align_fn=af, models_fn=_NO_MODELS,
        )
    except VoiceError as exc:
        assert "swap config not found" in str(exc)
    else:
        raise AssertionError("missing config must raise")
    assert calls == []
    assert not (voices / "prompt_text").exists()
    assert not (voices / "x.wav").exists()


# ── plugin skin ───────────────────────────────────────────────────────────

def test_clone_voice_schema_and_handler_error():
    schema = tool.SCHEMA_VOICE
    assert isinstance(schema, dict)
    assert schema["name"] == "clone_voice"
    assert schema["parameters"]["required"] == ["input_file"]
    assert all(p.get("description") for p in schema["parameters"]["properties"].values())
    out = json.loads(tool.handle_clone_voice({}))
    assert "error" in out


def test_config_defaults_include_voices_paths():
    saved = tool._CONFIG_GETTER
    try:
        tool.bind_config(
            lambda key, default: {"voices_dir": "", "swap_config": ""}.get(key, default)
        )
        cfg = tool._config()
        assert cfg["voices_dir"] == clone_voice.DEFAULT_VOICES_DIR
        assert cfg["swap_config"] == clone_voice.DEFAULT_SWAP_CONFIG
    finally:
        tool.bind_config(saved)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")