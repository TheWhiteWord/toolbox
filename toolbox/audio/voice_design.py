"""voice_design: description -> linguistic identity -> script -> verification.

Hermes-free, stdlib only. The plugin layer supplies HTTP-backed callables
(``llm_fn``/``kev_fn``/``fix_fn``); tests inject fakes. All prompts and
schemas are derived from the temporary specs in ``toolbox/audio/task/`` and
the rules files in ``docs/``.

Flow:
1. normalize/validate the request (no LLM on input errors);
2. description (one sentence, 25-50 words, type-gated);
3. linguistic identity (ten traits, optional summary; skipped for reading
   unless explicitly included);
4. script (single speaker, length/emotion-depth cell, reading = bundled
   Hemingway passage);
5. verification (auto A1-A5/R1, then optional kev_4b D1-D7/N, then an
   optional fixer loop). Verification is OFF by default; when enabled and
   kev is unavailable the run raises ``verification_unavailable`` instead
   of degrading.
"""
from __future__ import annotations

import copy
import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Any

# ── constants / defaults ────────────────────────────────────────────────

DEFAULT_LLM_MODEL = "qwen-35B-A3B"
DEFAULT_DECISION_MODEL = "kev_4b"
DEFAULT_FIX_MODEL = "qwen-35B-A3B"
DEFAULT_LLM_TIMEOUT_S = 180
DEFAULT_PASS_THRESHOLD = 0.70
DEFAULT_ELEMENT_THRESHOLD = 0.50
DEFAULT_MAX_FIX_ITERATIONS = 2
KEV_STATE_MAX_CHARS = 60000

TYPES = ("quality", "with_context", "with_emotion", "both")
USE_CASES = ("conversational", "monologue", "reading")
LENGTHS = ("short", "medium", "long")
RANDOM_MODES = {
    "random_full": "quality",
    "random_quality": "quality",
    "random_with_context": "with_context",
    "random_with_emotion": "with_emotion",
    "random_both": "both",
}

LENGTH_TARGETS = {"short": 38, "medium": 225, "long": 450}
LENGTH_RANGES = {"short": (30, 50), "medium": (190, 270), "long": (390, 540)}

VOICE_REQUIRED = (
    "gender", "age", "pitch", "timbre", "resonance", "texture",
    "pace", "rhythm", "intonation", "articulation",
)
VOICE_OPTIONAL = ("name", "ethnicity")
IDENTITY_TRAITS = (
    "vocabulary", "formality", "directness", "expressiveness", "fluency",
    "sentence_habits", "verbal_habits", "humour", "communication_style",
    "social_adaptation",
)
READING_WORD_TARGET = 216

VAGUE_TERMS = {
    "nice", "good", "pleasant", "pleasant-sounding", "attractive",
    "beautiful", "lovely", "charming", "engaging", "appealing",
    "excellent", "amazing", "great", " wonderful",
}
PLACEHOLDERS = {"", "unknown", "n/a", "na", "tbd", "none", "same as description"}
BARE_LABELS = {"complex", "nice", "dynamic", "interesting", "good", "bad", "strong", "weak"}
ACOUSTIC_TERMS = {
    "pitch", "timbre", "resonance", "texture", "pace", "rhythm",
    "intonation", "articulation", "register", "breathy", "raspy",
    "gravelly", "nasal", "chest-forward", "vocal",
}
SCRIPT_META_RE = re.compile(
    r"\b(?:AI[- ]generated|TTS|this\s+description|the\s+description|"
    r"stage\s+direction|prompt|voice\s+design)\b", re.I,
)
FIRST_PERSON_RE = re.compile(r"\b(?:I|my|me|mine)\b", re.I)


def has_label(text: str) -> bool:
    """True when a script contains a label/cue that should not be spoken:
    bracketed cues, markdown headings/bold, a JSON script key, or a
    speaker/format label at a line start."""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            return True
        if stripped.startswith("#"):
            return True
        if "**" in stripped:
            return True
        if re.match(r'^"script"\s*:', stripped, re.I):
            return True
        if re.match(r'^(?:stage(?:\s+direction)?|delivery|emotion|context|voice)\s*:',
                    stripped, re.I):
            return True
    return False


SPEAKER_LABEL_RE = re.compile(
    r"^\s*[A-Z][A-Za-z'’-]{1,40}\s*:\s*\S"
)
DIALOGUE_LABEL_RE = re.compile(r'^\s*["“][^"”]{0,200}["”]\s*:')
STAGE_PAREN_RE = re.compile(
    r"\((?:sighs?|laughs?|coughs?|smiles?|looks?|continues?|interrupts?|"
    r"whispers?|shouts?|quietly|loudly)\b", re.I,
)


# ── errors ─────────────────────────────────────────────────────────────

class VoiceDesignError(Exception):
    code = "voice_design_error"

    def __init__(self, message: str, *, issues=None, diagnostics=None,
                 code: str | None = None):
        super().__init__(message)
        self.message = message
        self.issues = issues or []
        self.diagnostics = diagnostics or {}
        if code is not None:
            self.code = code


class InputError(VoiceDesignError):
    code = "invalid_request"


class LlmError(VoiceDesignError):
    code = "llm_error"


class ValidationFailed(VoiceDesignError):
    code = "validation_failed"


class KevUnavailable(VoiceDesignError):
    code = "verification_unavailable"


class KevMalformed(VoiceDesignError):
    code = "verification_decision_malformed"


class KevStateTooLarge(VoiceDesignError):
    code = "verification_state_too_large"


class ScopeViolation(VoiceDesignError):
    code = "scope_violation"


# ── small text helpers ─────────────────────────────────────────────────

def _non_empty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _word_count(text: str) -> int:
    return len(str(text).split())


def _one_sentence(text: str) -> bool:
    t = str(text).strip()
    if not t or "\n" in t:
        return False
    matches = list(re.finditer(r"[.!?](?=\s|$)", t))
    if len(matches) != 1:
        return False
    if matches[0].end() != len(t):
        return False
    if re.search(r"[.!?](?!\s|$)", t):
        return False
    return True


def _in_range(count: int, length: str) -> bool:
    lo, hi = LENGTH_RANGES.get(length, (0, 10**9))
    return lo <= count <= hi


def _has_vague(text: str) -> bool:
    words = set(re.findall(r"[a-z][a-z-]*", str(text).lower()))
    return bool(words & VAGUE_TERMS)


def _has_script_meta(text: str) -> bool:
    return bool(SCRIPT_META_RE.search(str(text)))


def _has_first_person(text: str) -> bool:
    return bool(FIRST_PERSON_RE.search(str(text)))


def _is_placeholder(value: str) -> bool:
    return str(value).strip().lower() in PLACEHOLDERS


def _is_bare_label(value: str) -> bool:
    return str(value).strip().lower() in BARE_LABELS


def _has_acoustic(text: str) -> bool:
    words = set(re.findall(r"[a-z][a-z-]*", str(text).lower()))
    return bool(words & ACOUSTIC_TERMS)


def _emotion_is_progression(instruction: str) -> bool:
    t = str(instruction or "").lower()
    if re.search(r"->|→|then|moving from|starts? .* and ends?|from .* to |progression", t):
        return True
    # two or more emotion-ish words plus a transition cue
    return False


def _emotion_list(description: dict) -> list[str]:
    emo = (description or {}).get("emotion")
    if isinstance(emo, list):
        return [str(e) for e in emo if _non_empty_str(e)]
    return [str(emo)] if _non_empty_str(emo) else []


def _is_multi_emotion(description: dict) -> bool:
    return len(_emotion_list(description)) > 1


def _strip_fences(text: str) -> str:
    t = str(text).strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    return t.strip()


def _loads_json(text: str) -> dict:
    try:
        value = json.loads(_strip_fences(text))
    except Exception as exc:  # noqa: BLE001
        raise LlmError(f"LLM returned non-JSON content: {exc}") from exc
    if not isinstance(value, dict):
        raise LlmError("LLM returned a non-object JSON value")
    return value


# ── request normalization ───────────────────────────────────────────────

def _looks_non_english(*texts: str) -> bool:
    sample = " ".join(str(t) for t in texts if t)
    return bool(
        re.search(r"[\u3040-\u30FF\uAC00-\uD7AF\u4E00-\u9FFF\u0400-\u04FF"
                  r"\u0600-\u06FF\u0590-\u05FF\u0370-\u03FF\u0E00-\u0E7F]",
                  sample)
    )


