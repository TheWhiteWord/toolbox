"""Tests for the voice_design verification loop and handler (injectable fakes)."""

from __future__ import annotations

import json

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
    "emotion": "curiosity",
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
            out["emotion"] = "curiosity"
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
    assert "D4a" in context["failed"]
    assert context["feedback"]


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
                  temperature, timeout_s):
        return json.dumps(fake_llm("", "", schema, max_tokens, temperature, model))

    def fake_kev(base_url, model, state, questions, timeout_s):
        return {qid: {"noul": 0.95} for qid in questions}

    monkeypatch.setattr(vd, "chat_completion", fake_chat)
    monkeypatch.setattr(vd, "systemone", fake_kev)
    return cfg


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


def test_handler_fixer_receives_full_json(handler_env, monkeypatch):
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
    assert seen["original"]["request"] == REQUEST
    assert seen["feedback"]


def test_handler_missing_reading_is_hard_error(monkeypatch):
    monkeypatch.setattr(vd, "default_reading_text", lambda: "")
    result = json.loads(tool.handle_voice_design(
        {"type": "quality", "use_case": "reading"},
    ))
    assert result["status"] == "error"
    assert result["code"] == "missing_reading_text"


def test_fixer_prompt_includes_full_json(handler_env, monkeypatch):
    seen = {}

    def fake_chat(base_url, model, system, user, schema, max_tokens,
                  temperature, timeout_s):
        seen["user"] = user
        seen["schema"] = schema
        return json.dumps({"script": FIXED_SCRIPT})

    monkeypatch.setattr(vd, "chat_completion", fake_chat)
    context = {
        "original": payload(),
        "feedback": ["The script does not express the requested emotion."],
        "failed": ["D4a"],
        "target": "script",
        "prompt": "ORIGINAL PROMPT",
        "max_tokens": 4000,
        "temperature": 0.3,
    }
    revision = tool._fix_fn("http://127.0.0.1:8080", "fix-model", 5)(context)
    assert revision == {"script": FIXED_SCRIPT}
    assert "ORIGINAL PROMPT" in seen["user"]
    assert "D4a" in seen["user"]
    assert "The script does not express the requested emotion." in seen["user"]
    assert '"request"' in seen["user"]
    assert '"identity"' in seen["user"]
    assert "script" in seen["user"]
    assert seen["schema"]["properties"]["script"]["type"] == "string"


def test_prompt_files_are_the_sources():
    assert set(vd.LLM_PROMPTS) >= {"description", "identity", "script", "fixer"}
    for step in ("description", "identity", "script", "fixer"):
        assert vd.LLM_PROMPTS[step]["system"].strip()
        assert vd.LLM_PROMPTS[step]["user"].strip()
    assert len(vd.DECISION_SPECS) == 25
    assert vd.DECISION_SPECS == vd.VER_PROMPTS["checks"]
    assert len(vd.VER_PROMPTS["auto_checks"]) == 6
    assert len(vd.VER_PROMPTS["sample_question_set"]["questions"]) == 102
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
                  temperature, timeout_s):
        seen["user"] = user
        return json.dumps({"script": FIXED_SCRIPT})

    monkeypatch.setattr(vd, "chat_completion", fake_chat)
    monkeypatch.setitem(
        vd.LLM_PROMPTS["fixer"], "user",
        "SENTINEL @@TARGET@@ @@FAILED@@ @@FEEDBACK@@ @@PROMPT@@ @@ORIGINAL_JSON@@",
    )
    context = {
        "original": payload(),
        "feedback": ["The script does not express the requested emotion."],
        "failed": ["D4a"],
        "target": "script",
        "prompt": "ORIGINAL PROMPT",
        "max_tokens": 4000,
        "temperature": 0.3,
    }
    tool._fix_fn("http://127.0.0.1:8080", "fix-model", 5)(context)
    assert "SENTINEL" in seen["user"]
    assert "@@" not in seen["user"]
    assert "ORIGINAL PROMPT" in seen["user"]