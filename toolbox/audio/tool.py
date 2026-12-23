"""``tts_audiobook`` + ``tts_read`` + ``voice_design_deliver`` agent tools:
schemas + handlers.

Settings come from the plugin's ``config_schema`` through ``ctx.get_config``;
the resolver is bound at registration (:func:`bind_config`), so ``register()``
stays the only place that touches Hermes. Unbound — unit tests, other
applications — the env-var fallback and the defaults below apply.

    base_url     llama-swap                (env SWAP_BASE_URL)
    output_dir   where saved audio lands   ("" -> ~/Music)
    voices_dir   clone_voice output folder   (qwen3_tts voices/)
    swap_config  llama-swap config clone_voice updates (capabilities.voices)
    timeout_s    clone_voice budget         (300s)
    voice        tts_audiobook default     (qwen3_tts clone)
    voice_read   tts_read default          (pocket_tts catalog)
    delivery_model  voice_design_deliver default (qwen3_tts_vd)

An unset voice falls back to the voice already configured for Hermes's own
speech (``tts.pocket_tts.voice`` / ``tts.qwen3_tts.voice``), then to the
constants below — one place to set a voice, not two.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .audiobook import (
    MAX_INPUT_CHARS,
    DEFAULT_MODEL,
    SpeechError,
    list_voices,
    read_file_text,
    safe_join,
    save_audio,
    slugify,
    speech,
    synthesize_audiobook,
    synthesize_voice_design,
)
from .clone_voice import (
    DEFAULT_SWAP_CONFIG,
    DEFAULT_VOICES_DIR,
    register_voice,
)
from . import voice_design
from .voice_design import (
    DEFAULT_DECISION_MODEL,
    DEFAULT_FIX_MODEL,
    DEFAULT_LLM_MODEL,
)

SWAP_BASE = os.environ.get("SWAP_BASE_URL", "http://127.0.0.1:8080")
DEFAULT_VOICE = "clara"
DEFAULT_VOICE_READ = "alba"


def default_output_dir() -> str:
    """Where audio lands when ``output_dir`` is not configured."""
    return str(Path.home() / "Music")


_CONFIG_GETTER = None
_CORE_GETTER = None


def bind_config(getter) -> None:
    """Bind a ``(key, default) -> value`` resolver at registration time."""
    global _CONFIG_GETTER
    _CONFIG_GETTER = getter


def bind_core_config(getter) -> None:
    """Bind a reader for core Hermes config paths (``tts.pocket_tts.voice``).

    Used only as a voice fallback, so a plugin setting always wins and an
    existing Hermes speech preference is honoured instead of silently
    replaced by our default.
    """
    global _CORE_GETTER
    _CORE_GETTER = getter

SCHEMA = {
    "name": "tts_audiobook",
    "description": (
        "High-quality audio file (WAV) from a long text — a story, chapter, or "
        "article worth an expressive read. Slower than tts_read. Returns "
        "output_path; deliver it as MEDIA:<path>."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "The text to speak. Provide exactly one of text or input_file.",
            },
            "input_file": {
                "type": "string",
                "description": "Text file to speak (.txt, .md, ...). Provide exactly one of text or input_file.",
            },
            "voice": {
                "type": "string",
                "description": "Named voice. Omit for the default.",
            },
            "title": {
                "type": "string",
                "description": "Filename hint for the saved file.",
            },
        },
        "required": [],
    },
}


SCHEMA_READ = {
    "name": "tts_read",
    "description": (
        "Audio file (WAV) of a text read aloud — for 'read this to me' jobs: "
        "an article, a document, in-chat text. Fast and light; prefer over "
        "tts_audiobook unless the piece deserves an expressive read. Returns "
        "output_path; deliver it as MEDIA:<path>."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "The text to read aloud. Provide exactly one of text or input_file.",
            },
            "input_file": {
                "type": "string",
                "description": "Text document to read aloud (.txt, .md, ...). Provide exactly one of text or input_file.",
            },
            "voice": {
                "type": "string",
                "description": "Named voice. Omit for the default.",
            },
            "title": {
                "type": "string",
                "description": "Filename hint for the saved file.",
            },
        },
        "required": [],
    },
}


SCHEMA_VOICE = {
    "name": "clone_voice",
    "description": (
        "Install a new cloned voice from a WAV reference clip so the audio "
        "tools can use it. Use when the user wants a new voice that sounds "
        "like a specific speaker; use tts_audiobook/tts_read to speak with "
        "an existing voice. Returns the installed paths."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "input_file": {
                "type": "string",
                "description": "Reference WAV clip for the voice (.wav).",
            },
            "name": {
                "type": "string",
                "description": "Voice id to create. Default: the filename stem, slugified.",
            },
            "target_dir": {
                "type": "string",
                "description": "Folder to write the voice into. Default: the qwen3_tts voices folder.",
            },
            "language": {
                "type": "string",
                "description": "Language code or label (e.g. en, English). Empty = auto-detect.",
            },
            "overwrite": {
                "type": "boolean",
                "description": "Replace an existing voice with the same name. Default false.",
            },
        },
        "required": ["input_file"],
    },
}


def check_fn() -> bool:
    """Always dispatchable: defaults exist; the handler reports swap-unreachable
    errors clearly instead of gating at startup."""
    return True


SCHEMA_VOICE_DESIGN = {
    "name": "voice_design",
    "description": (
        "Compose a voice-design workflow (description, ten-trait linguistic "
        "identity, and single-speaker script) for use as a cloning reference, "
        "optionally verify/refine it with kev, and return the workflow JSON "
        "plus the verification report. It does not synthesize audio or set up "
        "cloning."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "type": {
                "type": "string",
                "enum": ["quality", "with_context", "with_emotion", "both"],
                "description": "Creative type. Default: quality.",
            },
            "use_case": {
                "type": "string",
                "enum": ["conversational", "monologue", "reading"],
                "description": "Required when 'random' is set; otherwise default conversational.",
            },
            "length": {
                "type": "string",
                "enum": ["short", "medium", "long"],
                "description": "Target script length. Default: medium.",
            },
            "name": {"type": "string"},
            "gender": {"type": "string"},
            "age": {"type": "string"},
            "ethnicity": {"type": "string"},
            "character": {
                "type": "object",
                "description": (
                    "Optional canonical character block. If provided, its "
                    "values are authoritative and missing fields are filled; "
                    "top-level name/gender/age/ethnicity are mirrors."
                ),
                "properties": {
                    "name": {"type": "string"},
                    "gender": {"type": "string"},
                    "age": {"type": "string"},
                    "ethnicity": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "context": {"type": "string"},
            "emotion_instruction": {"type": "string"},
            "linguistic_instruction": {"type": "string"},
            "model": {
                "type": "string",
                "description": "Optional per-call LLM override.",
            },
            "seed": {"type": "integer"},
            "random": {
                "type": "string",
                "enum": [
                    "",
                    "random_full",
                    "random_quality",
                    "random_with_context",
                    "random_with_emotion",
                    "random_both",
                ],
                "description": (
                    "Random mode pins a type and leaves the creative attributes "
                    "to the generator; use_case is required (no default). "
                    "random_full/both pin the 'both' type."
                ),
            },
            "verify": {
                "type": "boolean",
                "description": (
                    "Override the plugin's verify_by_default setting for this "
                    "call. Omit to use the setting (default off)."
                ),
            },
        },
        "required": [],
    },
}


SCHEMA_VOICE_DESIGN_DELIVER = {
    "name": "voice_design_deliver",
    "description": (
        "Deliver a finished voice_design character card: synthesize the final "
        "script with Qwen3 TTS VoiceDesign using the description as the voice "
        "instruction, then write <name>.wav and <name>.json under the output "
        "folder. The JSON contains the name, final description, identity and "
        "script (no request). Returns both paths; deliver the audio as "
        "MEDIA:<path>."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "Character name; used for both filenames (slugified).",
            },
            "description": {
                "type": "object",
                "description": (
                    "Final description object from voice_design "
                    "(voice/text/context/emotion). Its 'text' is the "
                    "VoiceDesign instruction."
                ),
            },
            "identity": {
                "type": "object",
                "description": "Final ten-trait linguistic identity object.",
            },
            "script": {
                "type": "string",
                "description": "Final spoken script.",
            },
            "model": {
                "type": "string",
                "description": (
                    "Optional swap model override. Default: delivery_model "
                    "(qwen3_tts_vd)."
                ),
            },
            "output_dir": {
                "type": "string",
                "description": (
                    "Optional output folder. Default: plugin output_dir "
                    "(~/Music)."
                ),
            },
        },
        "required": ["name", "description", "identity", "script"],
    },
}


def _bool_setting(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _float_setting(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _voice_design_config() -> dict:
    """Resolved voice_design settings. Never raises; the handler reports real
    backend errors at call time."""
    def get(key, default):
        getter = _CONFIG_GETTER
        if getter is None:
            return default
        try:
            value = getter(key, default)
        except Exception:  # noqa: BLE001 - config must not raise at call time
            return default
        return default if value is None else value

    return {
        "base_url": str(get("base_url", SWAP_BASE)).rstrip("/"),
        "llm_model": str(get("llm_model", DEFAULT_LLM_MODEL)),
        "decision_model": str(get("decision_model", DEFAULT_DECISION_MODEL)),
        "fix_model": str(get("fix_model", DEFAULT_FIX_MODEL)),
        "llm_timeout_s": _int(get("llm_timeout_s", 180), 180),
        "verify_by_default": _bool_setting(get("verify_by_default", False), False),
        "pass_threshold": _float_setting(get("pass_threshold", 0.70), 0.70),
        "element_threshold": _float_setting(get("element_threshold", 0.50), 0.50),
        "max_fix_iterations": _int(get("max_fix_iterations", 2), 2),
        "include_identity_for_reading": _bool_setting(
            get("include_identity_for_reading", False), False),
    }


def _non_empty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _as_dict(value) -> dict | None:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _delivery_config() -> dict:
    """Resolved delivery settings. Never raises; the handler reports backend
    errors at call time."""
    def get(key, default):
        getter = _CONFIG_GETTER
        if getter is None:
            return default
        try:
            value = getter(key, default)
        except Exception:  # noqa: BLE001 - config must not raise at call time
            return default
        return default if value is None else value

    output_dir = str(get("output_dir", "") or "").strip()
    return {
        "base_url": str(get("base_url", SWAP_BASE)).rstrip("/"),
        "output_dir": (str(Path(output_dir).expanduser()) if output_dir
                       else default_output_dir()),
        "delivery_model": str(get("delivery_model", "qwen3_tts_vd")),
    }


def _strip_fences(content: str) -> str:
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1] if "\n" in text else text[3:]
        if text.endswith("```"):
            text = text[:-3]
    return text.strip()


def _llm_fn(base_url: str, timeout_s: int):
    def run(system, user, schema, max_tokens, temperature, model):
        try:
            content = voice_design.chat_completion(
                base_url, model, system, user, schema, max_tokens, temperature,
                timeout_s,
            )
        except voice_design.LlmError as exc:
            # The 35B is a reasoning model. On a step where thinking eats
            # the whole token budget, retry once with reasoning off; the
            # output is structured JSON and does not need the extra thinking.
            if getattr(exc, "code", None) != "output_truncated":
                raise
            content = voice_design.chat_completion(
                base_url, model, system, user, schema, max_tokens, temperature,
                timeout_s, reasoning_effort="none",
            )
        try:
            return json.loads(_strip_fences(content))
        except Exception as exc:  # noqa: BLE001
            raise voice_design.LlmError(
                f"LLM content was not JSON: {str(content)[:200]!r}"
            ) from exc
    return run


def _kev_fn(base_url: str, timeout_s: int):
    def run(state, questions, model):
        try:
            return voice_design.systemone(
                base_url, model, state, questions, timeout_s,
            )
        except voice_design.VoiceDesignError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise voice_design.KevUnavailable(str(exc)) from exc
    return run


def _fix_schema(target: str, type_: str) -> dict:
    desc_schema = voice_design.description_llm_schema(type_)
    if target == "description":
        return {
            "type": "object",
            "properties": {"description": desc_schema},
            "required": ["description"],
            "additionalProperties": False,
        }
    if target == "script":
        return {
            "type": "object",
            "properties": {"script": {"type": "string", "minLength": 1}},
            "required": ["script"],
            "additionalProperties": False,
        }
    return {
        "type": "object",
        "properties": {
            "description": desc_schema,
            "script": {"type": "string", "minLength": 1},
        },
        "required": ["description", "script"],
        "additionalProperties": False,
    }


def _fix_fn(base_url: str, model: str, timeout_s: int):
    def run(context):
        target = context.get("target") or "both"
        original = context.get("original") or {}
        req = original.get("request") or {}
        type_ = req.get("type", "quality")
        schema = _fix_schema(target, type_)
        fixer = voice_design.LLM_PROMPTS["fixer"]
        system = voice_design.render_prompt(fixer["system"])
        card = voice_design._fixer_card(original, target)
        user = voice_design.render_prompt(fixer["user"], {
            "TARGET": target,
            "FAILED": json.dumps(context.get("failed") or []),
            "FEEDBACK": json.dumps(context.get("feedback") or [], indent=2),
            "CHARACTER_CARD": json.dumps(card, indent=2),
        })
        content = voice_design.chat_completion(
            base_url, model, system, user, schema,
            context.get("max_tokens", 8000), context.get("temperature", 0.3),
            timeout_s, reasoning_effort="none",
        )
        try:
            return json.loads(_strip_fences(content))
        except Exception as exc:  # noqa: BLE001
            raise voice_design.LlmError(
                f"fixer returned non-JSON: {str(content)[:200]!r}"
            ) from exc
    return run


def handle_voice_design(args: dict, **kwargs) -> str:  # noqa: ARG001 - registry passes session kwargs
    """Compose/verify a voice reference; never raises raw."""
    try:
        cfg = _voice_design_config()
        request = {k: v for k, v in args.items() if k != "verify"}
        verify_override = args.get("verify")
        settings = {
            "llm_model": request.get("model") or cfg["llm_model"],
            "decision_model": cfg["decision_model"],
            "fix_model": cfg["fix_model"],
            "llm_timeout_s": cfg["llm_timeout_s"],
            "verify_by_default": (
                cfg["verify_by_default"]
                if verify_override is None
                else _bool_setting(verify_override, False)
            ),
            "pass_threshold": cfg["pass_threshold"],
            "element_threshold": cfg["element_threshold"],
            "max_fix_iterations": cfg["max_fix_iterations"],
            "include_identity_for_reading": cfg["include_identity_for_reading"],
        }
        result = voice_design.run_voice_design(
            request,
            settings,
            _llm_fn(cfg["base_url"], cfg["llm_timeout_s"]),
            _kev_fn(cfg["base_url"], cfg["llm_timeout_s"]),
            _fix_fn(cfg["base_url"], cfg["fix_model"], cfg["llm_timeout_s"]),
        )
        return json.dumps(result)
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({
            "status": "error",
            "code": "voice_design_error",
            "error": str(exc),
        })


def handle_voice_design_deliver(args: dict, **kwargs) -> str:  # noqa: ARG001
    """Write <name>.wav and <name>.json for a finished voice_design card.

    The audio is the final script synthesized with Qwen3 TTS VoiceDesign,
    using the description text as the voice instruction. The JSON card has
    no request; it carries the name, final description, identity and script.
    Never raises raw.
    """
    try:
        name = str(args.get("name") or "").strip()
        description = _as_dict(args.get("description"))
        identity = _as_dict(args.get("identity"))
        script = str(args.get("script") or "").strip()
        if not name:
            raise ValueError("provide 'name' (the character name)")
        if description is None or not _non_empty_str(description.get("text")):
            raise ValueError(
                "'description' must be an object with a non-empty 'text' "
                "(the VoiceDesign instruction)"
            )
        if identity is None or not any(_non_empty_str(v) for v in identity.values()):
            raise ValueError("'identity' must be a non-empty object of trait values")
        if not script:
            raise ValueError("provide 'script' (the final spoken text)")

        cfg = _delivery_config()
        model = str(args.get("model") or cfg["delivery_model"])
        output_dir = Path(str(args.get("output_dir") or cfg["output_dir"])).expanduser()
        stem = slugify(name)
        if not stem:
            raise ValueError("'name' must contain at least one letter or number")

        wav = synthesize_voice_design(
            cfg["base_url"], script, description["text"].strip(), model=model,
        )
        output_dir.mkdir(parents=True, exist_ok=True)
        audio_path = safe_join(output_dir, f"{stem}.wav")
        audio_path.write_bytes(wav)

        card = {
            "name": name,
            "description": description,
            "identity": identity,
            "script": script,
            "meta": {
                "format": "voice-design-character-card",
                "version": 1,
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "audio": f"{stem}.wav",
                "model": model,
                "chars": len(script),
                "bytes": len(wav),
            },
        }
        json_path = safe_join(output_dir, f"{stem}.json")
        json_path.write_text(
            json.dumps(card, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return json.dumps({
            "name": name,
            "audio_path": str(audio_path),
            "json_path": str(json_path),
            "model": model,
            "chars": len(script),
            "bytes": len(wav),
        })
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})


def _int(value, default: int) -> int:
    """Coerce a config value to int, falling back instead of raising."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _config() -> dict:
    """Resolved settings for one call. Never raises: a broken or absent config
    falls through to the env/defaults, and the handler reports real backend
    errors at call time."""
    def get(key, default):
        getter = _CONFIG_GETTER
        if getter is None:
            return default
        try:
            value = getter(key, default)
        except Exception:  # noqa: BLE001 - config must not raise at call time
            return default
        return default if value is None else value

    output_dir = str(get("output_dir", "") or "").strip()
    return {
        "base_url": str(get("base_url", SWAP_BASE)).rstrip("/"),
        "output_dir": (str(Path(output_dir).expanduser()) if output_dir
                       else default_output_dir()),
        "voice": _voice(get("voice", None), "qwen3_tts", DEFAULT_VOICE),
        "voice_read": _voice(get("voice_read", None), "pocket_tts",
                             DEFAULT_VOICE_READ),
        "voices_dir": str(Path(str(get("voices_dir", DEFAULT_VOICES_DIR)
                                     or DEFAULT_VOICES_DIR)).expanduser()),
        "swap_config": str(Path(str(get("swap_config", DEFAULT_SWAP_CONFIG)
                                     or DEFAULT_SWAP_CONFIG)).expanduser()),
        "timeout_s": _int(get("timeout_s", 300), 300),
    }


