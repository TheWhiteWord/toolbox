"""Checks for shared voice primitives — runnable as `python tests/test_voice_common.py`
or under pytest. No Hermes, no network: the HTTP helpers get a local server.
"""
from __future__ import annotations

import array
import io
import json
import math
import sys
import tempfile
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolbox.audio.voice_common import (  # noqa: E402
    VoiceError,
    _model_ids,
    _multipart,
    _post_multipart,
    detect_language,
    slugify_voice,
    wav_info,
)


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

# ── input/name validation ─────────────────────────────────────────────────

def test_slugify_voice():
    assert slugify_voice("My Voice!") == "my-voice"
    assert slugify_voice("  ") == ""
    assert slugify_voice("already-a_slug") == "already-a-slug"


def test_detect_language_falls_back_to_script():
    assert detect_language("Hello world.") == "en"
    assert detect_language("Привет, мир") == "ru"
    assert detect_language("こんにちは") == "ja"
    assert detect_language("한국어") == "ko"
    assert detect_language("中国") == "zh"


def test_wav_info_accepts_pcm_wav_and_rejects_others():
    root = _tmpdir()
    good = root / "good.wav"
    good.write_bytes(_wav_bytes(0.25))
    info = wav_info(good)
    assert info["seconds"] == 0.25
    assert info["channels"] == 1
    assert info["sample_width"] == 2
    assert info["sample_rate"] == 24000

    bad = root / "bad.wav"
    bad.write_bytes(b"not a wav file")
    try:
        wav_info(bad)
    except VoiceError as exc:
        assert "WAV" in str(exc)
    else:
        raise AssertionError("non-WAV must raise VoiceError")


# ── HTTP helpers ──────────────────────────────────────────────────────────

def _serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_multipart_contains_fields_and_file():
    root = _tmpdir()
    src = root / "clip.wav"
    src.write_bytes(_wav_bytes(0.1))
    body, content_type = _multipart({"model": "m", "language": "en"}, src)
    assert content_type.startswith("multipart/form-data; boundary=")
    assert b'name="model"' in body and b"\r\n\r\nm\r\n" in body
    assert b'name="language"' in body and b"\r\n\r\nen\r\n" in body
    assert b'filename="clip.wav"' in body
    assert _wav_bytes(0.1) in body


def test_http_helpers_roundtrip():
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = json.dumps({"data": [{"id": "a"}, {"id": "b"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self):
            length = int(self.headers["Content-Length"])
            seen["body"] = self.rfile.read(length)
            payload = json.dumps({"ok": True}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = _serve(Handler)
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        assert _model_ids(base) == {"a", "b"}
        root = _tmpdir()
        src = root / "clip.wav"
        src.write_bytes(_wav_bytes(0.1))
        assert _post_multipart(base, "/v1/test", {"model": "m"}, src, 5) == {"ok": True}
        assert b'filename="clip.wav"' in seen["body"]
    finally:
        server.shutdown()
        server.server_close()




if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
