"""Tests for the voice_design verification loop and handler (injectable fakes)."""

from __future__ import annotations

import json
from typing import cast

import pytest

from toolbox.audio import tool, voice_design as vd


SCRIPT = (
    "I keep the kitchen light on until the last cup is empty. The mornings "
    "are quiet, and I like the way the steam climbs off the cup before I lift "
    "it. Sometimes I catch myself talking to the room, half to the stove, half "
    "to whoever is not there yet. It is a small habit, but it makes the day "
    "feel less like a list of tasks and more like a place I am allowed to be. "
    "I have learned to start before the house wakes, because the first few "
    "minutes belong to nobody else. I do not know if that is discipline or "
    "just a stubborn need for one unbroken thought. Either way, I keep the "
    "light on. I have been trying to leave the window cracked open, even in "
    "the cold, because the room needs to move. The neighbors' dog barks at "
    "something I never see, and I have decided not to worry about it. My "
    "mother used to say a house should sound like someone is alive in it, and "
    "I think she was right. I do not need the whole day to be good. I only "
    "need the first hour to be honest, and then the rest can follow. The light "
    "stays on, and I go to bed with the radio low."
)

FIXED_SCRIPT = SCRIPT + " The quiet is not empty; it is just waiting."

IDENTITY = {
    "vocabulary": "plain words with occasional concrete nouns",
    "formality": "casual, no slang-heavy affect",
    "directness": "honest, answers the question first",
    "expressiveness": "moderate; feeling shown through specifics",
    "fluency": "fluid, self-corrects once",
    "sentence_habits": "short declaratives mixed with one longer sentence",
    "verbal_habits": "occasional self-correction and plain repetition",
    "humour": "dry, understated",
    "communication_style": "one listener, intimate and unhurried",
    "social_adaptation": "comfortable alone, warm in small groups",
}

DESCRIPTION = {
    "voice": {
        "gender": "female",
        "age": "30",
        "pitch": "mid-low",
        "timbre": "warm with a slight rasp",
        "resonance": "chest-forward",
        "texture": "slightly dry",
        "pace": "unhurried",
        "rhythm": "even with small pauses",
        "intonation": "gentle rise",
        "articulation": "clear but relaxed",
        "name": "Ada",
        "ethnicity": "American",
    },
    "text": (
        "A warm, conversational voice with a slight rasp and an easy smile; "
        "it sounds like someone who has worked with their hands and still "
        "talks about books, and it warms up quickly when someone else starts "
        "talking."
    ),
    "context": "a kitchen at dawn",
    "emotion": ["curiosity"],
}

REQUEST = {
    "type": "both",
    "use_case": "conversational",
    "length": "medium",
    "name": "Ada",
    "gender": "female",
    "age": "30",
    "ethnicity": "American",
    "context": "a kitchen at dawn",
    "emotion_instruction": "curiosity",
}


def payload(script: str = SCRIPT, description: dict | None = None,
            identity: dict | None = None, request: dict | None = None) -> dict:
    return {
        "request": request or REQUEST,
        "description": description or DESCRIPTION,
        "identity": identity if identity is not None else IDENTITY,
        "script": script,
        "prompt": "test prompt",
        "meta": {},
    }


def settings(**overrides) -> dict:
    base = {
        "llm_model": "test",
        "decision_model": "kev",
        "fix_model": "fix",
        "llm_timeout_s": 5,
        "verify_by_default": True,
        "enabled": True,
        "pass_threshold": 0.70,
        "element_threshold": 0.50,
        "max_fix_iterations": 2,
        "include_identity_for_reading": False,
    }
    base.update(overrides)
    return base


def kev_all(p: float = 0.95):
    def fn(state, questions, model):
        return {qid: {"noul": p} for qid in questions}
    return fn


def kev_fail(check_id: str, p: float = 0.10):
    def fn(state, questions, model):
        answers = {qid: {"noul": 0.95} for qid in questions}
        answers[check_id] = {"noul": p}
        # Make the element questions agree that these are issues, so the
        # report includes a concrete element list.
        for qid in questions:
            if qid.startswith(check_id + "__"):
                answers[qid] = {"noul": 0.90}
        return answers
    return fn


def fix_script(script: str):
    def fn(context):
        return {"script": script}
    return fn


