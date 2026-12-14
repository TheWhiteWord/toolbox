"""toolbox-utils: capabilities that complement Hermes without exposing tools.

Two domains, one plugin, kept modular: :func:`register_audio` and
:func:`register_comfy` each own their settings and hooks, and ``register``
only orchestrates.

**Audio** — llama-swap's audio models: ``pocket_tts`` and ``qwen3_tts``
register as TTS providers, ``qwen3_asr`` as a transcription provider.
Nothing here adds an agent tool — the agents keep using the built-in speech
tools, and the surface is Hermes's own ``tts.provider`` / ``stt.provider``.
``tts_model`` / ``stt_model`` are *intent*: they are written into Hermes'
own config by ``hermes utils`` / ``/utils``, and by ``on_session_start``
when ``enforce_model`` is on (the default). Nothing writes at load.

**ComfyUI VRAM guard** — the machine's one GPU is shared between the local
model server and ComfyUI renders. When a render tool is about to run,
:mod:`comfy`'s ``Guard`` unloads whatever llama-swap is holding on the card
first (CPU complements like ``pocket_tts`` are spared) and frees ComfyUI's
memory after, so a local brain gets the card back; a cloud brain never
triggers it. The guard also annotates the render's result with what it did,
forces ``wait=False`` renders synchronous on a local brain, and injects a
one-time mode briefing at the session's first LLM call. The plugin curates
the comfy-mcp toolset through ``comfy_mcp_exclude`` (written into the
profile's MCP config by the same apply as the audio intent, repaired at
session start).

Settings come from ``config_schema`` through ``ctx.get_config`` and are read
once here, then injected, so no module global is touched at call time.

Hermes installs whole plugins, so the per-profile "install only this part"
switch is a setting: ``audio_enabled`` / ``comfy_enabled`` stand a component
down completely — no providers or hooks registered, and its settings stripped
from every apply (manual or session). Turning one off never un-writes what it
already wrote; it means "hands off" from now on. Both default to on.
"""
from __future__ import annotations

import logging

from .swap import default_base

logger = logging.getLogger(__name__)

_SETTING_KEYS = ("tts_model", "stt_model")
_TRUTHY = {"1", "true", "yes", "on"}
# Component masters: one plugin, per-profile mixes. Hermes installs whole
# plugins — these settings are the per-profile "install only this part"
# switch, reversible from the settings form without reinstalling. Mirrored
# by the manifest defaults, which a test pins to these constants.
DEFAULT_AUDIO_ENABLED = True
# The plugin's settings own tts.provider / stt.provider, so drift is repaired at
# session start unless the user turns that off. Mirrored by the manifest
# default, which a test pins to this constant.
DEFAULT_ENFORCE_MODEL = True


def _audio_enabled(get) -> bool:
    return _truthy(get("audio_enabled", DEFAULT_AUDIO_ENABLED))


def _comfy_enabled(get) -> bool:
    from . import comfy
    return _truthy(get("comfy_enabled", comfy.DEFAULT_COMFY_ENABLED))


def _truthy(value) -> bool:
    """A settings bool, however it was stored (YAML bool, or a typed string)."""
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in _TRUTHY


def _settings(get) -> dict:
    """Every setting this plugin acts on, resolved through ``ctx.get_config``.

    The defaults are passed here because ``get_config`` returns the caller's
    default for an unset key — the schema default is only what the settings
    form displays.
    """
    from .models import (DEFAULT_STT_MODEL, DEFAULT_STT_STREAMING,
                         DEFAULT_TTS_MODEL, TTS_MODELS, tts_voice_key)
    from . import comfy as _comfy

    defaults = {"tts_model": DEFAULT_TTS_MODEL, "stt_model": DEFAULT_STT_MODEL}
    defaults.update({tts_voice_key(m): "" for m in TTS_MODELS})
    defaults.update({
        "comfy_mcp_server": _comfy.DEFAULT_MCP_SERVER,
        "comfy_mcp_exclude": _comfy.DEFAULT_MCP_EXCLUDE,
    })
    out = {key: str(get(key, value) or "").strip() for key, value in defaults.items()}
    # bool outside the stringifier: an explicit false must survive as False,
    # not collapse to the empty string (which would read back as "unset").
    out["stt_streaming"] = get("stt_streaming", DEFAULT_STT_STREAMING)
    return out


def _cli_setup(parser) -> None:
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would change and write nothing")


