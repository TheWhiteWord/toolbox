"""Tests for the voice_design tool (fake synthesis, temp output)."""

from __future__ import annotations

import json

import pytest

from toolbox.audio import tool, voice_design


INSTRUCT = (
    "A warm, dry, measured American woman in her thirties with a faint "
    "grain, a brisk conversational pace and inquisitive rising intonation."
)

TEXT = (
    "The water's barely moving yet, just little bubbles crawling up the side. "
    "I wait, listening to the pot before I touch it."
)


def _fake_synth(calls: dict):
    def synth(base_url, text, instruct, *, model="qwen3_tts_vd", **kwargs):
        calls.update({
            "base_url": base_url,
            "text": text,
            "instruct": instruct,
            "model": model,
        })
        return b"RIFF*fake-wav"
    return synth


def _install(monkeypatch, tmp_path, calls, model="qwen3_tts_vd"):
    monkeypatch.setattr(voice_design, "synthesize_voice_design", _fake_synth(calls))
    monkeypatch.setattr(voice_design, "_delivery_config", lambda: {
        "base_url": "http://127.0.0.1:8080",
        "output_dir": str(tmp_path),
        "delivery_model": model,
    })


def test_voice_design_lives_outside_tool():
    assert not hasattr(tool, "handle_voice_design")
    assert not hasattr(tool, "SCHEMA_VOICE_DESIGN")
    assert not hasattr(voice_design, "audiobook")


def test_design_writes_wav_and_returns_path(monkeypatch, tmp_path):
    calls = {}
    _install(monkeypatch, tmp_path, calls)

    result = voice_design.handle_voice_design({
        "name": "Ada Lovelace",
        "instruct": INSTRUCT,
        "text": TEXT,
    })

    assert result == str(tmp_path / "ada-lovelace.wav")
    assert (tmp_path / "ada-lovelace.wav").read_bytes() == b"RIFF*fake-wav"
    assert not (tmp_path / "ada-lovelace.json").exists()

    assert calls["text"] == TEXT
    assert calls["instruct"] == INSTRUCT
    assert calls["model"] == "qwen3_tts_vd"


def test_design_honours_overrides(monkeypatch, tmp_path):
    calls = {}
    _install(monkeypatch, tmp_path, calls, model="custom_vd")
    out = tmp_path / "nested" / "out"

    result = voice_design.handle_voice_design({
        "name": "Mara",
        "instruct": INSTRUCT,
        "text": TEXT,
        "model": "custom_vd",
        "output_dir": str(out),
    })

    assert result == str(out / "mara.wav")
    assert (out / "mara.wav").read_bytes() == b"RIFF*fake-wav"
    assert not (out / "mara.json").exists()
    assert calls["model"] == "custom_vd"


@pytest.mark.parametrize("args, needle", [
    ({"instruct": INSTRUCT, "text": TEXT}, "name"),
    ({"name": "Ada", "text": TEXT}, "instruct"),
    ({"name": "Ada", "instruct": INSTRUCT, "text": "   "},
     "text"),
])
def test_design_bad_args_do_not_write(monkeypatch, tmp_path, args, needle):
    calls = {}
    _install(monkeypatch, tmp_path, calls)

    result = json.loads(voice_design.handle_voice_design(args))

    assert "error" in result
    assert needle in result["error"]
    assert calls == {}
    assert list(tmp_path.iterdir()) == []


def test_synthesize_voice_design_posts_instruct(monkeypatch):
    calls = {}

    def fake_speech(base_url, text, *, model, instruct, timeout):
        calls.update({
            "base_url": base_url,
            "text": text,
            "model": model,
            "instruct": instruct,
            "timeout": timeout,
        })
        return b"WAV"

    monkeypatch.setattr(voice_design, "_speech", fake_speech)

    out = voice_design.synthesize_voice_design(
        "http://127.0.0.1:8080", "hello there", "a warm voice", model="m",
    )

    assert out == b"WAV"
    assert calls["text"] == "hello there"
    assert calls["model"] == "m"
    assert calls["instruct"] == "a warm voice"
    assert calls["base_url"] == "http://127.0.0.1:8080"