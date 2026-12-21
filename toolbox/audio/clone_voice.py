"""The ``clone_voice`` pipeline: transcribe → align → install a qwen3_tts voice.

Shared primitives live in :mod:`voice_common`; this module owns the qwen3
workflow: ASR transcript, forced alignment, ``<name>.wav``/``<name>.json``,
the ``prompt_text`` entry, and the swap config's ``capabilities.voices``.

Idempotent: same clip + name returns the existing registration; a different
clip with the same name refuses unless ``overwrite``. ``register_voice``
takes injectable callables so tests need no network or swap.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .voice_common import (
    VoiceError,
    _atomic_write,
    _model_ids,
    _post_multipart,
    detect_language,
    slugify_voice,
    wav_info,
)

DEFAULT_ASR_MODEL = "qwen3_asr"
DEFAULT_ALIGNER_MODEL = "qwen3_forced_aligner"
DEFAULT_TTS_MODEL = "qwen3_tts"
DEFAULT_VOICES_DIR = "/mnt/AI/Models/GGUF/Qwen3-TTS-12Hz-1.7B-Base-GGUF/voices"
DEFAULT_SWAP_CONFIG = "/mnt/AI/AI_Runtimes/llama-swap/config.yaml"
MAX_REFERENCE_SECONDS = 300
MAX_BUDGET_SECONDS = 300  # whole operation; the 420 s tool ceiling is the hard stop
_TIMEOUT = 600  # per-request transport cap; the budget below caps it lower


# ── prompt_text ──

def _flat(text: str) -> str:
    """One-line transcript for the ``name|transcript`` prompt_text format."""
    return " ".join(str(text).split())


_LANGUAGE_PATTERNS = (
    (re.compile("[\u3040-\u30FF]"), "ja"),   # kana
    (re.compile("[\uAC00-\uD7AF]"), "ko"),   # Hangul
    (re.compile("[\u4E00-\u9FFF]"), "zh"),   # Han
    (re.compile("[\u0400-\u04FF]"), "ru"),   # Cyrillic
    (re.compile("[\u0600-\u06FF]"), "ar"),   # Arabic
    (re.compile("[\u0370-\u03FF]"), "el"),   # Greek
)


def read_prompt_entries(path: str | Path) -> list[tuple[str, str]]:
    """Parse ``name|transcript`` lines into (name, transcript), order preserved.

    The transcript is everything after the first ``|``; names cannot contain
    one because voices are slugified.
    """
    p = Path(path).expanduser()
    if not p.is_file():
        return []
    entries: list[tuple[str, str]] = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, _, transcript = line.partition("|")
        name = name.strip()
        if name:
            entries.append((name, transcript.strip()))
    return entries


def upsert_prompt_text(path: str | Path, name: str, transcript: str) -> bool:
    """Insert or replace ``name|transcript``; return False if it was already equal."""
    p = Path(path).expanduser()
    entries = read_prompt_entries(p)
    flat = _flat(transcript)
    for index, (existing_name, existing_text) in enumerate(entries):
        if existing_name == name:
            if existing_text == flat:
                return False
            entries[index] = (name, flat)
            _atomic_write(p, "".join(f"{n}|{t}\n" for n, t in entries))
            return True
    entries.append((name, flat))
    _atomic_write(p, "".join(f"{n}|{t}\n" for n, t in entries))
    return True


# ── swap model preflight / HTTP ──

def _ensure_models(base_url: str, required: list[str]) -> None:
    """Fail early with the available ids and the missing-model fix."""
    available = _model_ids(base_url)
    missing = [m for m in required if m not in available]
    if not missing:
        return
    listed = ", ".join(sorted(available)) or "none"
    hint = ""
    if DEFAULT_ALIGNER_MODEL in missing:
        hint = (f" Add a qwen3_forced_aligner entry to the llama-swap config with "
                f"--family qwen3_forced_aligner --task align, then reload it.")
    raise VoiceError(
        f"swap has no model id(s): {', '.join(missing)}. Available: {listed}.{hint}"
    )


def transcribe(base_url: str, audio_path: str | Path, *,
               model: str = DEFAULT_ASR_MODEL, language: str = "",
               timeout: int = _TIMEOUT) -> str:
    """Transcribe one WAV through swap's /v1/audio/transcriptions."""
    fields = {"model": model}
    if language:
        fields["language"] = language
    data = _post_multipart(base_url, "/v1/audio/transcriptions", fields,
                          audio_path, timeout)
    text = str(data.get("text") or "").strip()
    if not text:
        raise VoiceError("empty transcript from qwen3_asr")
    return text