def fake_llm(system, user, schema, max_tokens, temperature, model):
    props = schema.get("properties", {})
    if "voice" in props:
        type_ = None
        # The description schema for both includes context/emotion; infer
        # from the requested fields rather than the prompt.
        if "context" in props and "emotion" in props:
            type_ = "both"
        elif "context" in props:
            type_ = "with_context"
        elif "emotion" in props:
            type_ = "with_emotion"
        else:
            type_ = "quality"
        out = dict(DESCRIPTION)
        out.pop("context", None)
        out.pop("emotion", None)
        if type_ in ("with_context", "both"):
            out["context"] = "a kitchen at dawn"
        if type_ in ("with_emotion", "both"):
            out["emotion"] = ["curiosity"]
        return out
    if all(t in props for t in vd.IDENTITY_TRAITS):
        return dict(IDENTITY)
    if "script" in props:
        return {"script": SCRIPT}
    raise AssertionError(f"unexpected schema keys: {list(props)}")


# ── request normalization ─────────────────────────────────────────────


def test_reading_allows_no_constraints():
    req = vd.normalize_request({"type": "quality", "use_case": "reading"})
    assert req["use_case"] == "reading"
    assert req["length"] == "medium"


def test_non_reading_requires_a_constraint():
    with pytest.raises(vd.InputError):
        vd.normalize_request({"type": "quality", "use_case": "conversational"})


def test_random_requires_use_case():
    with pytest.raises(vd.InputError):
        vd.normalize_request({"random": "random_full"})


def test_random_full_maps_to_both():
    req = vd.normalize_request({"random": "random_full", "use_case": "monologue"})
    assert req["type"] == "both"


def test_random_emotion_modes_do_not_require_emotion_instruction():
    for mode in ("random_full", "random_both", "random_with_emotion"):
        req = vd.normalize_request({"random": mode, "use_case": "monologue"})
        assert req["type"] in ("with_emotion", "both")
        assert not req.get("emotion_instruction")


def test_non_random_requires_emotion_instruction():
    with pytest.raises(vd.InputError):
        vd.normalize_request({"type": "both", "use_case": "monologue"})


def test_normalize_builds_character_block_from_top_level():
    req = vd.normalize_request({
        "type": "both",
        "use_case": "monologue",
        "name": "Ada",
        "gender": "female",
        "emotion_instruction": "curiosity",
    })
    assert req["character"] == {
        "name": "Ada",
        "gender": "female",
        "age": None,
        "ethnicity": None,
    }


def test_normalize_random_full_character_block_starts_empty():
    req = vd.normalize_request({
        "random": "random_full",
        "use_case": "monologue",
        "length": "short",
    })
    assert req["type"] == "both"
    assert req["character"] == {
        "name": None,
        "gender": None,
        "age": None,
        "ethnicity": None,
    }


def test_normalize_character_conflicts_with_top_level():
    with pytest.raises(vd.InputError):
        vd.normalize_request({
            "type": "both",
            "use_case": "monologue",
            "name": "Ada",
            "character": {"name": "Bob"},
        })


def test_pipeline_fills_character_for_random_full():
    result = vd.run_voice_design(
        {"random": "random_full", "use_case": "monologue", "length": "medium"},
        settings(verify_by_default=False, enabled=False),
        fake_llm, kev_all, fix_script(SCRIPT),
    )
    assert result["status"] == "ok"
    char = result["request"]["character"]
    assert all(char[key] for key in vd.CHARACTER_FIELDS)
    for key in vd.CHARACTER_FIELDS:
        assert result["request"][key] == char[key]
    assert char["context"] == "a kitchen at dawn"
    assert char["emotion"] == ["curiosity"]


def test_description_emotion_schema_is_single_word_list():
    emotion_schema = vd.description_llm_schema("both")["properties"]["emotion"]
    assert emotion_schema["type"] == "array"
    assert emotion_schema["items"]["pattern"] == r"^\S+$"
    assert emotion_schema["minItems"] == 1
    assert emotion_schema["maxItems"] == 3


def test_description_issues_rejects_string_or_multiword_emotion():
    base = {**DESCRIPTION, "emotion": "curiosity"}
    assert any(i["check"] == "emotion.form"
               for i in vd._description_issues(base, REQUEST))

    base = {**DESCRIPTION, "emotion": ["dry nostalgia"]}
    assert any(i["check"] == "emotion.form"
               for i in vd._description_issues(base, REQUEST))