def normalize_request(raw: dict) -> dict:
    """Validate/normalize a voice_design request. Raises InputError."""
    if not isinstance(raw, dict):
        raise InputError("request must be a JSON object")
    req = dict(raw)
    random_mode = req.get("random")
    explicit_type = req.get("type")
    if random_mode:
        if random_mode not in RANDOM_MODES:
            raise InputError(f"unknown random mode: {random_mode!r}")
        if explicit_type not in (None, "", "quality"):
            raise InputError("'random' and a non-default 'type' are mutually exclusive")
        req["type"] = RANDOM_MODES[random_mode]
        if not _non_empty_str(req.get("use_case")):
            raise InputError(
                "random modes require an explicit use_case "
                "(conversational, monologue, or reading)"
            )
    else:
        req["type"] = explicit_type or "quality"
        req.setdefault("use_case", "conversational")

    if req["type"] not in TYPES:
        raise InputError(f"type must be one of {', '.join(TYPES)}")
    if req["use_case"] not in USE_CASES:
        raise InputError(f"use_case must be one of {', '.join(USE_CASES)}")
    if req.get("length") not in (None, *LENGTHS):
        raise InputError(f"length must be one of {', '.join(LENGTHS)}")
    req["length"] = req.get("length") or "medium"

    if req["type"] in ("with_emotion", "both"):
        instruction = req.get("emotion_instruction")
        if not _non_empty_str(instruction):
            raise InputError("with_emotion/both require emotion_instruction")
        if str(instruction).strip().lower() in {
            "some emotion", "emotion", "emotions", "an emotion",
        }:
            raise InputError("emotion_instruction must name an emotion or a progression")
    if not random_mode and req["use_case"] != "reading":
        constraints = [
            req.get("name"), req.get("gender"), req.get("age"),
            req.get("ethnicity"), req.get("context"),
            req.get("emotion_instruction"),
        ]
        if not any(_non_empty_str(c) for c in constraints):
            raise InputError(
                "provide at least one constraint (name, gender, age, ethnicity, "
                "context, or emotion_instruction), or use a random mode"
            )
    if _looks_non_english(
        req.get("context"), req.get("emotion_instruction"),
        req.get("linguistic_instruction"),
    ):
        raise InputError("this iteration is English-only")
    return req


# ── schemas ────────────────────────────────────────────────────────────

def _emotion_schema():
    return {
        "anyOf": [
            {"type": "string", "minLength": 1},
            {
                "type": "array",
                "items": {"type": "string", "minLength": 1},
                "minItems": 1,
                "maxItems": 3,
            },
        ]
    }


def description_llm_schema(type_: str) -> dict:
    voice_props = {key: {"type": "string", "minLength": 1} for key in VOICE_REQUIRED}
    voice_props["name"] = {"type": "string"}
    voice_props["ethnicity"] = {"type": "string"}
    schema = {
        "type": "object",
        "properties": {
            "voice": {
                "type": "object",
                "properties": voice_props,
                "required": list(VOICE_REQUIRED),
                "additionalProperties": False,
            },
            "text": {"type": "string", "minLength": 1},
        },
        "required": ["voice", "text"],
        "additionalProperties": False,
    }
    if type_ in ("with_context", "both"):
        schema["properties"]["context"] = {"type": "string", "minLength": 1}
        schema["required"].append("context")
    if type_ in ("with_emotion", "both"):
        schema["properties"]["emotion"] = _emotion_schema()
        schema["required"].append("emotion")
    return schema


def description_fragment_schema(type_: str) -> dict:
    """Schema for the revised description fragment (fixer output)."""
    return description_llm_schema(type_)


def identity_llm_schema() -> dict:
    props = {trait: {"type": "string", "minLength": 1} for trait in IDENTITY_TRAITS}
    props["summary"] = {"type": "string", "minLength": 1, "maxLength": 400}
    return {
        "type": "object",
        "properties": props,
        "required": list(IDENTITY_TRAITS),
        "additionalProperties": False,
    }


def script_llm_schema() -> dict:
    return {
        "type": "object",
        "properties": {"script": {"type": "string", "minLength": 1}},
        "required": ["script"],
        "additionalProperties": False,
    }


# ── description step ───────────────────────────────────────────────────

_DESC_EXAMPLES = {
    "quality": (
        "A warm, low-registered American woman in her early thirties with a "
        "soft, faint rasp, a measured pace, gentle rise-fall intonation and "
        "relaxed but crisp articulation."
    ),
    "with_context": (
        "A measured, mid-low-pitched woman in her late forties with a dry, "
        "grainy texture and a brisk, deliberate delivery, a veteran trial "
        "attorney thinking aloud after a tough ruling."
    ),
    "with_emotion": (
        "A young, slightly nasal voice with a light breathy texture, a quick "
        "conversational pace and animated intonation, holding a single note "
        "of wry amusement that tightens at the ends of sentences."
    ),
    "both": (
        "A warm, gravel-throated man in his fifties with a slow, heavy cadence "
        "and restrained intonation, a dockworker unwinding after a long shift, "
        "moving from weary resignation to cautious hope as he talks."
    ),
}


def _description_system(type_: str) -> str:
    gates = {
        "quality": "No context or emotion keys. Voice/identity only.",
        "with_context": "Include a non-empty context. No emotion key.",
        "with_emotion": "Include a non-empty emotion (string or 1-3 list). "
        "No context key.",
        "both": "Include a non-empty context and an emotion (string or 1-3 "
        "list).",
    }[type_]
    return f"""You write a one-sentence voice description for Qwen3 TTS VoiceDesign.

Output JSON only, matching this schema:
{json.dumps(description_llm_schema(type_), ensure_ascii=False, indent=2)}

Who (name/gender/age/ethnicity if provided) -> Sound (pitch, timbre,
resonance, texture) -> Delivery (pace, rhythm, intonation, articulation) ->
Feeling (emotion, static or ordered progression) -> Context (role/setting).
{gates}

Rules:
- One sentence, 25-50 words. No field labels, bullets, line breaks, or
  "Voice: ... / Pace: ..." formatting.
- Use concrete acoustic words: deep, raspy, measured, dry, grainy, warm,
  breathy, brisk, syncopated. Avoid vague evaluators: nice, good, pleasant,
  beautiful, engaging as standalone terms.
- No script, no first-person narration, no quoted speech, no stage
  directions, no meta-text about the description/AI/TTS.
- Fill gaps consistently with the constraints. Do not change type,
  use_case, length, or pins. Do not add a second emotion/context.
- Emotion: a string is static; a list is a progression in order (max 3).
  A single emotion stays single unless the instruction describes a
  progression. A list of 2-3 is only for a progression.
- Context is a role/setting, not a script or a first-person line.
- Return only JSON matching the schema. If a repair message is supplied,
  fix only the listed issues and preserve all other fields/locked values."""


def _description_user(req: dict, schema: dict, previous: dict | None = None,
                     issues: list[dict] | None = None) -> str:
    lines = [
        "Request:",
        json.dumps({k: v for k, v in req.items() if k not in ("model", "seed")},
                   ensure_ascii=False, indent=2),
        "",
        "Return only the JSON object: {voice, text" +
        (", context" if req["type"] in ("with_context", "both") else "") +
        (", emotion" if req["type"] in ("with_emotion", "both") else "") + "}.",
        "",
        "Examples by type:",
    ]
    for key in ("quality", "with_context", "with_emotion", "both"):
        lines.append(f"- {key}: {_DESC_EXAMPLES[key]}")
    lines += ["", "Fill any gaps consistently and assemble one sentence, 25-50 words."]
    if previous is not None:
        lines += ["", "Previous output:", json.dumps(previous, ensure_ascii=False, indent=2)]
        lines += ["", "Failed checks:"]
        lines.extend(f"- {i.get('check')}: observed={i.get('observed')} "
                     f"expected={i.get('expected')}" for i in (issues or []))
        lines += ["", "Fix only those issues; preserve all other fields and "
                     "locked values. Return only JSON matching the schema."]
    return "\n".join(lines)


def _description_issues(obj: Any, req: dict) -> list[dict]:
    issues: list[dict] = []
    if not isinstance(obj, dict):
        return [{"check": "json_object", "observed": type(obj).__name__,
                 "expected": "object"}]
    allowed = {"voice", "text", "context", "emotion"}
    extra = set(obj) - allowed
    if extra:
        issues.append({"check": "extra_keys", "observed": sorted(extra),
                       "expected": "voice/text/context/emotion only"})
    voice = obj.get("voice")
    if not isinstance(voice, dict):
        issues.append({"check": "voice_object", "observed": type(voice).__name__,
                       "expected": "object"})
        return issues
    for key in VOICE_REQUIRED:
        if not _non_empty_str(voice.get(key)):
            issues.append({"check": f"voice.{key}", "observed": "missing/empty",
                           "expected": "non-empty string"})
    for key in VOICE_OPTIONAL:
        if key in voice and voice[key] is not None and not isinstance(voice[key], str):
            issues.append({"check": f"voice.{key}", "observed": type(voice[key]).__name__,
                           "expected": "string or omitted"})
    extra_voice = set(voice) - set(VOICE_REQUIRED) - set(VOICE_OPTIONAL)
    if extra_voice:
        issues.append({"check": "voice.extra_keys", "observed": sorted(extra_voice),
                       "expected": "no extra voice keys"})

    text = obj.get("text")
    if not _non_empty_str(text):
        issues.append({"check": "text", "observed": "missing/empty",
                       "expected": "non-empty one-sentence string"})
    else:
        if "\n" in text:
            issues.append({"check": "text.one_sentence", "observed": "newline",
                           "expected": "single paragraph"})
        if not _one_sentence(text):
            issues.append({"check": "text.one_sentence", "observed": text[:120],
                           "expected": "one sentence ending in .!?"})
        count = _word_count(text)
        if not 25 <= count <= 50:
            issues.append({"check": "text.words", "observed": count,
                           "expected": "25-50"})
        if _has_vague(text):
            issues.append({"check": "text.vague", "observed": "vague term",
                           "expected": "concrete acoustic language"})
        if _has_script_meta(text):
            issues.append({"check": "text.meta", "observed": "meta/script term",
                           "expected": "no meta/script text"})
        if _has_first_person(text):
            issues.append({"check": "text.first_person", "observed": "first person",
                           "expected": "third-person description"})

    ctx = obj.get("context")
    emo = obj.get("emotion")
    if req["type"] in ("with_context", "both"):
        if not _non_empty_str(ctx):
            issues.append({"check": "context", "observed": "missing/empty",
                           "expected": "non-empty context"})
    elif ctx not in (None, ""):
        issues.append({"check": "context.gated", "observed": "present",
                       "expected": "absent for this type"})

    if req["type"] in ("with_emotion", "both"):
        progression = _emotion_is_progression(req.get("emotion_instruction", ""))
        if isinstance(emo, list):
            if len(emo) > 3:
                issues.append({"check": "emotion.form", "observed": len(emo),
                               "expected": "1-3 emotions"})
            if len(emo) == 1:
                pass  # normalized later
            elif not progression:
                issues.append({"check": "emotion.form",
                               "observed": "list without progression",
                               "expected": "string for a single emotion"})
        elif isinstance(emo, str):
            if progression:
                issues.append({"check": "emotion.form",
                               "observed": "string for a progression",
                               "expected": "list in temporal order"})
        else:
            issues.append({"check": "emotion", "observed": "missing/invalid",
                           "expected": "non-empty string or 1-3 list"})
    elif emo not in (None, ""):
        issues.append({"check": "emotion.gated", "observed": "present",
                       "expected": "absent for this type"})
    return issues