def align(base_url: str, audio_path: str | Path, text: str, *,
          model: str = DEFAULT_ALIGNER_MODEL, language: str = "",
          timeout: int = _TIMEOUT) -> dict:
    """Align *text* to the WAV; returns the aligner JSON (words, timing)."""
    path = f"/upstream/{urllib.parse.quote(model, safe='')}/v1/audio/alignments"
    fields = {"model": model, "text": text}
    if language:
        fields["language"] = language
    data = _post_multipart(base_url, path, fields, audio_path, timeout)
    words = data.get("words")
    if not isinstance(words, list) or not words:
        raise VoiceError("aligner returned no word timestamps")
    for index, word in enumerate(words):
        if not isinstance(word, dict) or "word" not in word:
            raise VoiceError(f"aligner word[{index}] is not a word object")
        if not ({"start", "end"} & set(word)) and not ({"start_sample", "end_sample"} & set(word)):
            raise VoiceError(f"aligner word[{index}] has no timestamps")
    return data


# ── llama-swap capabilities.voices ──

def _locate_voices_list(lines: list[str], model: str) -> tuple[int, int, int, int]:
    """Return (voices_index, last_item_index, entry_end, item_indent).

    Raises VoiceError when the model or its capabilities.voices list is
    missing, so a config edit never invents structure.
    """
    models_idx = next(
        (i for i, line in enumerate(lines)
         if re.match(r"^models:\s*(#.*)?$", line)),
        None,
    )
    if models_idx is None:
        raise VoiceError("swap config has no models: section")

    model_indent = None
    for i in range(models_idx + 1, len(lines)):
        line = lines[i]
        if line.strip() and not line.lstrip().startswith("#"):
            model_indent = len(line) - len(line.lstrip())
            break
    if model_indent is None:
        raise VoiceError("swap config models: section is empty")

    entry_start = entry_end = None
    for i in range(models_idx + 1, len(lines)):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent < model_indent:
            break
        if indent == model_indent:
            key = line.split(":", 1)[0].strip().strip("\"'")
            if key == model:
                entry_start = i
            elif entry_start is not None:
                entry_end = i
                break
            # else: an earlier sibling entry; keep scanning
    if entry_start is None:
        raise VoiceError(f"model {model!r} not found in swap config")
    if entry_end is None:
        entry_end = len(lines)

    # capabilities block: any key deeper than the model, not a fixed +2
    cap_idx = None
    for i in range(entry_start + 1, entry_end):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= model_indent:
            break
        if line.split(":", 1)[0].strip() == "capabilities":
            cap_idx = i
            break
    if cap_idx is None:
        raise VoiceError(f"model {model!r} has no capabilities block")

    voices_idx = None
    for i in range(cap_idx + 1, entry_end):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= len(lines[cap_idx]) - len(lines[cap_idx].lstrip()):
            break
        if line.split(":", 1)[0].strip() == "voices":
            voices_idx = i
            break
    if voices_idx is None:
        raise VoiceError(f"model {model!r} has no capabilities.voices list")

    voices_indent = len(lines[voices_idx]) - len(lines[voices_idx].lstrip())
    block_end = entry_end
    for i in range(voices_idx + 1, entry_end):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if len(line) - len(line.lstrip()) <= voices_indent:
            block_end = i
            break

    item_indent = None
    for i in range(voices_idx + 1, block_end):
        if lines[i].lstrip().startswith("- "):
            item_indent = len(lines[i]) - len(lines[i].lstrip())
            break
    if item_indent is None:
        item_indent = voices_indent + 2

    last_item = voices_idx
    for i in range(voices_idx + 1, block_end):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent == item_indent and line.lstrip().startswith("- "):
            last_item = i
            continue
        if indent <= voices_indent:
            break
    return voices_idx, last_item, block_end, item_indent


