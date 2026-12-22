"""Tests for the bundled voice-design skill and its registration."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SKILL_DIR = ROOT / "toolbox/audio/skills/voice-design"
SKILL = SKILL_DIR / "SKILL.md"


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
    for needle in ("fill-in template", "no script", "no acoustics",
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


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")