def _apply_once(get, dry: bool, include_audio: bool = True,
                include_comfy: bool = True) -> tuple[list[str], bool]:
    """Run the apply and describe it. ``(lines, ok)`` — shared by all surfaces.

    A disabled component is stripped from the settings before the apply, so
    it never writes intent its profile did not ask for (and never removes a
    config value either — disabling means "hands off", not "undo").
    """
    from . import apply

    settings = _settings(get)
    if not include_audio:
        settings = {**settings, "tts_model": "", "stt_model": ""}
    if not include_comfy:
        settings = {**settings, "comfy_mcp_server": "", "comfy_mcp_exclude": ""}
    moved, error = apply.run(settings, dry_run=dry)
    if error:
        return [f"toolbox-utils: {error}"], False
    if not moved:
        return ["toolbox-utils: Hermes config already matches these settings"], True
    lines = [f"  {'would set' if dry else 'set'} {path}: {current!r} -> {value!r}"
             for path, current, value in moved]
    lines.append("toolbox-utils: dry run, nothing written" if dry
                 else "toolbox-utils: Hermes config updated")
    return lines, True


def _cli_handler(args, get) -> int:
    """``hermes utils``: write the plugin's choices into Hermes' own config."""
    lines, ok = _apply_once(get, bool(getattr(args, "dry_run", False)),
                            include_audio=_audio_enabled(get),
                            include_comfy=_comfy_enabled(get))
    print("\n".join(lines))
    return 0 if ok else 1


def _command(raw_args: str, get) -> str:
    """``/utils [--dry-run]``: the same apply, from inside a session.

    A settings change cannot trigger a write — Hermes fires no hook on it — so
    the action needs a surface you invoke. This is the one that needs no shell.
    """
    lines, _ok = _apply_once(get, "--dry-run" in str(raw_args or "").split(),
                             include_audio=_audio_enabled(get),
                             include_comfy=_comfy_enabled(get))
    return "\n".join(line.strip() for line in lines)


def _session_hook(get) -> None:
    """``on_session_start``: put the models back when nothing else will, and
    repair the comfy-mcp tool filter when it drifted.

    This is the only way the choices repair themselves, because Hermes fires
    no hook on a settings save. Each part stands down on its own switch: the
    audio part when ``enforce_model`` is off (or the component itself), the
    filter part when the component or ``comfy_mcp_exclude`` is off. Hooks are
    fail-open, so this must not raise.
    """
    include_audio = (_audio_enabled(get)
                     and _truthy(get("enforce_model", DEFAULT_ENFORCE_MODEL)))
    include_comfy = _comfy_enabled(get)
    if not include_audio and not include_comfy:
        return
    try:
        lines, _ok = _apply_once(get, dry=False, include_audio=include_audio,
                                 include_comfy=include_comfy)
    except Exception as exc:  # noqa: BLE001 - a hook must never break a session
        logger.debug("toolbox-utils: could not re-assert the settings: %s", exc)
        return
    changed = [line.strip() for line in lines if line.strip().startswith("set ")]
    if changed:
        logger.info("toolbox-utils: re-asserted %s", "; ".join(changed))


def register_audio(ctx, get) -> None:
    """The TTS/STT providers and the load-time warning. No apply surfaces —
    those are shared, so ``register`` owns them (``_register_apply_surfaces``).
    """
    if not _audio_enabled(get):
        return

    from . import providers
    from .models import DEFAULT_STT_MODEL, STT_MODELS, TTS_MODELS, tts_voice_key

    base_url = str(get("base_url", "") or "").strip().rstrip("/") or default_base()
    # One voice setting per model: a static config_schema cannot make one
    # field's choices depend on another's value.
    voices = {model_id: str(get(tts_voice_key(model_id), "") or "").strip()
              for model_id in TTS_MODELS}
    stt_model = str(get("stt_model", DEFAULT_STT_MODEL) or "").strip()

    # Deselecting the model Hermes is configured to use would stop STT working
    # with no other sign, so say it once at load instead.
    configured_stt = providers.core_provider("stt")
    if (stt_model in STT_MODELS and configured_stt in STT_MODELS
            and configured_stt != stt_model):
        logger.warning(
            "toolbox-utils: stt.provider is %r but stt_model is %r, so %r will "
            "not register and Hermes will not use it. Run `hermes utils`.",
            configured_stt, stt_model, configured_stt)

    for provider in providers.all_providers(base_url, voices, stt_model):
        if providers.is_transcription(provider):
            ctx.register_transcription_provider(provider)
        else:
            ctx.register_tts_provider(provider)


def _register_apply_surfaces(ctx, get) -> None:
    """The manual apply surfaces: ``/utils`` in-session and ``hermes utils``.

    Registered whatever the component toggles say: the surfaces apply only
    what the enabled components own, so the comfy filter keeps its manual
    apply even with the audio component off.
    """
    ctx.register_command(
        "utils",
        handler=lambda raw_args: _command(raw_args, get),
        description=("Apply the toolbox-utils settings to Hermes' own config "
                     "(--dry-run to preview)"),
        args_hint="[--dry-run]",
    )
    ctx.register_cli_command(
        name="utils",
        help="Write toolbox-utils' settings into Hermes' own config",
        setup_fn=_cli_setup,
        handler_fn=lambda args: _cli_handler(args, get),
        description=(
            "Applies the enabled components' settings: tts_model / stt_model / "
            "voice settings to tts.provider, stt.provider and tts.<model>.voice, "
            "and the comfy-mcp tool filter to the profile's MCP config. Use it "
            "after a settings change to make it take effect."
        ),
    )