def _item_name(line: str) -> str:
    value = line.strip()[2:].strip()
    return value.strip('"').strip("'")


def add_capability(config_path: str | Path, model: str, name: str) -> dict:
    """Add *name* to *model*'s capabilities.voices, with a timestamped backup.

    Returns {"updated": bool, "already_listed": bool, "backup": str|None}.
    """
    p = Path(config_path).expanduser()
    if not p.is_file():
        raise VoiceError(f"swap config not found: {config_path}")
    text = p.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    voices_idx, last_item, entry_end, item_indent = _locate_voices_list(lines, model)

    listed = {
        _item_name(lines[i])
        for i in range(voices_idx + 1, entry_end)
        if len(lines[i]) - len(lines[i].lstrip()) == item_indent
        and lines[i].lstrip().startswith("- ")
    }
    if name in listed:
        return {"updated": False, "already_listed": True, "backup": None}

    if last_item > voices_idx:
        insert_at = last_item + 1
    else:
        insert_at = voices_idx + 1
    new_line = " " * item_indent + f"- {name}\n"
    updated = lines[:insert_at] + [new_line] + lines[insert_at:]
    backup = p.with_name(f"{p.name}.bak-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}")
    backup.write_text(text, encoding="utf-8")
    _atomic_write(p, "".join(updated))
    return {"updated": True, "already_listed": False, "backup": str(backup)}


# ── orchestration ──

def _budget_left(deadline: float, budget: float) -> float:
    """Seconds left on the clone_voice budget; raise once it is gone."""
    left = deadline - time.monotonic()
    if left <= 0:
        raise VoiceError(
            f"clone_voice exceeded its {budget}s budget; raise the plugin's "
            "timeout_s or use a shorter clip"
        )
    return left


def _call_timeout(timeout: int, deadline: float, budget: float) -> int:
    """Per-request HTTP timeout capped by the remaining budget (never 0)."""
    return max(1, min(int(timeout), int(_budget_left(deadline, budget))))


