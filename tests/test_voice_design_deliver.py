"""Tests for the voice_design_deliver tool (fake synthesis, temp output)."""

from __future__ import annotations

import json

import pytest

from toolbox.audio import audiobook, tool


DESCRIPTION = {
    "voice": {
        "gender": "female",
        "age": "30",
        "pitch": "mid",
        "timbre": "warm with a faint grain",
        "resonance": "chest-forward",
        "texture": "soft, slightly dry",
        "pace": "brisk",
        "rhythm": "lightly syncopated",
        "intonation": "inquisitive rise at phrase ends",
        "articulation": "crisp but soft",
        "name": "Ada",
        "ethnicity": "American",
    },
    "text": (
        "A warm, dry, measured American woman in her thirties with a faint "
        "grain, a brisk conversational pace and inquisitive rising intonation."
    ),
    "context": "a kitchen at dawn",
    "emotion": "curiosity",
}

IDENTITY = {
    "vocabulary": "plain words with occasional concrete nouns",
    "formality": "casual, no slang-heavy affect",
    "directness": "honest, answers the question first",
    "expressiveness": "moderate; feeling shown through specifics",
    "fluency": "fluid, self-corrects once",
    "sentence_habits": "short declaratives mixed with one longer sentence",
    "verbal_habits": "occasional self-correction and plain repetition",
    "humour": "dry, understated",
    "communication_style": "pragmatic, concrete",
    "social_adaptation": "direct with colleagues, warmer with friends",
    "summary": "A pragmatic home cook who thinks aloud over morning coffee.",
}

SCRIPT = (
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
    monkeypatch.setattr(tool, "synthesize_voice_design", _fake_synth(calls))
    monkeypatch.setattr(tool, "_delivery_config", lambda: {
        "base_url": "http://127.0.0.1:8080",
        "output_dir": str(tmp_path),
        "delivery_model": model,
    })


def test_deliver_writes_wav_and_character_card(monkeypatch, tmp_path):
    calls = {}
    _install(monkeypatch, tmp_path, calls)

    result = json.loads(tool.handle_voice_design_deliver({
        "name": "Ada Lovelace",
        "description": DESCRIPTION,
        "identity": IDENTITY,
        "script": SCRIPT,
    }))

    assert "error" not in result
    assert result["audio_path"] == str(tmp_path / "ada-lovelace.wav")
    assert result["json_path"] == str(tmp_path / "ada-lovelace.json")
    assert result["model"] == "qwen3_tts_vd"
    assert (tmp_path / "ada-lovelace.wav").read_bytes() == b"RIFF*fake-wav"

    assert calls["text"] == SCRIPT
    assert calls["instruct"] == DESCRIPTION["text"]
    assert calls["model"] == "qwen3_tts_vd"

    card = json.loads((tmp_path / "ada-lovelace.json").read_text(encoding="utf-8"))
    assert card["name"] == "Ada Lovelace"
    assert card["description"] == DESCRIPTION
    assert card["identity"] == IDENTITY
    assert card["script"] == SCRIPT
    assert "request" not in card
    assert card["meta"]["audio"] == "ada-lovelace.wav"
    assert card["meta"]["model"] == "qwen3_tts_vd"
    assert card["meta"]["chars"] == len(SCRIPT)
    assert card["meta"]["bytes"] == len(b"RIFF*fake-wav")


def test_deliver_accepts_json_strings_and_overrides(monkeypatch, tmp_path):
    calls = {}
    _install(monkeypatch, tmp_path, calls, model="custom_vd")
    out = tmp_path / "nested" / "out"

    result = json.loads(tool.handle_voice_design_deliver({
        "name": "Mara",
        "description": json.dumps(DESCRIPTION),
        "identity": json.dumps(IDENTITY),
        "script": SCRIPT,
        "model": "custom_vd",
        "output_dir": str(out),
    }))

    assert "error" not in result
    assert result["audio_path"] == str(out / "mara.wav")
    assert result["json_path"] == str(out / "mara.json")
    assert calls["model"] == "custom_vd"
    card = json.loads((out / "mara.json").read_text(encoding="utf-8"))
    assert card["description"] == DESCRIPTION
    assert card["identity"] == IDENTITY
    assert card["meta"]["model"] == "custom_vd"


@pytest.mark.parametrize("args, needle", [
    ({"description": DESCRIPTION, "identity": IDENTITY, "script": SCRIPT},
     "name"),
    ({"name": "Ada", "identity": IDENTITY, "script": SCRIPT},
     "description"),
    ({"name": "Ada", "description": {"voice": {}}, "identity": IDENTITY,
      "script": SCRIPT},
     "description"),
    ({"name": "Ada", "description": DESCRIPTION, "identity": {},
      "script": SCRIPT},
     "identity"),
    ({"name": "Ada", "description": DESCRIPTION, "identity": IDENTITY,
      "script": "   "},
     "script"),
])
def test_deliver_bad_args_do_not_write(monkeypatch, tmp_path, args, needle):
    calls = {}
    _install(monkeypatch, tmp_path, calls)

    result = json.loads(tool.handle_voice_design_deliver(args))

    assert "error" in result
    assert needle in result["error"]
    assert calls == {}
    assert list(tmp_path.iterdir()) == []


def test_speech_payload_includes_instruct_only_when_given():
    assert audiobook._speech_payload(
        "model", "text", None, "a warm voice"
    ) == {"model": "model", "input": "text", "instruct": "a warm voice"}
    assert "instruct" not in audiobook._speech_payload(
        "model", "text", "bella", None
    )


def test_synthesize_voice_design_passes_instruct(monkeypatch):
    calls = {}

    def fake_speech(base_url, text, model=None, voice=None, instruct=None,
                    timeout=None):
        calls.update({
            "base_url": base_url,
            "text": text,
            "model": model,
            "voice": voice,
            "instruct": instruct,
        })
        return b"WAV"

    monkeypatch.setattr(audiobook, "speech", fake_speech)

    out = audiobook.synthesize_voice_design(
        "http://127.0.0.1:8080", "hello there", "a warm voice", model="m",
    )

    assert out == b"WAV"
    assert calls["text"] == "hello there"
    assert calls["model"] == "m"
    assert calls["voice"] is None
    assert calls["instruct"] == "a warm voice"