def test_description_text_may_carry_progression_but_emotion_list_is_words():
    description = {
        **DESCRIPTION,
        "text": (
            "A dry, grainy mid-low voice, a Korean-American woman in her early "
            "sixties with chest-forward resonance and a faint rasp, measured "
            "pace, unhurried rhythm, restrained intonation with downward drops, "
            "crisp but softened articulation, a retired radio night host alone "
            "with decades of archived tapes, wry detachment easing into "
            "unguarded tenderness."
        ),
        "emotion": ["wryness", "tenderness"],
    }
    assert vd._description_issues(description, REQUEST) == []


def test_finalize_character_emotion_is_single_word_list():
    req = vd.normalize_request({
        "type": "both",
        "use_case": "monologue",
        "length": "short",
        "name": "Mira Han",
        "gender": "female",
        "age": "early sixties",
        "ethnicity": "Korean-American",
        "context": "a retired radio night host alone late at night",
        "emotion_instruction": "wryness softening into tenderness",
    })
    description = {
        **DESCRIPTION,
        "voice": {**cast(dict, DESCRIPTION["voice"]), "name": "Mira Han",
                  "age": "early sixties",
                  "ethnicity": "Korean-American"},
        "context": "a retired radio night host alone late at night",
        "emotion": ["wryness", "tenderness"],
    }
    req = vd._finalize_character(req, description)
    assert req["character"]["emotion"] == ["wryness", "tenderness"]


def test_pipeline_fills_missing_partial_character_fields():
    result = vd.run_voice_design(
        {
            "type": "both",
            "use_case": "monologue",
            "length": "medium",
            "name": "Ada",
            "gender": "female",
            "emotion_instruction": "curiosity",
        },
        settings(verify_by_default=False, enabled=False),
        fake_llm, kev_all, fix_script(SCRIPT),
    )
    assert result["status"] == "ok"
    char = result["request"]["character"]
    assert char["name"] == "Ada"
    assert char["gender"] == "female"
    assert char["age"] == "30"
    assert char["ethnicity"] == "American"
    assert result["request"]["age"] == "30"
    assert result["request"]["ethnicity"] == "American"


def test_pipeline_rejects_character_conflict():
    def llm(system, user, schema, max_tokens, temperature, model):
        out = json.loads(json.dumps(DESCRIPTION))
        out["voice"]["gender"] = "male"
        return out

    with pytest.raises(vd.ValidationFailed):
        vd.compose_description(
            {"type": "both", "use_case": "monologue", "gender": "female"},
            llm, "test",
        )


def test_pipeline_rejects_missing_character_fields():
    def llm(system, user, schema, max_tokens, temperature, model):
        out = json.loads(json.dumps(DESCRIPTION))
        for key in ("name", "ethnicity"):
            out["voice"].pop(key)
        return out

    with pytest.raises(vd.ValidationFailed):
        vd.compose_description(
            {"type": "both", "use_case": "monologue"},
            llm, "test",
        )


def test_pipeline_does_not_return_incomplete_character():
    def llm(system, user, schema, max_tokens, temperature, model):
        out = json.loads(json.dumps(DESCRIPTION))
        out["voice"].pop("name")
        out["voice"].pop("ethnicity")
        return out

    result = vd.run_voice_design(
        {"random": "random_full", "use_case": "monologue", "length": "medium"},
        settings(verify_by_default=False, enabled=False),
        llm, kev_all, fix_script(SCRIPT),
    )
    assert result["status"] == "error"
    assert result["code"] == "validation_failed"


def test_fixer_cannot_change_character_block():
    request = {**REQUEST, "character": {
        "name": "Ada",
        "gender": "female",
        "age": "30",
        "ethnicity": "American",
    }}

    def fix(context):
        return {
            "script": FIXED_SCRIPT,
            "character": {**context["original"]["request"]["character"],
                          "name": "Other"},
        }

    with pytest.raises(vd.ScopeViolation):
        vd.run_verification(
            payload(request=request), settings(max_fix_iterations=1),
            kev_fail("D4a"), fix, "",
        )


def test_auto_checks_require_character_fields():
    request = dict(REQUEST)
    request["character"] = {"name": None, "gender": None, "age": None,
                            "ethnicity": None}
    for key in ("name", "gender", "age", "ethnicity"):
        request.pop(key)
    checks = {c["id"]: c for c in vd.build_auto_checks(
        payload(request=request), vd.default_reading_text(),
    )}
    assert checks["A1"]["passed"] is False
    assert any(i["check"] == "character.name" for i in checks["A1"]["issues"])


# ── auto checks ───────────────────────────────────────────────────────


