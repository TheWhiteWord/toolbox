"""Tests for the bundled voice-design skill and its registration."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SKILL_DIR = ROOT / "toolbox/audio/skills/voice-design"
SKILL = SKILL_DIR / "SKILL.md"
SCHEMA_DIR = SKILL_DIR / "schema"

EXPECTED_SCHEMAS = {
    "description.quality.schema.json",
    "description.with_context.schema.json",
    "description.with_emotion.schema.json",
    "description.both.schema.json",
    "identity.schema.json",
    "script.schema.json",
    "verification.schema.json",
    "character-card.schema.json",
    "workflow.schema.json",
}


class _Ctx:
    def __init__(self):
        self.tools = {}
        self.skills = {}

    def get_config(self, key, default=None):
        return default

    def register_tool(self, **kwargs):
        self.tools[kwargs["name"]] = kwargs

    def register_skill(self, name, path):
        self.skills[name] = path


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_skill_files_exist_and_are_named_validly():
    assert SKILL.is_file()
    assert re.fullmatch(r"[a-zA-Z0-9_-]+", "voice-design")
    for ref in (
        "description.md",
        "linguistic-identity.md",
        "script.md",
        "verification.md",
    ):
        assert (SKILL_DIR / "references" / ref).is_file(), ref


def test_register_registers_voice_design_skill():
    from toolbox.audio import register

    ctx = _Ctx()
    register(ctx)

    assert "voice-design" in ctx.skills
    assert ctx.skills["voice-design"].resolve() == SKILL.resolve()
    assert "voice_design_deliver" in ctx.tools


def test_skill_orchestrates_four_steps_and_gates():
    text = _read(SKILL).lower()
    for needle in (
        "description",
        "linguistic identity",
        "script",
        "verification",
        "report, get acceptance",
        "independent",
        "voice_design_deliver",
        "qwen3_tts_vd",
        "~/music",
        "never pass both",
        "one dimension per generation",
        "reading",
    ):
        assert needle in text, needle


def test_description_reference_has_gates_and_rules():
    text = _read(SKILL_DIR / "references/description.md").lower()
    for needle in (
        "quality",
        "with_context",
        "with_emotion",
        "both",
        "25–50",
        "one sentence",
        "vague blocklist",
        "no script",
        "revision contract",
        "shared checklist",
    ):
        assert needle in text, needle


def test_identity_reference_has_ten_traits_template_and_limits():
    text = _read(SKILL_DIR / "references/linguistic-identity.md").lower()
    for trait in (
        "vocabulary",
        "formality",
        "directness",
        "expressiveness",
        "fluency",
        "sentence_habits",
        "verbal_habits",
        "humour",
        "communication_style",
        "social_adaptation",
    ):
        assert f"`{trait}`" in text, trait
    for needle in ("filling the traits", "no script", "no acoustics",
                   "used_by_script", "revision contract", "shared checklist"):
        assert needle in text, needle


def test_script_reference_has_matrix_examples_and_checklist():
    text = _read(SKILL_DIR / "references/script.md").lower()
    for needle in (
        "short",
        "medium",
        "long",
        "some range",
        "good range",
        "extensive range",
        "bad/good",
        "composition template",
        "shared checklist",
        "hills_ebro.txt",
        "reading",
    ):
        assert needle in text, needle


def test_verification_reference_has_checks_decider_and_set_phrases():
    text = _read(SKILL_DIR / "references/verification.md").lower()
    check_ids = []
    for prefix, letters in (
        ("d1", "abc"),
        ("d2", "abc"),
        ("d3", "ab"),
        ("d4", "abcd"),
        ("d5", "ab"),
        ("d6", "ab"),
        ("n", "123456789"),
    ):
        check_ids.extend(f"{prefix}{letter}" for letter in letters)
    for check_id in check_ids:
        assert check_id in text, check_id
    for needle in ("decider:", "0.70", "0.50", "set phrase",
                   "reading path", "independent verification",
                   "skipped", "scope"):
        assert needle in text, needle


def _load_schemas():
    return {
        path.name: json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(SCHEMA_DIR.glob("*.json"))
    }


def test_skill_references_point_at_schema_folder():
    skill = _read(SKILL)
    for needle in (
        "schema/workflow.schema.json",
        "schema/character-card.schema.json",
        "schema/identity.schema.json",
        "schema/script.schema.json",
        "schema/verification.schema.json",
        "schema/README.md",
    ):
        assert needle in skill, needle

    description = _read(SKILL_DIR / "references/description.md")
    for needle in (
        "../schema/description.quality.schema.json",
        "../schema/description.with_context.schema.json",
        "../schema/description.with_emotion.schema.json",
        "../schema/description.both.schema.json",
        "../schema/workflow.schema.json",
    ):
        assert needle in description, needle

    identity = _read(SKILL_DIR / "references/linguistic-identity.md")
    assert "../schema/identity.schema.json" in identity

    script = _read(SKILL_DIR / "references/script.md")
    assert "../schema/script.schema.json" in script

    verification = _read(SKILL_DIR / "references/verification.md")
    assert "../schema/verification.schema.json" in verification


def test_schema_folder_has_complete_json_schemas():
    files = {path.name for path in SCHEMA_DIR.glob("*.json")}
    assert files == EXPECTED_SCHEMAS
    assert (SCHEMA_DIR / "README.md").is_file()

    ids = set()
    for name, data in _load_schemas().items():
        assert data["$schema"] == "https://json-schema.org/draft/2020-12/schema", name
        assert data["title"] and data["description"], name
        assert data["type"] == "object", name
        assert data["$id"].startswith("toolbox-audio/voice-design/"), name
        assert data["$id"] not in ids, name
        ids.add(data["$id"])


def test_schema_required_keys_match_artifacts():
    schemas = _load_schemas()

    quality = schemas["description.quality.schema.json"]
    assert set(quality["required"]) == {"voice", "text"}
    assert set(quality["$defs"]["voice"]["required"]) == {
        "gender", "age", "pitch", "timbre", "resonance", "texture",
        "pace", "rhythm", "intonation", "articulation",
    }

    for name in ("description.with_context.schema.json",
                 "description.with_emotion.schema.json",
                 "description.both.schema.json"):
        assert set(schemas[name]["required"]) >= {"voice", "text"}

    identity = schemas["identity.schema.json"]
    assert set(identity["required"]) == {
        "vocabulary", "formality", "directness", "expressiveness",
        "fluency", "sentence_habits", "verbal_habits", "humour",
        "communication_style", "social_adaptation",
    }

    assert set(schemas["script.schema.json"]["required"]) == {"script"}
    assert set(schemas["verification.schema.json"]["required"]) == {
        "status", "step", "scope", "mode", "checks", "failed",
        "feedback", "summary",
    }
    assert set(schemas["character-card.schema.json"]["required"]) == {
        "name", "description", "identity", "script", "meta",
    }
    assert set(schemas["character-card.schema.json"]["properties"]["meta"]["required"]) == {
        "format", "version", "created_at", "audio", "model", "chars", "bytes",
    }
    assert set(schemas["workflow.schema.json"]["required"]) == {
        "request", "description", "identity", "script",
    }


def test_schema_files_are_cross_referenced_and_type_gated():
    schemas = _load_schemas()
    card = schemas["character-card.schema.json"]
    refs = [item["$ref"] for item in card["properties"]["description"]["oneOf"]]
    assert refs == [
        "description.quality.schema.json",
        "description.with_context.schema.json",
        "description.with_emotion.schema.json",
        "description.both.schema.json",
    ]
    assert card["properties"]["identity"]["$ref"] == "identity.schema.json"

    workflow = schemas["workflow.schema.json"]
    workflow_text = json.dumps(workflow)
    for ref in refs + ["identity.schema.json"]:
        assert ref in workflow_text, ref
    assert len(workflow["allOf"]) == 4
    for branch in workflow["allOf"]:
        assert "if" in branch and "then" in branch

    verification = schemas["verification.schema.json"]
    assert verification["properties"]["payload"]["$ref"] == "workflow.schema.json"
    assert verification["properties"]["reason"]["type"] == "string"
    assert "skipped" in verification["properties"]["status"]["enum"]


def test_identity_schema_descriptions_are_examples_and_allow_mixes():
    identity = _load_schemas()["identity.schema.json"]
    top = identity["description"].lower()
    assert "not an exhaustive" in top
    assert "blend" in top and "mix" in top

    for trait in identity["required"]:
        description = identity["properties"][trait]["description"].lower()
        assert "example" in description, trait
        assert "blend" in description or "mix" in description or "mixing" in description, trait

    combined = json.dumps(identity["properties"], ensure_ascii=False).lower()
    for old_restrictive in (
        "formal, neutral, casual, or colloquial",
        "blunt, diplomatic, evasive, or explanatory",
        "restrained, animated, understated, or emphatic",
        "measured, fluent, hesitant, or self-correcting",
        "short, elaborate, fragmented, or meandering",
        "dry, sarcastic, playful, dark, or absent",
        "analytical, narrative, emotional, or pragmatic",
    ):
        assert old_restrictive not in combined, old_restrictive

    reference = _read(SKILL_DIR / "references/linguistic-identity.md").lower()
    assert "blends and mixes are allowed" in reference
    assert "not an automatic rejection" in reference


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")