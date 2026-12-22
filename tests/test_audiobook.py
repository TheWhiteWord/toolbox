"""Checks for audiobook logic — runnable as `python tests/test_audiobook.py`
or under pytest. No Hermes, no network: HTTP paths are not tested here."""
from __future__ import annotations

import io
import json
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolbox.audio import audiobook, tool  # noqa: E402
from toolbox.audio.audiobook import (  # noqa: E402
    merge_wavs,
    read_file_text,
    safe_join,
    save_audio,
    slugify,
    split_text,
)


def _wav(seconds: float = 0.01, rate: int = 24000) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x00" * int(rate * seconds))
    return out.getvalue()


def test_split_short_text_single_chunk():
    assert split_text("Hello world.", 100) == ["Hello world."]


def test_split_short_text_verbatim_single_chunk():
    # under the cap the whole text is ONE chunk, unchanged (one synthesis
    # call; paragraph breaks survive for prosody)
    text = "First sentence here.\n\nSecond paragraph starts."
    assert split_text(text, 100) == [text]

def test_split_paragraph_boundary_respected_when_oversized():
    para = " ".join(f"Sentence {i} in the long paragraph." for i in range(12))
    text = para + "\n\nShort second paragraph."
    chunks = split_text(text, 120)
    assert all(len(c) <= 120 for c in chunks)
    # no chunk spans the paragraph boundary
    assert not any("Sentence" in c and "Short" in c for c in chunks)
    assert chunks[-1] == "Short second paragraph."


def test_split_never_mid_sentence():
    text = ". ".join(f"Sentence number {i} is long enough to matter" for i in range(20))
    chunks = split_text(text, 80)
    assert all(len(c) <= 80 for c in chunks)
    # a chunk boundary never lands between a sentence and its period
    assert not any(c.endswith("Sentence") for c in chunks)
    # nothing lost
    assert "".join(chunks).replace(" ", "") == text.replace(" ", "")


def test_split_oversized_word_stands_alone():
    chunks = split_text("x" * 100, 50)
    assert chunks == ["x" * 100]


def test_split_empty():
    assert split_text("   ", 100) == []


def test_merge_single_passthrough():
    a = _wav()
    assert merge_wavs([a], 100) == a


def test_merge_inserts_silence():
    rate = 24000
    a, b = _wav(), _wav()
    merged = merge_wavs([a, b], 150)
    with wave.open(io.BytesIO(merged)) as w:
        n_frames = w.getnframes()
        per_chunk = int(rate * 0.01)
        silence = int(rate * 0.15)
    assert n_frames == 2 * per_chunk + silence


def test_merge_format_mismatch_raises():
    a = _wav(rate=24000)
    b = _wav(rate=16000)
    try:
        merge_wavs([a, b], 100)
    except ValueError as exc:
        assert "mismatch" in str(exc)
    else:
        raise AssertionError("expected ValueError on format mismatch")


def _tmpdir() -> Path:
    import tempfile
    return Path(tempfile.mkdtemp())


def test_read_file_text_reads_and_expands_home():
    """input_file was dead for a while: read_file_text used os.path without
    importing os, so every call raised NameError."""
    root = _tmpdir()
    target = root / "doc.txt"
    target.write_text("Hello from a file.", encoding="utf-8")
    assert read_file_text(str(target)) == "Hello from a file."
    # A tilde path must expand before the existence check, not after.
    try:
        read_file_text("~/definitely-not-here.txt")
    except ValueError as exc:
        assert "not found" in str(exc)
    else:
        raise AssertionError("missing file must raise ValueError")


def test_read_input_text_requires_exactly_one_source():
    root = _tmpdir()
    target = root / "d.txt"
    target.write_text("body", encoding="utf-8")
    assert tool.read_input_text({"text": "  spaced  "}) == "spaced"
    assert tool.read_input_text({"input_file": str(target)}) == "body"
    for args in ({"text": "a", "input_file": str(target)}, {}):
        try:
            tool.read_input_text(args)
        except ValueError:
            continue
        raise AssertionError(f"{args} must be refused")


def test_safe_join_contains_writes_under_output_dir():
    """The agent supplies a filename hint; the boundary lives in safe_join."""
    root = _tmpdir()
    assert safe_join(root, "fine.wav") == (root / "fine.wav").resolve()
    for bad in ("../escape.wav", "/etc/passwd", "a/../../b.wav",
                "https://x/y.wav", "", ".", ".."):
        try:
            safe_join(root, bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad!r} must be refused")