def test_auto_checks_pass_for_valid_payload():
    checks = vd.build_auto_checks(payload(), vd.default_reading_text())
    by_id = {c["id"]: c for c in checks}
    assert by_id["A1"]["passed"] is True
    assert by_id["A2"]["passed"] is True
    assert by_id["A3"]["passed"] is True
    assert by_id["A4"]["passed"] is True
    assert by_id["A5"]["passed"] is True


def test_auto_checks_fail_length_and_labels():
    bad = payload("word " * 20)
    checks = {c["id"]: c for c in vd.build_auto_checks(bad, vd.default_reading_text())}
    assert checks["A3"]["passed"] is False
    assert any(i["check"] == "script.length" for i in checks["A3"]["issues"])

    labelled = payload("Stage direction: say it quietly.\n" + SCRIPT)
    checks = {c["id"]: c for c in vd.build_auto_checks(labelled, vd.default_reading_text())}
    assert checks["A4"]["passed"] is False
    assert any(i["check"] == "script.labels" for i in checks["A4"]["issues"])


def test_auto_checks_skip_reading_script_checks():
    reading = vd.default_reading_text()
    checks = {c["id"]: c for c in vd.build_auto_checks(
        payload(script=reading, request={**REQUEST, "use_case": "reading"}),
        reading,
    )}
    assert checks["A3"]["applies"] is False
    assert checks["A4"]["applies"] is False
    assert checks["R1"]["passed"] is True


# ── verification off / on / unavailable ───────────────────────────────


def test_verification_off_is_skipped_without_kev():
    calls = []

    def kev(state, questions, model):
        calls.append(state)
        return {qid: {"noul": 0.95} for qid in questions}

    result = vd.run_verification(
        payload(), settings(enabled=False), kev, fix_script(SCRIPT), "",
    )
    assert result["status"] == "skipped"
    assert result["reason"] == "off_by_default"
    assert result["meta"]["enabled"] is False
    assert calls == []


def test_verification_pass_returns_report():
    result = vd.run_verification(payload(), settings(), kev_all(), fix_script(SCRIPT), "")
    assert result["status"] == "pass"
    assert result["meta"]["iterations"] == 0
    assert result["failed"] == []
    ids = {c["id"] for c in result["checks"]}
    assert {"A1", "A2", "A3", "A4", "A5", "D1a", "D2a", "D4a", "N1"}.issubset(ids)


def test_kev_unavailable_propagates():
    def unavailable(state, questions, model):
        raise vd.KevUnavailable("kev down")

    with pytest.raises(vd.KevUnavailable):
        vd.run_verification(payload(), settings(), unavailable, fix_script(SCRIPT), "")


def test_kev_malformed_missing_qid():
    def malformed(state, questions, model):
        answers = {qid: {"noul": 0.95} for qid in questions}
        del answers["D1a"]
        return answers

    with pytest.raises(vd.KevMalformed):
        vd.run_verification(payload(), settings(), malformed, fix_script(SCRIPT), "")


def test_state_too_large(monkeypatch):
    monkeypatch.setattr(vd, "KEV_STATE_MAX_CHARS", 100)
    with pytest.raises(vd.KevStateTooLarge) as exc:
        vd.run_verification(payload(), settings(), kev_all(), fix_script(SCRIPT), "")
    assert exc.value.code == "verification_state_too_large"


# ── refinement loop / scope ───────────────────────────────────────────


def test_fix_loop_revises_script_and_passes():
    calls = []

    def kev(state, questions, model):
        # Fail only until the revised script carries the marker.
        if "waiting." not in (state.get("script") or ""):
            return kev_fail("D4a")(state, questions, model)
        return kev_all()(state, questions, model)

    def fix(context):
        calls.append(context)
        return {"script": FIXED_SCRIPT}

    result = vd.run_verification(payload(), settings(max_fix_iterations=2),
                                 kev, fix, "")
    assert result["status"] == "pass"
    assert result["meta"]["iterations"] == 1
    assert result["payload"]["script"] == FIXED_SCRIPT
    assert len(calls) == 1
    context = calls[0]
    assert context["target"] == "script"
    assert context["original"]["request"] == REQUEST
    assert context["original"]["description"] == DESCRIPTION
    assert context["original"]["identity"] == IDENTITY
    assert context["original"]["script"] == SCRIPT
    assert "prompt" not in context["original"]
    assert "meta" not in context["original"]
    assert context["max_tokens"] == 8000
    assert "D4a" in context["failed"]
    assert context["feedback"]