def _description_fragment(obj: dict, req: dict) -> dict:
    voice = obj["voice"]
    ctx = obj.get("context")
    emo = obj.get("emotion")
    if isinstance(emo, list) and len(emo) == 1:
        emo = emo[0]
    if not _non_empty_str(ctx):
        ctx = None
    if not _non_empty_str(emo):
        emo = None
    return {"voice": voice, "context": ctx, "emotion": emo, "text": obj["text"]}


def _call_llm(llm_fn, system: str, user: str, schema: dict, max_tokens: int,
              temperature: float, model: str) -> dict:
    try:
        out = llm_fn(system, user, schema, max_tokens, temperature, model)
    except VoiceDesignError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise LlmError(f"LLM call failed: {exc}") from exc
    if not isinstance(out, dict):
        raise LlmError("LLM callable returned a non-object")
    return out


def compose_description(req: dict, llm_fn, model: str, timeout_s: int = DEFAULT_LLM_TIMEOUT_S,
                       max_tokens: int = 3000, temperature: float = 0.5) -> dict:
    """Run the description step (initial + one repair). Returns fragment/meta."""
    schema = description_llm_schema(req["type"])
    system = _description_system(req["type"])
    user = _description_user(req, schema)
    attempts = 0
    obj: dict | None = None
    issues: list[dict] = []
    while True:
        attempts += 1
        obj = _call_llm(llm_fn, system, user, schema, max_tokens, temperature, model)
        issues = _description_issues(obj, req)
        if not issues:
            break
        if attempts >= 2:
            raise ValidationFailed(
                "description validation failed after one repair",
                issues=issues, diagnostics={"output": obj, "attempts": attempts},
            )
        user = _description_user(req, schema, previous=obj, issues=issues)
    return {
        "description": _description_fragment(obj, req),
        "meta": {"model": model, "attempts": attempts, "mode": "llm",
                 "schema_version": "1"},
    }


# ── linguistic identity step ───────────────────────────────────────────

_IDENTITY_EXAMPLES = """{
  "vocabulary": "plain everyday words and verbs, occasional Latinate terms, no jargon",
  "formality": "casual but not slangy; contractions common",
  "directness": "blunt but softened with qualifiers",
  "expressiveness": "understated; feeling shows through content, not adjective stacking",
  "fluency": "fluent with occasional self-correction and a pause to find a word",
  "sentence_habits": "mix of short statements and longer, meandering sentences; occasional fragment",
  "verbal_habits": "occasional 'well' or 'I mean'; rhetorical questions now and then",
  "humour": "dry, occasional, never clownish",
  "communication_style": "analytical-narrative: explains by example and comparison",
  "social_adaptation": "more direct with peers, more measured with authority",
  "summary": "A dry, understated conversational analyst who speaks plainly, occasionally wryly, and adjusts directness to the listener."
}"""


def _identity_system() -> str:
    return f"""You write the linguistic identity (ten traits) for a TTS voice script.

Output JSON only, matching this schema:
{json.dumps(identity_llm_schema(), ensure_ascii=False, indent=2)}

Traits:
- vocabulary: word choice, complexity, preferred expressions
- formality: formal/neutral/casual/colloquial
- directness: blunt/diplomatic/evasive/explanatory
- expressiveness: restrained/animated/understated/emphatic
- fluency: measured/fluent/hesitant/self-correcting
- sentence_habits: short/elaborate/fragmented/meandering
- verbal_habits: fillers, recurring expressions, rhetorical questions
- humour: dry/sarcastic/playful/dark/absent
- communication_style: analytical/narrative/emotional/pragmatic
- social_adaptation: how speech changes with the listener
- summary: optional one sentence, <=30 words

Rules:
- Each value is a short behavioral phrase (roughly 8-30 words), not a
  paragraph and not a bare label ("complex", "nice", "dynamic").
- One dominant communication style/humour register; secondary traits
  support it. Do not mix all styles 50/50.
- Be consistent with the description (who/context/emotion) and the
  type/use_case/length. Do not encode script content or acoustic terms
  (pitch/timbre/resonance/texture/pace/rhythm/intonation/articulation);
  those belong to the description.
- No script, no first-person narration, no quoted speech, no stage
  directions. Do not modify the description.
- Fill every trait. No placeholders ("unknown", "n/a", "same as description").
- Return only JSON matching the schema. If a repair message is supplied,
  fix only the listed issues."""


def _identity_user(description: dict, req: dict, schema: dict,
                   linguistic_instruction: str | None = None,
                   previous: dict | None = None,
                   issues: list[dict] | None = None) -> str:
    lines = [
        "Description fragment:",
        json.dumps(description, ensure_ascii=False, indent=2),
        "",
        "Request:",
        json.dumps({k: v for k, v in req.items() if k not in ("model", "seed")},
                   ensure_ascii=False, indent=2),
    ]
    if linguistic_instruction:
        lines += ["", f"Linguistic instruction (constraint, not a script):",
                  linguistic_instruction]
    lines += ["", "Return all ten traits + optional summary, consistent with "
                 "the description and constraints. Do not rewrite the description.",
              "", "Example:", _IDENTITY_EXAMPLES]
    if previous is not None:
        lines += ["", "Previous output:", json.dumps(previous, ensure_ascii=False, indent=2)]
        lines += ["", "Failed checks:"]
        lines.extend(f"- {i.get('check')}: observed={i.get('observed')} "
                     f"expected={i.get('expected')}" for i in (issues or []))
        lines += ["", "Fix only those issues; preserve the other traits and "
                     "the description. Return only JSON matching the schema."]
    return "\n".join(lines)


def _identity_issues(obj: Any, description: dict, req: dict) -> list[dict]:
    issues: list[dict] = []
    if not isinstance(obj, dict):
        return [{"check": "json_object", "observed": type(obj).__name__,
                 "expected": "object"}]
    allowed = set(IDENTITY_TRAITS) | {"summary"}
    extra = set(obj) - allowed
    if extra:
        issues.append({"check": "extra_keys", "observed": sorted(extra),
                       "expected": "ten traits + optional summary"})
    for trait in IDENTITY_TRAITS:
        value = obj.get(trait)
        if not _non_empty_str(value):
            issues.append({"check": f"trait.{trait}", "observed": "missing/empty",
                           "expected": "non-empty behavioral phrase"})
            continue
        if _is_placeholder(value):
            issues.append({"check": f"trait.{trait}.placeholder",
                           "observed": value, "expected": "a real behavioral phrase"})
        if _is_bare_label(value):
            issues.append({"check": f"trait.{trait}.bare", "observed": value,
                           "expected": "concrete/behavioral wording"})
        if _has_script_meta(value) or _has_first_person(value):
            issues.append({"check": f"trait.{trait}.script_meta",
                           "observed": "script/meta/first-person",
                           "expected": "language-use description only"})
        if _has_acoustic(value):
            issues.append({"check": f"trait.{trait}.acoustic",
                           "observed": "acoustic term",
                           "expected": "no acoustic terms (description owns them)"})
    summary = obj.get("summary")
    if summary is not None:
        if not _non_empty_str(summary):
            issues.append({"check": "summary", "observed": "empty",
                           "expected": "non-empty or omitted"})
        elif _word_count(summary) > 30:
            issues.append({"check": "summary.length", "observed": _word_count(summary),
                           "expected": "<=30 words"})
        elif _has_script_meta(summary):
            issues.append({"check": "summary.meta", "observed": "meta/script",
                           "expected": "no meta/script"})
    return issues


