"""Push this plugin's chosen models into Hermes' own ``tts``/``stt`` config.

Why a command rather than an automatic write: the native picker offers only a
provider it can select, so switching away from a swap model can strand you —
the plugin's providers stop being offered and there is no way back from the UI.
The plugin settings state the intent; this module writes it, using the same
writer as ``hermes config set``. It runs only when the user asks
(``hermes utils``), never at load.

:func:`desired` and :func:`changes` are pure and testable without Hermes;
:func:`run` is the only part that reads and writes the config file.
"""
from __future__ import annotations

from typing import Any, Optional

from .models import STT_MODELS, TTS_MODELS, tts_voice_key


def desired(settings: dict[str, Any]) -> dict[str, Any]:
    """Core config paths this plugin wants, from its own settings.

    Only what it owns: the chosen models, and a voice only when one was set
    explicitly. An empty or unrecognised choice is skipped, so a stale value
    can never blank a working config.
    """
    out: dict[str, Any] = {}
    tts_model = str(settings.get("tts_model") or "").strip()
    if tts_model in TTS_MODELS:
        out["tts.provider"] = tts_model
        voice = str(settings.get(tts_voice_key(tts_model)) or "").strip()
        if voice:
            out[f"tts.{tts_model}.voice"] = voice
    stt_model = str(settings.get("stt_model") or "").strip()
    if stt_model in STT_MODELS:
        out["stt.provider"] = stt_model
    return out


def _walk(cfg: dict, path: str) -> Any:
    node: Any = cfg
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _assign(cfg: dict, path: str, value: Any) -> None:
    parts = path.split(".")
    node: Any = cfg
    for part in parts[:-1]:
        child = node.get(part)
        if not isinstance(child, dict):
            child = {}
            node[part] = child
        node = child
    node[parts[-1]] = value


def changes(cfg: dict, wanted: dict[str, Any]) -> list[tuple[str, Any, Any]]:
    """``(path, current, wanted)`` for every value that would actually move."""
    moved = []
    for path, value in wanted.items():
        current = _walk(cfg, path)
        if current != value:
            moved.append((path, current, value))
    return moved


def run(settings: dict[str, Any], *,
        dry_run: bool = False) -> tuple[list[tuple[str, Any, Any]], Optional[str]]:
    """Apply *settings* to the core config; returns ``(changes, error)``.

    Writes through ``load_config`` + ``save_config`` — the documented pair, the
    same one ``hermes config set`` uses, which keeps schema defaults out of the
    file and refuses a managed install.
    """
    wanted = desired(settings)
    if not wanted:
        return [], "nothing to apply: set tts_model or stt_model first"

    from hermes_cli.config import is_managed, load_config, save_config

    if is_managed():
        return [], "this install is managed; its config is read-only"

    cfg = load_config() or {}
    moved = changes(cfg, wanted)
    if dry_run or not moved:
        return moved, None
    for path, _current, value in moved:
        _assign(cfg, path, value)
    save_config(cfg, merge_existing=True)
    return moved, None