def _voice(configured, provider: str, fallback: str) -> str:
    """Precedence: this plugin's setting, then Hermes's own speech config
    (``tts.<provider>.voice``), then our constant."""
    value = str(configured or "").strip()
    if value:
        return value
    core = _CORE_GETTER
    if core is not None:
        try:
            inherited = str(core(f"tts.{provider}.voice", "") or "").strip()
        except Exception:  # noqa: BLE001 - a core read must not raise
            inherited = ""
        if inherited:
            return inherited
    return fallback


def read_input_text(args: dict) -> str:
    """Resolve text from ``text`` XOR ``input_file`` (exactly one)."""
    text = (args.get("text") or "").strip()
    input_file = (args.get("input_file") or "").strip()
    if text and input_file:
        raise ValueError("provide exactly one of 'text' or 'input_file', not both")
    if text:
        return text
    if input_file:
        return read_file_text(input_file)
    raise ValueError("provide either 'text' (in-chat) or 'input_file' (a file)")


def resolve_voice(base_url: str, voice: str | None,
                  model: str = DEFAULT_MODEL) -> str | None:
    """Validate a voice id against swap's live voice list; raise with the
    available ids on mismatch. ``default``/empty -> None."""
    v = (voice or "").strip().lower()
    if not v or v == "default":
        return None
    voices = list_voices(base_url, model)
    if v in [x.lower() for x in voices]:
        return v
    available = ", ".join(voices) or "default"
    raise ValueError(f"unknown voice '{voice}' for model {model}. "
                     f"Available voices: {available}")