def compose_identity(description: dict, req: dict, llm_fn,
                    model: str, timeout_s: int = DEFAULT_LLM_TIMEOUT_S,
                    max_tokens: int = 3000, temperature: float = 0.5,
                    linguistic_instruction: str | None = None,
                    allow_reading: bool = False) -> dict:
    """Run the identity step. For reading, returns skipped unless allow_reading."""
    if req["use_case"] == "reading" and not allow_reading:
        return {"skipped": True, "reason": "reading_skipped",
                "meta": {"mode": "skipped", "schema_version": "1"}}
    schema = identity_llm_schema()
    system = _identity_system()
    user = _identity_user(description, req, schema, linguistic_instruction)
    attempts = 0
    obj: dict | None = None
    issues: list[dict] = []
    while True:
        attempts += 1
        obj = _call_llm(llm_fn, system, user, schema, max_tokens, temperature, model)
        issues = _identity_issues(obj, description, req)
        if not issues:
            break
        if attempts >= 2:
            raise ValidationFailed(
                "linguistic identity validation failed after one repair",
                issues=issues, diagnostics={"output": obj, "attempts": attempts},
            )
        user = _identity_user(description, req, schema, linguistic_instruction,
                              previous=obj, issues=issues)
    return {
        "identity": obj,
        "description": description,
        "meta": {"model": model, "attempts": attempts, "mode": "llm",
                 "schema_version": "1", "used_by_script": True},
    }


# ── script step ─────────────────────────────────────────────────────────

_SCRIPT_SYSTEM_TEMPLATE = """You write a single-speaker spoken script for one TTS voice.

Output JSON only: {{"script": "<plain spoken text>"}}.

Type: {type_} | Use case: {use_case} | Length: {length}
Emotion-depth cell: {depth_cell}

Type rules:
{type_rules}

Use-case rules:
{use_case_rules}

Common craft rules:
- Write for the ear, not the eye. Spoken language; vary sentence length,
  structure, and completeness. Use contractions/colloquialisms where the
  character fits.
- Occasional repetitions, reformulations, self-corrections, fragments are
  fine; do not make every sentence equally polished. Use fillers/hesitations
  selectively and purposefully, never as decoration.
- Embody, do not state, context/emotion/traits. BAD: "I am a ballet dancer."
  GOOD: "Music just moves something in me, I can't describe it." BAD:
  "I am sad." GOOD: "I don't know. I just feel the world is working against
  me at the moment." Incidental use of a context/emotion word in natural
  content is allowed; the direct declaration is not.
- Single speaker only. No other voices, no dialogue turns, no stage
  directions, no labels, no meta-text. Conversational addresses an implied
  listener, not a second character.
- Natural beginning/end: start in motion; no forced greeting/purpose
  statement/summary/moral/memorable line. End on a completed thought, quiet
  observation, unresolved idea, or "said enough".
- No labels/stage directions/markdown/JSON. Plain text, paragraphs allowed.
- Match the length/depth cell. Do not pad with filler; add substantive
  content or trim.
- Do not rewrite the description/identity. Return only {{"script": "..."}}.
  If a repair message is supplied, fix only the listed issues."""


def _depth_cell(req: dict, description: dict) -> str:
    multiple = _is_multi_emotion(description)
    return f"{req['length']}/{'multiple' if multiple else 'single'}"


def _type_rules(req: dict, description: dict) -> str:
    typ = req["type"]
    if typ == "quality":
        return ("No mandated context/emotion. Write a coherent single-speaker "
                "script for the use case/length, consistent with the voice and "
                "identity. Any emotional arc is incidental, not a labeled progression.")
    if typ == "with_context":
        return ("Embody the context without stating it. Use details, imagery, "
                "action, sensory cues, or references that imply the role/setting. "
                "Do not name or explain it. Include natural quality variation "
                "(sound/delivery) through content, punctuation, and rhythm.")
    if typ == "with_emotion":
        return ("Express the requested emotion(s) and/or progression through "
                "content, coherent with the character traits (age/sex). The "
                "voice instruction supplies the emotion context; the script "
                "supplies expressive content. Never state the emotion directly. "
                "For multiple emotions, cover each in order with motivated "
                "transitions; for one, explore its range/subtle variances.")
    # both
    return ("Embody the context and express/progress the emotion(s) through "
            "content that is highly relevant to the context. Cover each emotion "
            "in order with motivated transitions; make the emotions arise from "
            "the context, not generic statements. Never state either directly.")


def _use_case_rules(use_case: str) -> str:
    if use_case == "conversational":
        return _read_doc("human_speech_rules.md", "") + "\n\n" + _read_doc("tecnhiques.md", "")
    if use_case == "monologue":
        return _read_doc("monologue_rules.md", "") + "\n\n" + _read_doc("tecnhiques.md", "")
    return "reading uses the bundled passage; no generation."


def _read_doc(name: str, fallback: str = "") -> str:
    path = Path(__file__).resolve().parent / "docs" / name
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return fallback


def _script_user(description: dict, identity: dict | None, req: dict,
                 schema: dict, linguistic_instruction: str | None = None,
                 previous: dict | None = None,
                 issues: list[dict] | None = None) -> str:
    lines = [
        "Description fragment:",
        json.dumps(description, ensure_ascii=False, indent=2),
        "",
        "Identity:",
        json.dumps(identity or {}, ensure_ascii=False, indent=2),
        "",
        "Request:",
        json.dumps({k: v for k, v in req.items() if k not in ("model", "seed")},
                   ensure_ascii=False, indent=2),
    ]
    if linguistic_instruction:
        lines += ["", f"Linguistic instruction (constraint):", linguistic_instruction]
    lines += [
        "",
        "Write only the spoken script. Single speaker, first-person voice, "
        "no labels/stage directions. Embody, do not state, the "
        "context/emotion/traits. Match the length/depth cell. Return only "
        '{"script": "..."}.',
        "",
        "BAD/GOOD:",
        '- Context BAD: "I am a ballet dancer." GOOD: "Music just moves '
        'something in me, I can\'t describe it. It\'s a part of my life."',
        '- Emotion BAD: "I am sad." GOOD: "I don\'t know. I just feel the '
        'world is working against me at the moment."',
        "",
        "Return only JSON matching the schema.",
    ]
    if previous is not None:
        lines += ["", "Previous output:", json.dumps(previous, ensure_ascii=False, indent=2)]
        lines += ["", "Failed checks:"]
        lines.extend(f"- {i.get('check')}: observed={i.get('observed')} "
                     f"expected={i.get('expected')}" for i in (issues or []))
        lines += ["", "Fix only those issues; preserve the length/depth/type/"
                     "use_case and single-speaker/no-labels rules. Return only JSON."]
    return "\n".join(lines)


def _script_issues(script: str, req: dict, description: dict) -> list[dict]:
    issues: list[dict] = []
    if not _non_empty_str(script):
        return [{"check": "script", "observed": "missing/empty",
                 "expected": "non-empty plain text"}]
    count = _word_count(script)
    if not _in_range(count, req["length"]):
        issues.append({"check": "script.length", "observed": count,
                       "expected": f"{LENGTH_RANGES[req['length']][0]}-"
                                   f"{LENGTH_RANGES[req['length']][1]} words"})
    if has_label(script):
        issues.append({"check": "script.labels", "observed": "label/markdown/JSON",
                       "expected": "plain spoken text only"})
    if STAGE_PAREN_RE.search(script):
        issues.append({"check": "script.stage_direction",
                       "observed": "parenthetical stage direction",
                       "expected": "no stage directions"})
    if SPEAKER_LABEL_RE.search(script, re.M) or DIALOGUE_LABEL_RE.search(script, re.M):
        issues.append({"check": "script.single_speaker",
                       "observed": "speaker label/dialogue turn",
                       "expected": "single speaker"})
    for pattern, label in _forbidden_patterns(script, description):
        issues.append({"check": "script.exposure", "observed": pattern,
                       "expected": f"no direct {label} statement"})
    return issues


def _forbidden_patterns(script: str, description: dict) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    ctx = (description or {}).get("context")
    if _non_empty_str(ctx):
        m = re.search(r"\b(?:a|an)\s+([a-z][a-z-]+)", str(ctx), re.I)
        if m:
            noun = re.escape(m.group(1))
            if re.search(rf"\bI\s+am\s+(?:a\s+)?{noun}\b", script, re.I):
                found.append((f"I am a {m.group(1)}", "context"))
    emo = (description or {}).get("emotion")
    emotions = _emotion_list(description)
    for item in emotions:
        words = re.findall(r"[a-z][a-z-]+", item.lower())[:3]
        if not words:
            continue
        phrase = r"\s+".join(re.escape(w) for w in words)
        if re.search(rf"\bI\s+am\s+(?:so\s+)?{phrase}\b", script, re.I):
            found.append((f"I am {item}", "emotion"))
        if re.search(rf"\bI\s+feel\s+{phrase}\b", script, re.I):
            found.append((f"I feel {item}", "emotion"))
    # unique
    seen = set()
    out = []
    for item, label in found:
        if item not in seen:
            seen.add(item)
            out.append((item, label))
    return out