def test_compose_script_retries_length_up_to_three():
    short = (
        "Alarms replaced trumpets, queues replaced oracles, and a glowing "
        "rectangle replaced an omens board. I still answer when the sky "
        "cracks, but mostly I answer traffic. The rest I leave to the gods "
        "of small print."
    )
    calls = []

    def llm(system, user, schema, max_tokens, temperature, model):
        calls.append(1)
        script = SCRIPT if len(calls) <= 3 else short
        return {"script": script}

    req = {
        "type": "with_emotion",
        "use_case": "monologue",
        "length": "short",
        "name": "Ada",
        "gender": "female",
        "age": "30",
        "ethnicity": "American",
        "context": "a kitchen at dawn",
        "emotion_instruction": "curiosity",
    }
    result = vd.compose_script(
        DESCRIPTION, IDENTITY, req, llm, "", "test",
    )
    assert len(calls) == 4
    assert result["meta"]["attempts"] == 4
    assert result["meta"]["length_retries"] == 3
    assert result["script"] == short


def test_compose_script_length_error_reports_target_received_instruction():
    calls = []

    def llm(system, user, schema, max_tokens, temperature, model):
        calls.append(1)
        return {"script": SCRIPT}

    req = {
        "type": "with_emotion",
        "use_case": "monologue",
        "length": "short",
        "name": "Ada",
        "gender": "female",
        "age": "30",
        "ethnicity": "American",
        "context": "a kitchen at dawn",
        "emotion_instruction": "curiosity",
    }
    with pytest.raises(vd.ValidationFailed) as exc:
        vd.compose_script(DESCRIPTION, IDENTITY, req, llm, "", "test")
    message = str(exc.value)
    assert "50 words max required" in message
    assert "provided" in message
    assert "needs to be shorter" in message
    assert len(calls) == 4


def test_script_prompt_states_length_range_and_target():
    req = {
        "type": "with_emotion",
        "use_case": "monologue",
        "length": "short",
    }
    system = vd._script_system(req, DESCRIPTION)
    user = vd._script_user(
        DESCRIPTION, IDENTITY, req, vd.script_llm_schema(),
    )
    assert "30-50 words" in system
    assert "target ~38" in system
    assert "30-50 words" in user
    assert "target ~38" in user


def test_max_iterations_returns_last_draft_not_converged():
    def kev(state, questions, model):
        return kev_fail("D4a")(state, questions, model)

    result = vd.run_verification(
        payload(), settings(max_fix_iterations=1), kev, fix_script(FIXED_SCRIPT), "",
    )
    assert result["status"] == "fail"
    assert result["meta"]["iterations"] == 1
    assert result["meta"]["converged"] is False
    assert "D4a" in result["failed"]
    assert result["payload"]["script"] == FIXED_SCRIPT


def test_scope_violation_rejects_identity_change():
    def bad_fix(context):
        return {
            "description": {"voice": {}, "text": "x"},
            "identity": {"name": "not ada"},
        }

    with pytest.raises(vd.ScopeViolation) as exc:
        vd.run_verification(
            payload(), settings(max_fix_iterations=1),
            kev_fail("D4a"), bad_fix, "",
        )
    assert exc.value.code == "scope_violation"


# ── pipeline ──────────────────────────────────────────────────────────


def test_pipeline_end_to_end_off():
    calls = {"kev": 0}

    def kev(state, questions, model):
        calls["kev"] += 1
        return {qid: {"noul": 0.95} for qid in questions}

    result = vd.run_voice_design(
        REQUEST, settings(verify_by_default=False, enabled=False),
        fake_llm, kev, fix_script(FIXED_SCRIPT),
    )
    assert result["status"] == "ok"
    assert result["verified"] is False
    assert result["verification"]["status"] == "skipped"
    assert result["verification"]["reason"] == "off_by_default"
    assert calls["kev"] == 0


def test_pipeline_end_to_end_on_and_fixed():
    def kev(state, questions, model):
        if "waiting." not in (state.get("script") or ""):
            return kev_fail("D4a")(state, questions, model)
        return kev_all()(state, questions, model)

    result = vd.run_voice_design(
        REQUEST, settings(), fake_llm, kev, fix_script(FIXED_SCRIPT),
    )
    assert result["status"] == "ok"
    assert result["verified"] is True
    assert result["verification"]["meta"]["iterations"] == 1
    assert result["script"] == FIXED_SCRIPT