def _comfy_settings(get) -> dict:
    """The guard's resolved settings — typed, from the string settings store."""
    from . import comfy

    return {
        "swap_base": comfy.swap_base_url(str(get("comfy_swap_base_url", "") or "")),
        "comfy_base": comfy.comfy_base_url(str(get("comfy_base_url", "") or "")),
        "heavy_tools": comfy.parse_list(
            get("comfy_heavy_tools", ",".join(comfy.DEFAULT_HEAVY_TOOLS))),
        "script_patterns": comfy.parse_list(
            get("comfy_script_patterns", ",".join(comfy.DEFAULT_SCRIPT_PATTERNS))),
        "cmd_tools": comfy.parse_list(
            get("comfy_cmd_tools", ",".join(comfy.DEFAULT_CMD_TOOLS))),
        "spare_models": comfy.parse_list(
            get("comfy_spare_models", ",".join(comfy.DEFAULT_SPARE_MODELS))),
        "unload_timeout_s": comfy.parse_timeout(get("comfy_unload_timeout_s", None)),
        "keep_llm": _truthy(get("comfy_keep_llm", comfy.DEFAULT_KEEP_LLM)),
        "free_after": _truthy(get("comfy_free_after", comfy.DEFAULT_FREE_AFTER)),
        "local_providers": comfy.parse_list(
            get("comfy_local_providers", ",".join(comfy.DEFAULT_LOCAL_PROVIDERS))),
    }


def register_comfy(ctx, get) -> None:
    """The VRAM guard hooks, the mode briefing, nothing else.

    The tool filter (D6) has no hook here: it shares the audio intent's
    apply path, so the session hook repairs both.
    """
    from . import comfy

    if not _comfy_enabled(get):
        return

    guard = _truthy(get("comfy_guard_enabled", comfy.DEFAULT_GUARD_ENABLED))
    brief = _truthy(get("comfy_brief_enabled", comfy.DEFAULT_BRIEF_ENABLED))
    if not guard and not brief:
        return

    settings = _comfy_settings(get)
    if guard:
        guard_obj = comfy.Guard(
            swap_base=settings["swap_base"], comfy_base=settings["comfy_base"],
            heavy_tools=settings["heavy_tools"],
            script_patterns=settings["script_patterns"],
            cmd_tools=settings["cmd_tools"],
            spare_models=settings["spare_models"],
            unload_timeout_s=settings["unload_timeout_s"],
            keep_llm=settings["keep_llm"], free_after=settings["free_after"])
        ctx.register_hook("pre_tool_call", guard_obj.pre_tool_call)
        ctx.register_hook("post_tool_call", guard_obj.post_tool_call)
        ctx.register_hook("transform_tool_result", guard_obj.transform_tool_result)

    if brief:
        local_providers = settings["local_providers"]

        def _brief_hook(**kw):
            """First LLM call of a session: the local-mode briefing (D7)."""
            try:
                if not kw.get("is_first_turn"):
                    return None
                from hermes_cli.config import load_config
                cfg = load_config() or {}
                provider = (cfg.get("model") or {}).get("provider") or ""
                if comfy.is_local(provider, local_providers):
                    return {"context": comfy.LOCAL_BRIEF}
                return None
            except Exception:  # noqa: BLE001 - a hook must never break a turn
                return None

        ctx.register_hook("pre_llm_call", _brief_hook)


def register(ctx) -> None:
    def get(key, default):
        try:
            value = ctx.get_config(key, default)
        except Exception:  # noqa: BLE001 - config must not break registration
            return default
        return default if value is None else value

    register_audio(ctx, get)
    register_comfy(ctx, get)
    _register_apply_surfaces(ctx, get)

    # One session hook for both domains: the audio intent (when enforce_model
    # is on) and the comfy-mcp filter share the apply, and the hook decides
    # inside which part runs.
    from . import comfy as _comfy
    filter_owned = bool(str(get("comfy_mcp_exclude", _comfy.DEFAULT_MCP_EXCLUDE) or "").strip())
    wants_audio = (_audio_enabled(get)
                   and _truthy(get("enforce_model", DEFAULT_ENFORCE_MODEL)))
    wants_comfy = _comfy_enabled(get) and filter_owned
    if wants_audio or wants_comfy:
        ctx.register_hook("on_session_start", lambda **_kw: _session_hook(get))