def compose_script(description: dict, identity: dict | None, req: dict, llm_fn,
                   reading_text: str, model: str,
                   timeout_s: int = DEFAULT_LLM_TIMEOUT_S,
                   max_tokens: int = 3000, temperature: float = 0.6,
                   linguistic_instruction: str | None = None) -> dict:
    """Run the script step. For reading, return the bundled passage."""
    if req["use_case"] == "reading":
        text = str(reading_text or "").strip()
        if not text:
            raise InputError("reading_text is empty; the bundled Hemingway passage is required")
        return {
            "script": text,
            "meta": {
                "model": model,
                "attempts": 0,
                "mode": "bundled",
                "schema_version": "1",
                "word_count": _word_count(text),
                "estimated_seconds": round(_word_count(text) / 2.5, 1),
                "length": req["length"],
                "length_target_words": LENGTH_TARGETS[req["length"]],
                "depth_cell": "n/a",
                "generated": False,
                "prompt": "",
            },
        }
    schema = script_llm_schema()
    system = _SCRIPT_SYSTEM_TEMPLATE.format(
        type_=req["type"],
        use_case=req["use_case"],
        length=req["length"],
        depth_cell=_depth_cell(req, description),
        type_rules=_type_rules(req, description),
        use_case_rules=_use_case_rules(req["use_case"]),
    )
    user = _script_user(description, identity, req, schema, linguistic_instruction)
    attempts = 0
    obj: dict | None = None
    issues: list[dict] = []
    while True:
        attempts += 1
        obj = _call_llm(llm_fn, system, user, schema, max_tokens, temperature, model)
        if not isinstance(obj, dict) or not _non_empty_str(obj.get("script")):
            issues = [{"check": "script_schema", "observed": "missing/non-string script",
                       "expected": '{"script": "non-empty string"}'}]
        else:
            issues = _script_issues(obj["script"], req, description)
        if not issues:
            break
        if attempts >= 2:
            raise ValidationFailed(
                "script validation failed after one repair",
                issues=issues, diagnostics={"output": obj, "attempts": attempts},
            )
        user = _script_user(description, identity, req, schema,
                            linguistic_instruction, previous=obj, issues=issues)
    text = obj["script"]
    return {
        "script": text,
        "meta": {
            "model": model,
            "attempts": attempts,
            "mode": "llm",
            "schema_version": "1",
            "word_count": _word_count(text),
            "estimated_seconds": round(_word_count(text) / 2.5, 1),
            "length": req["length"],
            "length_target_words": LENGTH_TARGETS[req["length"]],
            "depth_cell": _depth_cell(req, description),
            "generated": True,
            "prompt": system + "\n\n" + user,
        },
    }


# ── verification: decision question specs ──────────────────────────────

def _spec(id_, category, question, elements, set_phrase, target,
          fixable=True, default_elements=None):
    return {
        "id": id_,
        "category": category,
        "question": question,
        "elements": elements,
        "default_elements": default_elements or elements,
        "set_phrase": set_phrase,
        "target": target,
        "fixable": fixable,
    }


def _decision_specs() -> list[dict]:
    specs = [
        _spec(
            "D1a", "description_instruction",
            "Does the description include every element instructed by the request "
            "(speaker gender/age/ethnicity/name, context, emotion(s), and the "
            "use_case/length implications) without omitting a required one?",
            ["name", "gender", "age", "ethnicity", "context", "emotion(s)",
             "use_case/length implications"],
            "The description does not include the instructed <element>.",
            "description",
        ),
        _spec(
            "D1b", "description_instruction",
            "Does the description avoid adding a conflicting element (e.g., a "
            "different age/gender, a contradicting context, a contradictory "
            "emotion progression)?",
            ["age", "gender", "ethnicity", "context", "emotion(s)",
             "use_case/length"],
            "The description adds a conflicting <element> that does not match "
            "the instructions.",
            "description",
        ),
        _spec(
            "D1c", "description_instruction",
            "For emotion types, does the description represent a single emotion "
            "as static and a list as a progression in the stated order?",
            ["emotion order", "static vs progression"],
            "The description does not present the emotion(s) as a progression "
            "in the stated order.",
            "description",
        ),
        _spec(
            "D2a", "script_description_shared",
            "Is the script coherent with the character traits in the "
            "description/identity (age, sex, voice/identity, communication "
            "style)?",
            ["traits/coherence", "age/sex", "voice/identity", "communication style"],
            "The script is not coherent with the character traits in the "
            "description/identity.",
            "script",
        ),
        _spec(
            "D2b", "script_description_shared",
            "Do quality variations (sound and delivery) happen naturally in "
            "the script, rather than uniformly or mechanically?",
            ["quality variation", "monotony", "mechanical delivery", "pacing"],
            "The script does not vary sound and delivery naturally; it reads "
            "too uniformly or mechanically.",
            "script",
        ),
        _spec(
            "D2c", "script_description_shared",
            "Are character traits expressed in the content naturally rather "
            "than exposed/declared directly?",
            ["exposure", "declaration", "telling vs showing"],
            "The script states character traits directly instead of expressing "
            "them in the content.",
            "script",
        ),
        _spec(
            "D3a", "script_description_context",
            "Is the context embodied in the content (inferable from details, "
            "action, imagery) rather than stated or explained?",
            ["context", "exposition", "telling"],
            "The context is not embodied in the content; it is stated or "
            "explained rather than inferred.",
            "script",
        ),
        _spec(
            "D3b", "script_description_context",
            "Does the script avoid direct statements that identify the "
            "character's role/context (e.g., \"I am a ballet dancer\")?",
            ["direct statement", "context name", "exposition"],
            "The script directly identifies the character's context/role "
            "(e.g., \"I am a ...\") instead of showing it.",
            "script",
        ),
        _spec(
            "D4a", "script_description_emotion",
            "Is each requested emotion present/expressible in the content, in "
            "the stated order/progression?",
            ["each emotion", "order", "static vs progression"],
            "The script does not express the requested emotion(s) in the "
            "stated order/progression.",
            "script",
        ),
        _spec(
            "D4b", "script_description_emotion",
            "Are the emotions expressed in the content naturally rather than "
            "stated/declared (e.g., \"I am sad\")?",
            ["exposure", "declaration", "telling vs showing"],
            "The script states the emotion directly instead of expressing it "
            "in the content.",
            "script",
        ),
        _spec(
            "D4c", "script_description_emotion",
            "Does the script provide the range/depth required by the length x "
            "emotion-count cell (short/medium/long x single/multiple)?",
            ["per-emotion depth", "overall depth", "length/depth balance"],
            "The script does not provide enough range/depth for <emotion(s)> "
            "at <length>; the depth is too shallow or too uneven for this "
            "length.",
            "script",
        ),
        _spec(
            "D4d", "script_description_emotion",
            "For multiple emotions, are the transitions smooth, motivated, and "
            "non-abrupt?",
            ["transitions", "abrupt shifts", "motivation"],
            "The transitions between emotions are abrupt, unclear, or not "
            "motivated by the content.",
            "script",
        ),
        _spec(
            "D5a", "script_description_both",
            "Does the context motivate/illuminate the emotions and their "
            "transitions, making them highly relevant to the context?",
            ["context-emotion relevance", "motivation", "transitions"],
            "The emotions and transitions are not sufficiently motivated by "
            "or relevant to the context.",
            "script",
        ),
        _spec(
            "D5b", "script_description_both",
            "Does the script portray the emotions through content tied to the "
            "context, rather than generic emotion statements?",
            ["portrayal", "generic emotion", "context relevance"],
            "The script uses generic emotion statements instead of portraying "
            "the emotions through context-relevant content.",
            "script",
        ),
        _spec(
            "D6a", "use_case",
            "Does the script read as natural conversational speech addressed "
            "to an implied listener, not a two-person dialogue or an essay?",
            ["use_case", "address", "dialogue", "structure"],
            "The script does not match the conversational use case; it reads "
            "as a dialogue, essay, or formal speech.",
            "script",
        ),
        _spec(
            "D6b", "use_case",
            "Does the script read as a monologue with organic thought "
            "progression, not an essay or scripted speech?",
            ["use_case", "thought progression", "structure"],
            "The script does not match the monologue use case; it reads as an "
            "essay, scripted speech, or lacks organic thought progression.",
            "script",
        ),
    ]

    naturalness = [
        ("N1", "Does this sound like a particular person speaking, rather than "
              "generic AI-generated dialogue?",
         ["personhood", "generic AI register"],
         "The script sounds like generic AI-generated dialogue rather than a "
         "particular person."),
        ("N2", "Is the vocabulary and sentence construction consistent with "
              "the character's personality?",
         ["vocabulary", "sentence construction", "personality consistency"],
         "The vocabulary and sentence construction are not consistent with "
         "the character's personality."),
        ("N3", "Does the speech have natural variation in sentence length, "
              "rhythm, structure, and expressiveness?",
         ["sentence length", "rhythm", "structure", "expressiveness"],
         "The script lacks natural variation in sentence length, rhythm, "
         "structure, and expressiveness."),
        ("N4", "Are hesitations, fillers, repetitions, and digressions natural "
              "and purposeful rather than mechanically inserted?",
         ["hesitations", "fillers", "repetitions", "digressions",
          "mechanical insertion"],
         "Hesitations, fillers, repetitions, or digressions feel mechanically "
         "inserted rather than natural."),
        ("N5", "Does the speech feel spoken rather than written?",
         ["spoken vs written", "polish", "eloquence"],
         "The script feels written rather than spoken."),
        ("N6", "Are there passages that sound unnecessarily polished, "
              "theatrical, explanatory, or artificially eloquent?",
         ["polish", "theatricality", "explanation", "eloquence"],
         "The script contains unnecessarily polished, theatrical, "
         "explanatory, or artificially eloquent passages."),
        ("N7", "Does the emotional delivery evolve naturally instead of "
              "remaining uniform?",
         ["emotional evolution", "uniformity"],
         "The emotional delivery is uniform instead of evolving naturally."),
        ("N8", "Are the opening and ending organic rather than formulaic?",
         ["opening", "closing", "formulaic framing"],
         "The opening or ending is formulaic rather than organic."),
        ("N9", "Would a real person with this particular personality plausibly "
              "express themselves this way?",
         ["plausibility", "personality fit"],
         "A real person with this personality would not plausibly express "
         "themselves this way."),
    ]
    for id_, question, elements, phrase in naturalness:
        specs.append(_spec(id_, "naturalness", question, elements, phrase, "script"))
    return specs