def test_pipeline_kev_unavailable_returns_error_with_draft():
    def unavailable(state, questions, model):
        raise vd.KevUnavailable("kev down")

    result = vd.run_voice_design(
        REQUEST, settings(), fake_llm, unavailable, fix_script(FIXED_SCRIPT),
    )
    assert result["status"] == "error"
    assert result["code"] == "verification_unavailable"
    assert "description" in result and "script" in result
    assert result["verification"] is None


def test_pipeline_reading_skips_script_checks():
    result = vd.run_voice_design(
        {"type": "quality", "use_case": "reading", "length": "medium"},
        settings(), fake_llm, kev_all(), fix_script(SCRIPT),
    )
    assert result["status"] == "ok"
    assert result["verified"] is True
    assert result["script"] == vd.default_reading_text()
    assert result["meta"]["identity"]["mode"] == "skipped"
    checks = {c["id"]: c for c in result["verification"]["checks"]}
    assert checks["D1a"]["applies"] is True
    assert checks["D2a"]["applies"] is False
    assert checks["D6a"]["applies"] is False
    assert checks["R1"]["passed"] is True


# ── handler ───────────────────────────────────────────────────────────


@pytest.fixture
def handler_env(monkeypatch):
    cfg = {
        "base_url": "http://127.0.0.1:8080",
        "llm_model": "test-llm",
        "decision_model": "kev",
        "fix_model": "test-fix",
        "llm_timeout_s": 5,
        "verify_by_default": False,
        "pass_threshold": 0.70,
        "element_threshold": 0.50,
        "max_fix_iterations": 2,
        "include_identity_for_reading": False,
    }
    tool.bind_config(lambda key, default: cfg.get(key, default))

    def fake_chat(base_url, model, system, user, schema, max_tokens,
                  temperature, timeout_s, reasoning_effort=None):
        return json.dumps(fake_llm("", "", schema, max_tokens, temperature, model))

    def fake_kev(base_url, model, state, questions, timeout_s):
        return {qid: {"noul": 0.95} for qid in questions}

    monkeypatch.setattr(vd, "chat_completion", fake_chat)
    monkeypatch.setattr(vd, "systemone", fake_kev)
    return cfg


def test_llm_fn_retries_truncated_with_reasoning_off(monkeypatch):
    calls = []

    def fake_chat(base_url, model, system, user, schema, max_tokens,
                  temperature, timeout_s, reasoning_effort=None):
        calls.append(reasoning_effort)
        if reasoning_effort is None:
            raise vd.LlmError("output_truncated", code="output_truncated")
        return json.dumps({"script": "ok"})

    monkeypatch.setattr(vd, "chat_completion", fake_chat)
    result = tool._llm_fn("http://127.0.0.1:8080", 5)(
        "system", "user", {}, 100, 0.3, "model"
    )
    assert result == {"script": "ok"}
    assert calls == [None, "none"]


def test_handler_defaults_to_skip(handler_env):
    result = json.loads(tool.handle_voice_design(REQUEST))
    assert result["status"] == "ok"
    assert result["verified"] is False
    assert result["verification"]["status"] == "skipped"


def test_handler_verify_true_runs(handler_env):
    result = json.loads(tool.handle_voice_design({**REQUEST, "verify": True}))
    assert result["status"] == "ok"
    assert result["verified"] is True
    assert result["verification"]["status"] == "pass"


def test_handler_config_on_verify_false_skips(handler_env):
    handler_env["verify_by_default"] = True
    result = json.loads(tool.handle_voice_design({**REQUEST, "verify": False}))
    assert result["status"] == "ok"
    assert result["verified"] is False
    assert result["verification"]["status"] == "skipped"


def test_handler_bad_args_do_not_raise(handler_env):
    result = json.loads(tool.handle_voice_design({}))
    assert result["status"] == "error"
    assert result["code"] == "invalid_request"


def test_handler_fixer_receives_character_card(handler_env, monkeypatch):
    seen = {}

    def fake_fix(base_url, model, timeout_s):
        def run(context):
            seen.update(context)
            return {"script": FIXED_SCRIPT}
        return run

    monkeypatch.setattr(tool, "_fix_fn", fake_fix)

    def failing_kev(base_url, model, state, questions, timeout_s):
        # Fail D4a only until the script carries the marker.
        if "waiting." not in (state.get("script") or ""):
            return kev_fail("D4a")(state, questions, model)
        return kev_all()(state, questions, model)

    monkeypatch.setattr(vd, "systemone", failing_kev)
    handler_env["verify_by_default"] = True
    result = json.loads(tool.handle_voice_design(REQUEST))
    assert result["status"] == "ok"
    assert result["verified"] is True
    assert seen["target"] == "script"
    request = seen["original"]["request"]
    assert request["character"]["name"] == "Ada"
    assert request["character"]["gender"] == "female"
    assert request["character"]["age"] == "30"
    assert request["character"]["ethnicity"] == "American"
    assert request["character"]["context"] == "a kitchen at dawn"
    assert request["character"]["emotion"] == ["curiosity"]
    assert "prompt" not in seen["original"]
    assert "meta" not in seen["original"]
    assert seen["max_tokens"] == 8000
    assert seen["feedback"]


