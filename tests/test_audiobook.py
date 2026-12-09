"""Checks for audiobook logic — runnable as `python tests/test_audiobook.py`
or under pytest. No Hermes, no network: HTTP paths are not tested here."""
from __future__ import annotations

import io
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolbox.audio.audiobook import merge_wavs, split_text  # noqa: E402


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


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
