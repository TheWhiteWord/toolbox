#!/usr/bin/env python3
"""Smoke test suite for qwen3-tts-voice-designer."""
import subprocess, sys, tempfile
from pathlib import Path
SCRIPT = Path(__file__).resolve().parent / "stage.py"
def run(args, root):
    return subprocess.run([sys.executable, str(SCRIPT)] + args + ["--runs-root", str(root)], capture_output=True, text=True, timeout=30)
def main():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "runs"
        brief = Path(td) / "brief.md"
        brief.write_text("# Sample Brief\n", encoding="utf-8")
        r0 = run(["start", "smoke", str(brief)], root)
        r1 = run(["1", "smoke"], root)
        r2 = run(["2", "smoke"], root)
        ok = r0.returncode == 0 and r1.returncode == 0 and r2.returncode == 1
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
if __name__ == "__main__":
    sys.exit(main())