def test_handler_missing_reading_is_hard_error(monkeypatch):
    monkeypatch.setattr(vd, "default_reading_text", lambda: "")
    result = json.loads(tool.handle_voice_design(
        {"type": "quality", "use_case": "reading"},
    ))
    assert result["status"] == "error"
    assert result["code"] == "missing_reading_text"


def test_fixer_prompt_includes_character_card_not_generation_prompt(handler_env, monkeypatch):
    seen = {}

    def fake_chat(base_url, model, system, user, schema, max_tokens,
                  temperature, timeout_s, reasoning_effort=None):
        seen["user"] = user
        seen["schema"] = schema
        seen["max_tokens"] = max_tokens
        seen["reasoning_effort"] = reasoning_effort
        return json.dumps({"script": FIXED_SCRIPT})

    monkeypatch.setattr(vd, "chat_completion", fake_chat)
    context = {
        "original": payload(),
        "feedback": ["The script does not express the requested emotion."],
        "failed": ["D4a"],
        "target": "script",
        "prompt": "ORIGINAL PROMPT",
        "max_tokens": 8000,
        "temperature": 0.3,
    }
    revision = tool._fix_fn("http://127.0.0.1:8080", "fix-model", 5)(context)
    assert revision == {"script": FIXED_SCRIPT}
    assert "ORIGINAL PROMPT" not in seen["user"]
    assert '"prompt"' not in seen["user"]
    assert '"meta"' not in seen["user"]
    assert "Character card" in seen["user"]
    assert "D4a" in seen["user"]
    assert "The script does not express the requested emotion." in seen["user"]
    assert '"request"' in seen["user"]
    assert '"identity"' in seen["user"]
    assert "script" in seen["user"]
    assert seen["max_tokens"] == 8000
    assert seen["reasoning_effort"] == "none"
    assert seen["schema"]["properties"]["script"]["type"] == "string"


def test_chat_completion_reasoning_effort_reaches_payload(monkeypatch):
    seen = {}

    def fake_post(url, payload, timeout_s):
        seen["payload"] = payload
        return {"choices": [{"message": {"content": "{}"},
                            "finish_reason": "stop"}]}

    monkeypatch.setattr(vd, "_post_json", fake_post)
    schema = {"type": "object", "properties": {}, "required": []}
    vd.chat_completion("http://x", "m", "s", "u", schema, 100, 0.3, 5)
    assert "reasoning_effort" not in seen["payload"]

    vd.chat_completion("http://x", "m", "s", "u", schema, 100, 0.3, 5,
                       reasoning_effort="none")
    assert seen["payload"]["reasoning_effort"] == "none"


def test_chat_completion_treats_length_finish_as_truncated(monkeypatch):
    def fake_post(url, payload, timeout_s):
        return {"choices": [{"message": {"content": '{"script": "partial'},
                            "finish_reason": "length"}]}

    monkeypatch.setattr(vd, "_post_json", fake_post)
    with pytest.raises(vd.LlmError) as excinfo:
        vd.chat_completion("http://x", "m", "s", "u", {}, 100, 0.3, 5)
    assert excinfo.value.code == "output_truncated"


