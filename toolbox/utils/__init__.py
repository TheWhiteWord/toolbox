"""toolbox-utils: capabilities that complement Hermes without exposing tools.

Today that is llama-swap's audio: ``pocket_tts`` and ``qwen3_tts`` register as
TTS providers, ``qwen3_asr`` as a transcription provider. Nothing here adds an
agent tool — the agents keep using the built-in speech tools, and the surface
is Hermes's own ``tts.provider`` / ``stt.provider``.

That is why this is a separate category from ``toolbox/audio``: installing
audio tools and replacing the machine's voice are two different decisions, and
Hermes toggles plugins per profile.

Settings come from ``config_schema`` through ``ctx.get_config`` and are read
once here, then injected into the providers, so no module global is touched at
call time.

    base_url            llama-swap   ("" -> env SWAP_BASE_URL /
                                      SWAP_AUDIO_BASE_URL, then loopback)
    tts_model           what Hermes should speak through, once applied
    voice_<tts model>   that model's voice  ("" -> tts.<model>.voice, then the
                                      model's default: eve / bella)
    stt_model           what Hermes should transcribe through

``tts_model`` / ``stt_model`` are *intent*: they are written into Hermes' own
config by ``hermes utils`` / ``/utils``, and by ``on_session_start`` when
``enforce_model`` is on (the default). Nothing writes at load. The native
picker offers only a provider it can select, so once you switch away from a
swap model the plugin's providers stop being offered — which is why the
session-start re-assert exists at all.

A voice set here wins over ``tts.<model>.voice``; leaving it empty keeps
Hermes's own value authoritative, so the two never fight silently. The
transcription language is core-only (``stt.<model>.language``) because no
plugin setting duplicates it.
"""
from __future__ import annotations

import logging

from .swap import default_base

logger = logging.getLogger(__name__)

_SETTING_KEYS = ("tts_model", "stt_model")
_TRUTHY = {"1", "true", "yes", "on"}
# The plugin's settings own tts.provider / stt.provider, so drift is repaired at
# session start unless the user turns that off. Mirrored by the manifest
# default, which a test pins to this constant.
DEFAULT_ENFORCE_MODEL = True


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
    from .models import DEFAULT_STT_MODEL, DEFAULT_TTS_MODEL, TTS_MODELS, tts_voice_key

    defaults = {"tts_model": DEFAULT_TTS_MODEL, "stt_model": DEFAULT_STT_MODEL}
    defaults.update({tts_voice_key(m): "" for m in TTS_MODELS})
    return {key: str(get(key, value) or "").strip() for key, value in defaults.items()}


def _cli_setup(parser) -> None:
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would change and write nothing")


def _apply_once(get, dry: bool) -> tuple[list[str], bool]:
    """Run the apply and describe it. ``(lines, ok)`` — shared by both surfaces."""
    from . import apply

    moved, error = apply.run(_settings(get), dry_run=dry)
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
    lines, ok = _apply_once(get, bool(getattr(args, "dry_run", False)))
    print("\n".join(lines))
    return 0 if ok else 1


def _command(raw_args: str, get) -> str:
    """``/utils [--dry-run]``: the same apply, from inside a session.

    A settings change cannot trigger a write — Hermes fires no hook on it — so
    the action needs a surface you invoke. This is the one that needs no shell.
    """
    lines, _ok = _apply_once(get, "--dry-run" in str(raw_args or "").split())
    return "\n".join(line.strip() for line in lines)


def _session_hook(get) -> None:
    """``on_session_start``: put the models back when nothing else will.

    This is the only way the choice repairs itself, because Hermes fires no
    hook on a settings save. ``enforce_model`` turns it off for a user who
    wants Hermes' own config authoritative; hooks are fail-open, so this must
    not raise.
    """
    try:
        lines, _ok = _apply_once(get, dry=False)
    except Exception as exc:  # noqa: BLE001 - a hook must never break a session
        logger.debug("toolbox-utils: could not re-assert the model choice: %s", exc)
        return
    changed = [line.strip() for line in lines if line.strip().startswith("set ")]
    if changed:
        logger.info("toolbox-utils: re-asserted %s", "; ".join(changed))


def register(ctx) -> None:
    from . import providers
    from .models import DEFAULT_STT_MODEL, STT_MODELS, TTS_MODELS, tts_voice_key

    def get(key, default):
        try:
            value = ctx.get_config(key, default)
        except Exception:  # noqa: BLE001 - config must not break registration
            return default
        return default if value is None else value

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

    if _truthy(get("enforce_model", DEFAULT_ENFORCE_MODEL)):
        # On by default: these settings own tts.provider / stt.provider, and
        # nothing else runs when the native picker points them elsewhere.
        ctx.register_hook("on_session_start", lambda **_kw: _session_hook(get))

    ctx.register_command(
        "utils",
        handler=lambda raw_args: _command(raw_args, get),
        description=("Apply the toolbox-utils model choices to Hermes' own "
                     "config (--dry-run to preview)"),
        args_hint="[--dry-run]",
    )
    ctx.register_cli_command(
        name="utils",
        help="Write toolbox-utils' TTS/STT model choices into Hermes' own config",
        setup_fn=_cli_setup,
        handler_fn=lambda args: _cli_handler(args, get),
        description=(
            "Applies tts_model / stt_model / voice settings to tts.provider, "
            "stt.provider and tts.<model>.voice. Use it to reclaim the swap "
            "provider after the native picker switched away."
        ),
    )