def handle_read(args: dict, **kwargs) -> str:  # noqa: ARG001 - registry passes session kwargs
    """Fast CPU read: one swap call (pocket_tts chunks long text server-side),
    save to output dir. No GPU, never evicts the resident LLM."""
    try:
        text = read_input_text(args)
        if len(text) > MAX_INPUT_CHARS:
            raise ValueError(
                f"text too long: {len(text)} chars (max {MAX_INPUT_CHARS}). "
                "Split it into smaller pieces and call again."
            )
        cfg = _config()
        requested = args.get("voice")
        if not requested or str(requested).strip().lower() == "default":
            requested = cfg["voice_read"]
        voice_id = resolve_voice(cfg["base_url"], requested, model="pocket_tts")
        wav = speech(cfg["base_url"], text, model="pocket_tts", voice=voice_id)
        path = save_audio(Path(cfg["output_dir"]), voice_id or "default",
                          args.get("title"), wav)
        return json.dumps({
            "output_path": str(path),
            "voice": voice_id or "default",
            "chars": len(text),
            "bytes": len(wav),
        })
    except SpeechError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})


def handle_clone_voice(args: dict, **kwargs) -> str:  # noqa: ARG001 - registry passes session kwargs
    """Transcribe, align, and install one voice; never raises raw."""
    if not (args.get("input_file") or "").strip():
        return json.dumps({"error": "provide 'input_file' (a WAV reference clip)"})
    try:
        cfg = _config()
        result = register_voice(
            input_path=args["input_file"],
            name=args.get("name"),
            target_dir=args.get("target_dir"),
            language=args.get("language") or "",
            overwrite=bool(args.get("overwrite", False)),
            base_url=cfg["base_url"],
            voices_dir=cfg["voices_dir"],
            swap_config=cfg["swap_config"],
            budget_seconds=cfg["timeout_s"],
        )
        return json.dumps(result)
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})


def handle(args: dict, **kwargs) -> str:  # noqa: ARG001 - registry passes session kwargs
    try:
        text = read_input_text(args)
        if len(text) > MAX_INPUT_CHARS:
            raise ValueError(
                f"text too long: {len(text)} chars (max {MAX_INPUT_CHARS}). "
                "Split it into smaller pieces and call again."
            )
        cfg = _config()
        requested = args.get("voice")
        if not requested or str(requested).strip().lower() == "default":
            requested = cfg["voice"]
        voice_id = resolve_voice(cfg["base_url"], requested)
        wav = synthesize_audiobook(cfg["base_url"], text, voice=voice_id)
        path = save_audio(Path(cfg["output_dir"]), voice_id or "default",
                          args.get("title"), wav)
        return json.dumps({
            "output_path": str(path),
            "voice": voice_id or "default",
            "chars": len(text),
            "bytes": len(wav),
        })
    except SpeechError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})