def test_prompt_files_are_the_sources():
    assert set(vd.LLM_PROMPTS) >= {"description", "identity", "script", "fixer"}
    for step in ("description", "identity", "script", "fixer"):
        assert vd.LLM_PROMPTS[step]["system"].strip()
        assert vd.LLM_PROMPTS[step]["user"].strip()
    assert len(vd.DECISION_SPECS) == 21
    assert vd.DECISION_SPECS == vd.VER_PROMPTS["checks"]
    assert len(vd.VER_PROMPTS["auto_checks"]) == 6
    assert len(vd.VER_PROMPTS["sample_question_set"]["questions"]) == 82
    removed = {"D2b", "D4c", "N4", "N6"}
    assert not (removed & {spec["id"] for spec in vd.DECISION_SPECS})
    question_ids = vd.VER_PROMPTS["sample_question_set"]["questions"]
    assert not any(qid == removed_id or qid.startswith(removed_id + "__")
                  for removed_id in removed for qid in question_ids)
    llm_md = (vd.PROMPTS_DIR / "voice_design_llm_prompts.md").read_text(
        encoding="utf-8")
    assert "## Filled example" in llm_md
    for step in ("description", "identity", "script", "fixer"):
        assert f"## {step} / system" in llm_md
        assert f"## {step} / user" in llm_md
    assert "You write a one-sentence voice description" in \
        vd.LLM_PROMPTS["description"]["system"]
    assert "You write the linguistic identity" in \
        vd.LLM_PROMPTS["identity"]["system"]
    assert "You write a single-speaker spoken script" in \
        vd.LLM_PROMPTS["script"]["system"]
    assert "You revise a voice_design workflow JSON" in \
        vd.LLM_PROMPTS["fixer"]["system"]
    assert "@@SCHEMA@@" in vd.LLM_PROMPTS["description"]["system"]
    assert "@@TARGET@@" in vd.LLM_PROMPTS["fixer"]["user"]
    assert "@@CHARACTER_CARD@@" in vd.LLM_PROMPTS["fixer"]["user"]
    assert "@@PROMPT@@" not in vd.LLM_PROMPTS["fixer"]["user"]
    assert "@@ORIGINAL_JSON@@" not in vd.LLM_PROMPTS["fixer"]["user"]


def test_first_person_allows_language_use_phrases():
    assert not vd._has_first_person(
        "direct but curious; asks rather than tells, softening probes with "
        "qualifiers like 'kind of' or 'I wonder'"
    )
    assert vd._has_first_person("I want the room to feel quiet")


def test_d1c_skipped_for_single_emotion():
    spec = next(s for s in vd.DECISION_SPECS if s["id"] == "D1c")
    single = {"request": dict(REQUEST),
              "description": dict(DESCRIPTION),
              "script": SCRIPT}
    assert vd._applies(spec, single) is False
    multi = dict(DESCRIPTION, emotion=["curiosity", "resolve"])
    assert vd._applies(spec, {**single, "description": multi}) is True


def test_prompt_templates_render_without_placeholders():
    req = dict(REQUEST)
    desc = {"voice": "warm, dry", "text": "A warm, dry voice."}
    ident = {
        "vocabulary": "plain", "formality": "casual", "directness": "honest",
        "expressiveness": "restrained", "fluency": "fluid",
        "sentence_habits": "short declaratives", "verbal_habits": "none",
        "humour": "dry", "communication_style": "pragmatic",
        "social_adaptation": "direct", "summary": "Pragmatic.",
    }
    rendered = [
        vd._description_system("both"),
        vd._description_user(req, vd.description_llm_schema("both")),
        vd._identity_system(),
        vd._identity_user(desc, req, vd.identity_llm_schema()),
        vd._script_system(req, desc),
        vd._script_user(desc, ident, req, vd.script_llm_schema()),
    ]
    assert all("@@" not in text for text in rendered)
    assert all(text.strip() for text in rendered)


def test_fixer_prompt_comes_from_prompt_file(monkeypatch):
    seen = {}

    def fake_chat(base_url, model, system, user, schema, max_tokens,
                  temperature, timeout_s, reasoning_effort=None):
        seen["user"] = user
        seen["reasoning_effort"] = reasoning_effort
        return json.dumps({"script": FIXED_SCRIPT})

    monkeypatch.setattr(vd, "chat_completion", fake_chat)
    monkeypatch.setitem(
        vd.LLM_PROMPTS["fixer"], "user",
        "SENTINEL @@TARGET@@ @@FAILED@@ @@FEEDBACK@@ @@CHARACTER_CARD@@",
    )
    context = {
        "original": payload(),
        "feedback": ["The script does not express the requested emotion."],
        "failed": ["D4a"],
        "target": "script",
        "prompt": "ORIGINAL PROMPT",
        "max_tokens": 8000,
        "temperature": 0.3,
    }
    tool._fix_fn("http://127.0.0.1:8080", "fix-model", 5)(context)
    assert "SENTINEL" in seen["user"]
    assert "@@" not in seen["user"]
    assert "ORIGINAL PROMPT" not in seen["user"]
    assert "I keep the kitchen light on" in seen["user"]