DECISION_SPECS = _decision_specs()


def _applies(spec: dict, payload: dict) -> bool:
    req = payload.get("request") or {}
    desc = payload.get("description") or {}
    use_case = req.get("use_case", "conversational")
    type_ = req.get("type", "quality")
    non_reading = use_case != "reading"
    sid = spec["id"]
    if sid in ("D1a", "D1b"):
        return True
    if sid == "D1c":
        return type_ in ("with_emotion", "both")
    if sid in ("D2a", "D2b", "D2c"):
        return non_reading
    if sid in ("D3a", "D3b"):
        return type_ in ("with_context", "both")
    if sid in ("D4a", "D4b", "D4c"):
        return type_ in ("with_emotion", "both")
    if sid == "D4d":
        return type_ in ("with_emotion", "both") and _is_multi_emotion(desc)
    if sid in ("D5a", "D5b"):
        return type_ == "both"
    if sid == "D6a":
        return use_case == "conversational"
    if sid == "D6b":
        return use_case == "monologue"
    if sid.startswith("N"):
        return use_case in ("conversational", "monologue")
    return False


def _element_qid(check_id: str, element: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", element.lower()).strip("_")
    return f"{check_id}__{slug}"


def build_decision_questions(payload: dict) -> tuple[list[dict], dict]:
    specs = [s for s in DECISION_SPECS if _applies(s, payload)]
    questions: dict[str, dict] = {}
    for spec in specs:
        questions[spec["id"]] = {"type": "noul", "instructions": spec["question"]}
        target_word = "description" if spec["target"] == "description" else "script"
        for element in spec["elements"]:
            questions[_element_qid(spec["id"], element)] = {
                "type": "noul",
                "instructions": f"Is {element} an issue in this {target_word}?",
            }
    return specs, questions


def _kev_state(payload: dict) -> dict:
    return {
        "request": payload.get("request") or {},
        "description": payload.get("description") or {},
        "identity": payload.get("identity") or {},
        "script": payload.get("script") or "",
        "rubric_version": "1",
    }


def _as_probability(answer: Any, qid: str) -> float:
    if not isinstance(answer, dict):
        raise KevMalformed(f"answer for {qid} is not an object")
    value = answer.get("noul")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise KevMalformed(f"answer for {qid} has no numeric 'noul'")
    p = float(value)
    if not 0.0 <= p <= 1.0:
        raise KevMalformed(f"answer for {qid} is outside [0, 1]: {p}")
    return p


def _set_phrase(spec: dict, payload: dict, issue_elements: list[dict]) -> str:
    phrase = spec["set_phrase"]
    sid = spec["id"]
    if sid == "N3" and issue_elements:
        selected = [str(e.get("element")) for e in issue_elements if e.get("element")]
        if selected:
            return "The script lacks natural variation in " + ", ".join(selected) + "."
    if sid == "D4c":
        emotions = _emotion_list(payload.get("description") or {})
        emo_text = ", ".join(emotions) if emotions else "the requested emotions"
        length = (payload.get("request") or {}).get("length", "medium")
        return (f"The script does not provide enough range/depth for {emo_text} "
                f"at {length}; the depth is too shallow or too uneven for this length.")
    if sid in ("D1a", "D1b") and issue_elements:
        first = issue_elements[0].get("element")
        if first:
            return phrase.replace("<element>", first)
    return phrase


def _run_decision_checks(payload: dict, answers: dict,
                        settings: dict) -> list[dict]:
    checks: list[dict] = []
    for spec in DECISION_SPECS:
        if not _applies(spec, payload):
            checks.append({
                "id": spec["id"],
                "category": spec["category"],
                "applies": False,
                "method": "decision",
                "question": spec["question"],
                "decider": None,
                "p_yes": None,
                "threshold": settings["pass_threshold"],
                "issue_elements": [],
                "set_phrase": "",
                "passed": None,
                "reason": "not applicable to this request/type/use_case",
                "target": spec["target"],
                "fixable": spec["fixable"],
            })
            continue
        if spec["id"] not in answers:
            raise KevMalformed(f"missing kev answer for {spec['id']}")
        p = _as_probability(answers[spec["id"]], spec["id"])
        passed = p >= settings["pass_threshold"]
        issue_elements: list[dict] = []
        if not passed:
            for element in spec["elements"]:
                qid = _element_qid(spec["id"], element)
                if qid not in answers:
                    raise KevMalformed(f"missing kev answer for {qid}")
                ep = _as_probability(answers[qid], qid)
                if ep >= settings["element_threshold"]:
                    issue_elements.append({"element": element, "p_yes": round(ep, 3)})
            if not issue_elements:
                issue_elements = [{"element": el, "p_yes": None}
                                  for el in spec["default_elements"]]
        checks.append({
            "id": spec["id"],
            "category": spec["category"],
            "applies": True,
            "method": "decision",
            "question": spec["question"],
            "decider": "yes" if passed else "no",
            "p_yes": round(p, 3),
            "threshold": settings["pass_threshold"],
            "issue_elements": issue_elements,
            "set_phrase": _set_phrase(spec, payload, issue_elements),
            "passed": passed,
            "target": spec["target"],
            "fixable": spec["fixable"],
        })
    return checks


# ── verification: auto checks ──────────────────────────────────────────

def _auto_check(id_, category, title, question, passed, issues=None,
                warnings=None, target=None, fixable=False, details=None) -> dict:
    return {
        "id": id_,
        "category": category,
        "title": title,
        "applies": True,
        "method": "auto",
        "question": question,
        "passed": bool(passed),
        "issues": issues or [],
        "warnings": warnings or [],
        "target": target,
        "fixable": bool(fixable),
        "set_phrase": _auto_phrase(id_, issues or []),
        "details": details or {},
    }


def _skipped_check(id_, category, title, question, reason) -> dict:
    return {
        "id": id_,
        "category": category,
        "title": title,
        "applies": False,
        "method": "auto",
        "question": question,
        "passed": None,
        "issues": [],
        "warnings": [],
        "target": None,
        "fixable": False,
        "set_phrase": "",
        "reason": reason,
        "details": {},
    }


def _auto_phrase(check_id: str, issues: list[dict]) -> str:
    checks = {i.get("check") for i in issues}
    if check_id == "A1":
        return "The request/inputs are invalid: <details>. Fix the input and retry."
    if check_id == "A2":
        return ("The description is not a single 25–50-word sentence that "
                "matches the type/locked fields; fix the structure/content "
                "without changing locked fields.")
    if check_id == "A3":
        return ("The script length is outside the target range for <length>; "
                "adjust the content, not by padding.")
    if check_id == "A4":
        if "script.single_speaker" in checks:
            return ("The script includes multiple speakers/dialogue turns; "
                    "make it single-speaker.")
        return ("The script contains labels/stage directions/markdown/JSON or "
                "a direct context/emotion statement; remove it and express "
                "the content naturally.")
    if check_id in ("A5", "R1"):
        if "reading_passage" in checks:
            return ("The bundled reading passage is missing or empty; bundle "
                    "it or set the configured path.")
        if check_id == "R1":
            return ("The fixed reading passage is 216 words (medium); the "
                    "requested length differs. The passage is fixed, so the "
                    "mismatch is informational.")
        return "The locked fields/inputs conflict; fix the input before verification."
    return "Verification failed."


def _a1_issues(payload: dict) -> list[dict]:
    req = payload.get("request") or {}
    issues: list[dict] = []
    if req.get("type") not in TYPES:
        issues.append({"check": "request.type", "observed": req.get("type"),
                       "expected": f"one of {TYPES}"})
    if req.get("use_case") not in USE_CASES:
        issues.append({"check": "request.use_case", "observed": req.get("use_case"),
                       "expected": f"one of {USE_CASES}"})
    if req.get("length") not in LENGTHS:
        issues.append({"check": "request.length", "observed": req.get("length"),
                       "expected": f"one of {LENGTHS}"})
    desc = payload.get("description")
    if (not isinstance(desc, dict) or not isinstance(desc.get("voice"), dict)
            or not _non_empty_str(desc.get("text"))):
        issues.append({"check": "description", "observed": "missing/invalid",
                       "expected": "description fragment with voice/text"})
    if not _non_empty_str(payload.get("script")):
        issues.append({"check": "script", "observed": "missing/empty",
                       "expected": "non-empty script"})
    if req.get("use_case") != "reading":
        ident = payload.get("identity")
        if (not isinstance(ident, dict)
                or any(not _non_empty_str(ident.get(t)) for t in IDENTITY_TRAITS)):
            issues.append({"check": "identity", "observed": "missing/incomplete",
                           "expected": "ten non-empty traits"})
    return issues


def _a3_issues(payload: dict) -> list[dict]:
    req = payload.get("request") or {}
    script = payload.get("script") or ""
    count = _word_count(script)
    lo, hi = LENGTH_RANGES.get(req.get("length", "medium"), (0, 10**9))
    if not lo <= count <= hi:
        return [{"check": "script.length", "observed": count,
                 "expected": f"{lo}-{hi} words"}]
    return []


def _a4_issues(payload: dict) -> list[dict]:
    req = payload.get("request") or {}
    desc = payload.get("description") or {}
    return _script_issues(payload.get("script") or "", req, desc)


def _a5_issues(payload: dict, reading_text: str) -> tuple[list[dict], list[str]]:
    req = payload.get("request") or {}
    issues: list[dict] = []
    warnings: list[str] = []
    if req.get("use_case") == "reading":
        text = payload.get("script") or ""
        if not _non_empty_str(text):
            issues.append({"check": "reading_passage", "observed": "missing/empty",
                           "expected": "bundled Hemingway passage"})
        else:
            count = _word_count(text)
            if count != READING_WORD_TARGET:
                warnings.append(
                    f"reading passage is {count} words (expected {READING_WORD_TARGET})"
                )
    else:
        for key in ("description", "identity", "script"):
            if key not in payload:
                issues.append({"check": key, "observed": "missing",
                               "expected": "present in the workflow"})
    return issues, warnings


def _r1_issues(payload: dict) -> tuple[list[dict], list[str]]:
    req = payload.get("request") or {}
    if req.get("use_case") != "reading":
        return [{"check": "reading_use_case", "observed": req.get("use_case"),
                 "expected": "reading"}], []
    text = payload.get("script") or ""
    if not _non_empty_str(text):
        return [{"check": "reading_passage", "observed": "missing/empty",
                 "expected": "bundled Hemingway passage"}], []
    warnings: list[str] = []
    count = _word_count(text)
    if count != READING_WORD_TARGET:
        warnings.append(
            f"reading passage is {count} words (expected {READING_WORD_TARGET})"
        )
    return [], warnings


def build_auto_checks(payload: dict, reading_text: str) -> list[dict]:
    req = payload.get("request") or {}
    desc = payload.get("description") or {}
    is_reading = req.get("use_case") == "reading"
    checks: list[dict] = []

    issues = _a1_issues(payload)
    checks.append(_auto_check(
        "A1", "input_state", "Input/schema/locked fields",
        "Are the request and workflow inputs valid and complete?",
        not issues, issues, target=None, fixable=False,
        details={"issues": issues},
    ))

    desc_issues = _description_issues(desc, req) if isinstance(desc, dict) else [
        {"check": "description", "observed": "missing/invalid",
         "expected": "description fragment with voice/text"}
    ]
    checks.append(_auto_check(
        "A2", "description_structure", "Description structure",
        "Is the description a valid one-sentence 25–50-word type-gated fragment?",
        not desc_issues, desc_issues, target="description", fixable=True,
        details={"issues": desc_issues},
    ))

    if is_reading:
        checks.append(_skipped_check(
            "A3", "script_length", "Script length",
            "Is the script within the length range?",
            "reading uses the bundled passage; R1 covers it",
        ))
    else:
        issues = _a3_issues(payload)
        checks.append(_auto_check(
            "A3", "script_length", "Script length",
            "Is the script within the requested length range?",
            not issues, issues, target="script", fixable=True,
            details={"word_count": _word_count(payload.get("script") or ""),
                     "range": list(LENGTH_RANGES.get(req.get("length", "medium"), (0, 0)))},
        ))

    if is_reading:
        checks.append(_skipped_check(
            "A4", "script_structure", "Script structure",
            "Is the script plain, single-speaker, and free of labels/BAD patterns?",
            "reading uses the fixed narration passage; no generation checks",
        ))
    else:
        issues = _a4_issues(payload)
        checks.append(_auto_check(
            "A4", "script_structure", "Script structure",
            "Is the script plain, single-speaker, and free of labels/BAD patterns?",
            not issues, issues, target="script", fixable=True,
            details={"issues": issues},
        ))

    a5_issues, a5_warnings = _a5_issues(payload, reading_text)
    checks.append(_auto_check(
        "A5", "input_state", "Input/state integrity",
        "Are the inputs/state complete and consistent?",
        not a5_issues, a5_issues, warnings=a5_warnings,
        target=None, fixable=False,
    ))

    if is_reading:
        r1_issues, r1_warnings = _r1_issues(payload)
        checks.append(_auto_check(
            "R1", "reading_lightweight", "Reading passage",
            "Is the bundled reading passage present and non-empty?",
            not r1_issues, r1_issues, warnings=r1_warnings,
            target=None, fixable=False,
            details={"word_count": _word_count(payload.get("script") or ""),
                     "expected_words": READING_WORD_TARGET},
        ))
    else:
        checks.append(_skipped_check(
            "R1", "reading_lightweight", "Reading passage",
            "Is the bundled reading passage present and non-empty?",
            "not a reading request",
        ))

    return checks


def _verify_once(payload: dict, settings: dict, kev_fn, reading_text: str):
    auto = build_auto_checks(payload, reading_text)
    non_fixable = [c for c in auto if c["passed"] is False and not c.get("fixable")]
    if non_fixable:
        return auto, non_fixable
    state = _kev_state(payload)
    _specs, questions = build_decision_questions(payload)
    blob = json.dumps({"state": state, "questions": questions},
                      ensure_ascii=False)
    if len(blob) > KEV_STATE_MAX_CHARS:
        raise KevStateTooLarge(
            f"verification state/question set is {len(blob)} chars, over the "
            f"{KEV_STATE_MAX_CHARS}-char budget for kev's {settings.get('kev_context_chars', 16384) * 4}-char estimate; "
            "compact the state or disable verification"
        )
    answers = kev_fn(state, questions, settings["decision_model"])
    decision = _run_decision_checks(payload, answers, settings)
    checks = auto + decision
    failures = [c for c in checks if c["passed"] is False]
    return checks, failures


def _target_for(failures: list[dict]) -> str | None:
    ids = {c["id"] for c in failures}
    description_ids = {"D1a", "D1b", "D1c", "A2"}
    script_ids = {
        "A3", "A4",
        "D2a", "D2b", "D2c", "D3a", "D3b", "D4a", "D4b", "D4c", "D4d",
        "D5a", "D5b", "D6a", "D6b",
        *(f"N{i}" for i in range(1, 10)),
    }
    desc = bool(ids & description_ids)
    script = bool(ids & script_ids)
    if desc and script:
        return "both"
    if desc:
        return "description"
    if script:
        return "script"
    return None


def _apply_revision(payload: dict, revision: Any, target: str | None):
    if not isinstance(revision, dict):
        return payload, "fixer returned a non-object JSON value"
    original = payload
    req = original.get("request") or {}
    if "request" in revision and revision["request"] != req:
        return payload, "the fixer changed the locked request"
    desc = revision.get("description")
    script = revision.get("script")
    ident = revision.get("identity")
    if ident is not None and ident != original.get("identity"):
        return payload, "the fixer changed the linguistic identity (not a fix target)"
    if target == "description":
        if not isinstance(desc, dict):
            return payload, "description-only revision is missing description"
        if "script" in revision and revision["script"] != original.get("script"):
            return payload, "description-only revision changed the script"
        if "identity" in revision and ident != original.get("identity"):
            return payload, "description-only revision changed the identity"
        new = copy.deepcopy(original)
        new["description"] = desc
        return new, None
    if target == "script":
        if not _non_empty_str(script):
            return payload, "script-only revision is missing script"
        if "description" in revision and desc != original.get("description"):
            return payload, "script-only revision changed the description"
        if "identity" in revision and ident != original.get("identity"):
            return payload, "script-only revision changed the identity"
        new = copy.deepcopy(original)
        new["script"] = script
        return new, None
    # both (or a missing target: accept only a complete revision)
    if not isinstance(desc, dict) or not _non_empty_str(script):
        return payload, "revision is missing description/script for a both-target fix"
    new = copy.deepcopy(original)
    new["description"] = desc
    new["script"] = script
    return new, None


def _verification_report(payload: dict, checks: list[dict],
                         failures: list[dict], settings: dict,
                         iterations: int, converged: bool) -> dict:
    failed_ids = [c["id"] for c in failures]
    feedback: list[str] = []
    seen: set[str] = set()
    for check in failures:
        phrase = check.get("set_phrase") or "Verification failed."
        if phrase not in seen:
            seen.add(phrase)
            feedback.append(phrase)
    summary = ("All applicable checks passed."
               if not failures else
               f"{len(failures)} check(s) failed: " + ", ".join(failed_ids))
    return {
        "status": "pass" if not failures else "fail",
        "mode": "decision",
        "checks": checks,
        "failed": failed_ids,
        "feedback": feedback,
        "summary": summary,
        "payload": payload,
        "meta": {
            "enabled": True,
            "decision_model": settings["decision_model"],
            "fix_model": settings["fix_model"],
            "pass_threshold": settings["pass_threshold"],
            "element_threshold": settings["element_threshold"],
            "max_fix_iterations": settings["max_fix_iterations"],
            "iterations": iterations,
            "converged": converged,
        },
    }


def run_verification(payload: dict, settings: dict, kev_fn, fix_fn,
                    reading_text: str) -> dict:
    """Verify (and optionally refine) a workflow JSON. Returns a report with
    the final payload under 'payload'."""
    if not settings.get("enabled"):
        return {
            "status": "skipped",
            "mode": "skipped",
            "checks": [],
            "failed": [],
            "feedback": [],
            "summary": "Verification is disabled by default.",
            "reason": "off_by_default",
            "payload": payload,
            "meta": {"enabled": False, "iterations": 0, "converged": False,
                     "reason": "off_by_default"},
        }
    checks, failures = _verify_once(payload, settings, kev_fn, reading_text)
    iterations = 0
    while failures:
        if (iterations >= settings["max_fix_iterations"]
                or not all(c.get("fixable") for c in failures)):
            return _verification_report(payload, checks, failures, settings,
                                        iterations, converged=False)
        target = _target_for(failures)
        if target is None:
            return _verification_report(payload, checks, failures, settings,
                                        iterations, converged=False)
        feedback = [c.get("set_phrase") or "Verification failed." for c in failures]
        context = {
            "original": payload,
            "feedback": feedback,
            "failed": [c["id"] for c in failures],
            "target": target,
            "prompt": payload.get("prompt") or "",
            "max_tokens": 4000,
            "temperature": 0.3,
        }
        try:
            revision = fix_fn(context)
        except Exception as exc:  # noqa: BLE001
            raise VoiceDesignError(f"fixer failed: {exc}") from exc
        revised, err = _apply_revision(payload, revision, target)
        if err:
            raise ScopeViolation(err)
        payload = revised
        iterations += 1
        checks, failures = _verify_once(payload, settings, kev_fn, reading_text)
    return _verification_report(payload, checks, [], settings, iterations, True)


# ── pipeline ───────────────────────────────────────────────────────────

def _step_error(step: str, exc: Exception) -> dict:
    return {
        "status": "error",
        "step": step,
        "code": getattr(exc, "code", "voice_design_error"),
        "error": getattr(exc, "message", str(exc)),
        "issues": getattr(exc, "issues", []),
        "diagnostics": getattr(exc, "diagnostics", {}),
    }


def default_reading_text() -> str:
    path = Path(__file__).resolve().parent / "data" / "reading" / "hills_ebro.txt"
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def run_voice_design(request: dict, settings: dict, llm_fn, kev_fn, fix_fn,
                    reading_text: str | None = None) -> dict:
    """Run the full workflow. Returns the draft + verification report.

    Settings keys: llm_model, decision_model, fix_model, llm_timeout_s,
    verify_by_default, pass_threshold, element_threshold,
    max_fix_iterations, include_identity_for_reading.
    """
    try:
        req = normalize_request(request)
    except VoiceDesignError as exc:
        return {"status": "error", "code": exc.code, "error": exc.message,
                "issues": exc.issues}

    if reading_text is None:
        reading_text = default_reading_text()
    if req["use_case"] == "reading" and not _non_empty_str(reading_text):
        return {
            "status": "error",
            "code": "missing_reading_text",
            "error": ("The bundled reading passage is missing or empty; "
                      "bundle it or set the configured path."),
            "issues": [{"check": "reading_passage", "observed": "missing/empty",
                        "expected": "bundled Hemingway passage"}],
        }

    model = req.get("model") or settings["llm_model"]
    try:
        desc_result = compose_description(
            req, llm_fn, model, settings["llm_timeout_s"],
        )
    except VoiceDesignError as exc:
        return _step_error("description", exc)
    description = desc_result["description"]

    try:
        ident_result = compose_identity(
            description, req, llm_fn, model, settings["llm_timeout_s"],
            linguistic_instruction=req.get("linguistic_instruction"),
            allow_reading=settings.get("include_identity_for_reading", False),
        )
    except VoiceDesignError as exc:
        return _step_error("linguistic_identity", exc)
    if ident_result.get("skipped"):
        identity = None
        identity_meta = {"mode": "skipped", "reason": ident_result["reason"]}
    else:
        identity = ident_result["identity"]
        identity_meta = ident_result["meta"]

    try:
        script_result = compose_script(
            description, identity, req, llm_fn, reading_text, model,
            settings["llm_timeout_s"],
            linguistic_instruction=req.get("linguistic_instruction"),
        )
    except VoiceDesignError as exc:
        return _step_error("script", exc)

    payload = {
        "request": req,
        "description": description,
        "identity": identity,
        "script": script_result["script"],
        "prompt": script_result["meta"].get("prompt") or "",
        "meta": {
            "description": desc_result["meta"],
            "identity": identity_meta,
            "script": script_result["meta"],
        },
    }

    verification_settings = {
        **settings,
        "enabled": bool(settings.get("verify_by_default")),
    }
    try:
        report = run_verification(payload, verification_settings, kev_fn,
                                 fix_fn, reading_text)
    except KevUnavailable as exc:
        return {
            "status": "error",
            "code": exc.code,
            "error": exc.message,
            "issues": exc.issues,
            "verification": None,
            **payload,
        }
    except (KevMalformed, ScopeViolation, VoiceDesignError) as exc:
        return {
            "status": "error",
            "code": getattr(exc, "code", "voice_design_error"),
            "error": getattr(exc, "message", str(exc)),
            "issues": getattr(exc, "issues", []),
            "verification": None,
            **payload,
        }

    final = report.get("payload", payload)
    report_status = report.get("status")
    passed = report_status == "pass"
    if report_status in ("pass", "skipped"):
        status = "ok"
    else:
        status = "needs_review"
    return {
        "status": status,
        "verified": passed,
        "verification": report,
        **final,
        "meta": {**final.get("meta", {}), "verification": report.get("meta", {})},
    }


# ── HTTP helpers (stdlib; no Hermes) ───────────────────────────────────

def _post_json(url: str, payload: dict, timeout_s: int) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise LlmError(f"HTTP {exc.code} from {url}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise LlmError(f"cannot reach {url}: {exc}") from exc
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError as exc:
        raise LlmError(f"non-JSON response from {url}: {raw[:200]!r}") from exc


def chat_completion(base_url: str, model: str, system: str, user: str,
                    schema: dict, max_tokens: int, temperature: float = 0.5,
                    timeout_s: int = DEFAULT_LLM_TIMEOUT_S) -> str:
    """Call /v1/chat/completions and return the message content."""
    url = f"{base_url.rstrip('/')}/v1/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "top_p": 0.95,
        "top_k": 20,
        "max_tokens": max_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "voice_design_output",
                "strict": True,
                "schema": schema,
            },
        },
    }
    try:
        data = _post_json(url, payload, timeout_s)
    except LlmError as exc:
        # Fall back for endpoints that reject json_schema.
        if "HTTP 400" in str(exc) or "HTTP 422" in str(exc):
            payload["response_format"] = {"type": "json_object"}
            data = _post_json(url, payload, timeout_s)
        else:
            raise
    try:
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        content = message.get("content") or ""
        finish = choice.get("finish_reason")
    except Exception as exc:  # noqa: BLE001
        raise LlmError("malformed chat response") from exc
    if finish == "length" and not str(content).strip():
        raise LlmError("output_truncated: max_tokens reached before content",
                       code="output_truncated")
    return str(content)


def systemone(base_url: str, model: str, state: dict, questions: dict,
              timeout_s: int = DEFAULT_LLM_TIMEOUT_S) -> dict:
    """Call kev's /v1/systemone and return its answers mapping."""
    url_base = base_url.rstrip("/")
    payload = {"model": model, "state": state, "questions": questions}
    last_error: Exception | None = None
    for path in (f"/upstream/{model}/v1/systemone", "/v1/systemone"):
        url = f"{url_base}{path}"
        try:
            data = _post_json(url, payload, timeout_s)
        except LlmError as exc:
            last_error = exc
            # Only retry the direct route for a route-not-found style failure.
            if "HTTP 404" not in str(exc):
                raise KevUnavailable(str(exc)) from exc
            continue
        answers = data.get("answers")
        if not isinstance(answers, dict):
            raise KevMalformed("systemone response has no answers object")
        return answers
    raise KevUnavailable(f"kev systemone unavailable: {last_error}")