def test_save_audio_writes_a_slugged_wav():
    root = _tmpdir()
    path = save_audio(root, "clara", "My Chapter: One!", _wav())
    assert path.parent == root.resolve()
    assert path.name == "my-chapter-one-.wav" or path.name.startswith("my-chapter")
    assert path.read_bytes()[:4] == b"RIFF"


def test_slugify_falls_back():
    assert slugify("  ") == "tts"
    assert slugify("Hello, World!") == "hello-world"


def test_config_resolves_without_hermes_and_has_no_hardcoded_home():
    saved = tool._CONFIG_GETTER
    try:
        tool.bind_config(None)
        cfg = tool._config()
        assert cfg["base_url"].startswith("http://")
        assert cfg["output_dir"] == str(Path.home() / "Music")
        assert cfg["voice"] and cfg["voice_read"]

        tool.bind_config(lambda key, default:
                         {"output_dir": "~/audio", "base_url": "http://h:1/",
                          "voice": ""}.get(key, default))
        cfg = tool._config()
        assert cfg["base_url"] == "http://h:1"
        assert cfg["output_dir"] == str(Path.home() / "audio")
        assert cfg["voice"] == tool.DEFAULT_VOICE  # empty -> default, not ""
    finally:
        tool.bind_config(saved)


def test_voice_precedence_plugin_then_core_then_constant():
    saved_config, saved_core = tool._CONFIG_GETTER, tool._CORE_GETTER
    core = {"tts.pocket_tts.voice": "eve", "tts.qwen3_tts.voice": "bella"}
    core_get = lambda key, default: core.get(key, default)  # noqa: E731
    try:
        tool.bind_core_config(core_get)

        # No plugin setting: the core preference wins over our constant.
        tool.bind_config(None)
        cfg = tool._config()
        assert cfg["voice_read"] == "eve"
        assert cfg["voice"] == "bella"

        # A plugin setting wins over the core preference.
        tool.bind_config(lambda key, default: {"voice_read": "jean"}.get(key, default))
        assert tool._config()["voice_read"] == "jean"
        assert tool._config()["voice"] == "bella"

        # Absent key on both sides: our constant, never an empty string.
        tool.bind_core_config(None)
        tool.bind_config(None)
        cfg = tool._config()
        assert cfg["voice_read"] == tool.DEFAULT_VOICE_READ
        assert cfg["voice"] == tool.DEFAULT_VOICE

        # A raising core reader is not allowed to break a call.
        def boom(key, default):
            raise RuntimeError("config unavailable")
        tool.bind_core_config(boom)
        assert tool._config()["voice_read"] == tool.DEFAULT_VOICE_READ
    finally:
        tool.bind_config(saved_config)
        tool.bind_core_config(saved_core)


def test_both_schemas_are_wellformed():
    for schema in (tool.SCHEMA, tool.SCHEMA_READ):
        assert schema["name"] and schema["description"]
        props = schema["parameters"]["properties"]
        assert all(p.get("description") for p in props.values())
        assert schema["parameters"]["required"] == []


def test_voice_and_instruct_are_mutually_exclusive():
    calls = [
        lambda: audiobook.synthesize_audiobook(
            "http://127.0.0.1:8080", "hello", voice="clara", instruct="warm"
        ),
        lambda: audiobook.speech(
            "http://127.0.0.1:8080", "hello", voice="clara", instruct="warm"
        ),
    ]
    for call in calls:
        try:
            call()
        except ValueError as exc:
            assert "mutually exclusive" in str(exc)
        else:
            raise AssertionError("expected ValueError for voice+instruct")


def test_tts_audiobook_sends_voice_without_instruct():
    original = (tool._config, tool.resolve_voice,
                tool.synthesize_audiobook, tool.save_audio)
    calls = {}
    try:
        setattr(tool, "_config", lambda: {
            "base_url": "http://127.0.0.1:8080",
            "output_dir": "/tmp",
            "voice": "clara",
        })
        setattr(tool, "resolve_voice",
                lambda base, requested, model=None: requested)

        def fake_synth(base_url, text, *, model=None, voice=None,
                       instruct=None, **kwargs):
            calls.update({"text": text, "voice": voice, "instruct": instruct})
            return b"WAV"

        setattr(tool, "synthesize_audiobook", fake_synth)
        setattr(tool, "save_audio",
                lambda root, voice, title, wav: Path(root) / "out.wav")

        result = json.loads(tool.handle({
            "text": "hello", "voice": "clara", "title": "out",
        }))

        assert calls == {"text": "hello", "voice": "clara", "instruct": None}
        assert result["voice"] == "clara"
        assert result["output_path"] == "/tmp/out.wav"
    finally:
        (tool._config, tool.resolve_voice,
         tool.synthesize_audiobook, tool.save_audio) = original

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