def register_voice(
    input_path: str | Path,
    *,
    name: str | None = None,
    target_dir: str | Path | None = None,
    language: str = "",
    overwrite: bool = False,
    base_url: str = "http://127.0.0.1:8080",
    voices_dir: str | Path = DEFAULT_VOICES_DIR,
    swap_config: str | Path = DEFAULT_SWAP_CONFIG,
    asr_model: str = DEFAULT_ASR_MODEL,
    aligner_model: str = DEFAULT_ALIGNER_MODEL,
    tts_model: str = DEFAULT_TTS_MODEL,
    max_seconds: int = MAX_REFERENCE_SECONDS,
    timeout: int = _TIMEOUT,
    budget_seconds: float = MAX_BUDGET_SECONDS,
    transcribe_fn: Callable[..., str] | None = None,
    align_fn: Callable[..., dict] | None = None,
    models_fn: Callable[..., None] | None = None,
) -> dict:
    """Transcribe, align, and install one voice. See the module docstring.

    ``budget_seconds`` caps the whole operation (pre-check, ASR, align,
    install). The per-request HTTP timeout is capped by what is left, so the
    handler stays under the 420 s sequential-tool ceiling.
    """
    transcribe_fn = transcribe_fn or transcribe
    align_fn = align_fn or align
    models_fn = models_fn or _ensure_models

    src = Path(input_path).expanduser()
    info = wav_info(src)
    if info["seconds"] > max_seconds:
        raise VoiceError(
            f"audio is {info['seconds']}s (max {max_seconds}s); "
            "trim it to a short reference clip"
        )

    voice = slugify_voice(name or Path(src).stem)
    if not voice:
        raise VoiceError(
            f"cannot derive a voice name from {Path(src).name!r}; pass 'name'"
        )

    budget_seconds = max(0.1, float(budget_seconds))
    deadline = time.monotonic() + budget_seconds

    target = Path(target_dir or voices_dir).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    prompt_path = target / "prompt_text"
    wav_path = target / f"{voice}.wav"
    json_path = target / f"{voice}.json"

    # Cheap idempotency: this exact clip already registered under this name.
    same_clip = wav_path.is_file() and wav_path.read_bytes() == src.read_bytes()
    entries = dict(read_prompt_entries(prompt_path))
    if not overwrite and same_clip and voice in entries:
        existing_json = {}
        if json_path.is_file():
            try:
                existing_json = json.loads(json_path.read_text("utf-8"))
            except (OSError, ValueError):
                existing_json = {}
        capabilities = add_capability(swap_config, tts_model, voice)
        return {
            "name": voice,
            "language": existing_json.get("language"),
            "transcript": entries[voice],
            "word_count": existing_json.get("word_count"),
            "wav_path": str(wav_path),
            "alignment_path": str(json_path),
            "prompt_text_path": str(prompt_path),
            "prompt_text_updated": False,
            "capabilities_updated": capabilities["updated"],
            "capabilities_already_listed": capabilities["already_listed"],
            "swap_config_backup": capabilities["backup"],
            "swap_config": str(Path(swap_config).expanduser()),
            "existing": True,
        }
    if not overwrite and voice in entries:
        raise VoiceError(
            f"voice {voice!r} already exists in {prompt_path} with a different "
            "clip; pass overwrite=true to replace it, or choose another name"
        )

    # Fail before any work if the capabilities target is unusable.
    config_path = Path(swap_config).expanduser()
    if not config_path.is_file():
        raise VoiceError(f"swap config not found: {swap_config}")
    _locate_voices_list(
        config_path.read_text(encoding="utf-8").splitlines(keepends=True), tts_model
    )

    _budget_left(deadline, budget_seconds)
    models_fn(base_url, [asr_model, aligner_model, tts_model])

    transcript = transcribe_fn(
        base_url, src, model=asr_model, language=language,
        timeout=_call_timeout(timeout, deadline, budget_seconds),
    ).strip()
    if not transcript:
        raise VoiceError("empty transcript from qwen3_asr")
    align_language = language or detect_language(transcript)
    result = align_fn(
        base_url, src, transcript, model=aligner_model,
        language=align_language,
        timeout=_call_timeout(timeout, deadline, budget_seconds),
    )
    words = result.get("words") if isinstance(result, dict) else None
    if not isinstance(words, list) or not words:
        raise VoiceError("aligner returned no word timestamps")

    _budget_left(deadline, budget_seconds)

    # Reference audio first, then the alignment, then the prompt entry: a
    # failure before the last step leaves files that are not registered.
    tmp_wav = target / f".{voice}.wav.tmp-{os.getpid()}"
    try:
        tmp_wav.write_bytes(src.read_bytes())
        os.replace(tmp_wav, wav_path)
    except BaseException:
        try:
            tmp_wav.unlink()
        except OSError:
            pass
        raise

    payload = {
        "name": voice,
        "source": str(src),
        "language": align_language,
        "audio": info,
        "transcript": transcript,
        "word_count": len(words),
        "words": words,
        "timing": result.get("timing"),
    }
    _atomic_write(json_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    prompt_updated = upsert_prompt_text(prompt_path, voice, transcript)

    capabilities = add_capability(swap_config, tts_model, voice)
    return {
        "name": voice,
        "language": align_language,
        "transcript": transcript,
        "word_count": len(words),
        "wav_path": str(wav_path),
        "alignment_path": str(json_path),
        "prompt_text_path": str(prompt_path),
        "prompt_text_updated": prompt_updated,
        "capabilities_updated": capabilities["updated"],
        "capabilities_already_listed": capabilities["already_listed"],
        "swap_config_backup": capabilities["backup"],
        "swap_config": str(Path(swap_config).expanduser()),
        "reload_required": True,
        "existing": False,
    }


