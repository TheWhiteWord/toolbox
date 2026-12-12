"""Checks for web/save — `python tests/test_save.py`.
No network and no Hermes: every target lives in a temporary directory and
the config resolver is either unbound or stubbed.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolbox.web import save, tool  # noqa: E402

MANIFEST = Path(__file__).resolve().parents[1] / "toolbox/web/plugin.yaml"
STAMP_NOW = 1765000000.0  # fixed clock, so derived names are predictable


def test_writes_content_verbatim():
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "notes.md"
        body = "# Title\n\n- one\tindented\nno trailing newline, accents: perché"
        out = save.write(str(target), body)
        assert Path(out["path"]) == target
        assert target.read_text(encoding="utf-8") == body
        assert out["chars"] == len(body)
        assert out["bytes"] == len(body.encode("utf-8"))


def test_line_endings_are_not_translated():
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "crlf.txt"
        save.write(str(target), "a\r\nb\n")
        assert target.read_bytes() == b"a\r\nb\n"


def test_full_path_is_used_as_given_and_parents_created():
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "deep" / "er" / "report.json"
        out = save.write(str(target), '{"a": 1}')
        assert Path(out["path"]) == target
        assert target.exists()


def test_a_json_document_stays_parseable():
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "results.json"
        body = json.dumps({"results": [{"title": "A"}]}, indent=2)
        save.write(str(target), body)
        written = target.read_text(encoding="utf-8")
        assert json.loads(written) == {"results": [{"title": "A"}]}
        assert written == body  # no envelope glued onto the document


def test_directory_target_derives_a_name():
    with tempfile.TemporaryDirectory() as tmp:
        out = save.write(str(Path(tmp)) + "/", "x", extension="json", now=STAMP_NOW)
        path = Path(out["path"])
        assert path.parent == Path(tmp)
        assert path.name == save._derived_name("json", STAMP_NOW)
        assert path.suffix == ".json" and path.exists()
        # An existing directory needs no trailing separator.
        out = save.write(tmp, "x", now=STAMP_NOW)
        assert Path(out["path"]).parent == Path(tmp)


def test_a_relative_target_lands_in_the_default_dir():
    with tempfile.TemporaryDirectory() as tmp:
        saves = Path(tmp) / "saves"
        cwd = Path.cwd()
        try:
            os.chdir(tmp)  # prove nothing lands in the working directory
            out = save.write("report.md", "x", default_dir=str(saves))
            assert Path(out["path"]) == saves / "report.md"
            assert (saves / "report.md").exists()
            assert not (Path(tmp) / "report.md").exists()

            out = save.write("notes/2026/q1.md", "x", default_dir=str(saves))
            assert Path(out["path"]) == saves / "notes" / "2026" / "q1.md"
            assert (saves / "notes" / "2026" / "q1.md").exists()
        finally:
            os.chdir(cwd)


def test_a_relative_target_without_a_default_dir_stays_relative():
    # The fallback for direct callers that pass no default directory.
    assert save.resolve("x.md", default_dir="") == Path("x.md")


def test_empty_target_lands_in_the_default_dir():
    with tempfile.TemporaryDirectory() as tmp:
        out = save.write(None, "x", default_dir=tmp, now=STAMP_NOW)
        path = Path(out["path"])
        assert path.parent == Path(tmp)
        assert path.name == f"research-{time.strftime('%Y%m%d-%H%M%S', time.localtime(STAMP_NOW))}.md"


def test_no_target_and_no_default_dir_is_an_error():
    try:
        save.write(None, "x", default_dir="")
        raise AssertionError("expected SaveError")
    except save.SaveError as exc:
        assert "default directory" in str(exc)


def test_existing_file_is_refused_until_overwrite():
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "keep.md"
        save.write(str(target), "first")
        try:
            save.write(str(target), "second")
            raise AssertionError("expected SaveError")
        except save.SaveError as exc:
            assert "already exists" in str(exc)
        assert target.read_text(encoding="utf-8") == "first"
        save.write(str(target), "second", overwrite=True)
        assert target.read_text(encoding="utf-8") == "second"


def test_empty_content_is_refused():
    with tempfile.TemporaryDirectory() as tmp:
        for body in ("", "   \n\t"):
            try:
                save.write(str(Path(tmp) / "x.md"), body)
                raise AssertionError("expected SaveError")
            except save.SaveError as exc:
                assert "empty" in str(exc)
        assert not (Path(tmp) / "x.md").exists()


def test_over_the_cap_refuses_instead_of_truncating():
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "big.md"
        body = "x" * (save.MAX_CONTENT_CHARS + 1)
        try:
            save.write(str(target), body)
            raise AssertionError("expected SaveError")
        except save.SaveError as exc:
            assert str(save.MAX_CONTENT_CHARS) in str(exc)
        assert not target.exists()


def test_unknown_format_is_refused():
    with tempfile.TemporaryDirectory() as tmp:
        try:
            save.write(str(Path(tmp)) + "/", "x", extension="pdf")
            raise AssertionError("expected SaveError")
        except save.SaveError as exc:
            assert "unknown format" in str(exc)
        # Documented aliases, and the dot is optional.
        assert save._extension("markdown") == "md"
        assert save._extension(".TXT") == "txt"


def test_tilde_expands():
    with tempfile.TemporaryDirectory() as tmp:
        saved = os.environ.get("HOME")
        os.environ["HOME"] = tmp
        try:
            out = save.write("~/research.md", "x")
            assert Path(out["path"]) == Path(tmp) / "research.md"
            assert (Path(tmp) / "research.md").exists()
        finally:
            if saved is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = saved


def test_handler_returns_a_path_envelope():
    saved = tool._config
    with tempfile.TemporaryDirectory() as tmp:
        try:
            tool._config = lambda: {"save_dir": tmp}
            out = json.loads(tool.handle_save(
                {"path": str(Path(tmp) / "a.md"), "content": "hi"}))
            assert out["path"].endswith("a.md")
            assert out["chars"] == 2 and out["bytes"] == 2
        finally:
            tool._config = saved


def test_handler_reports_failures_as_error_json():
    saved = tool._config
    with tempfile.TemporaryDirectory() as tmp:
        try:
            tool._config = lambda: {"save_dir": tmp}
            assert "empty" in json.loads(tool.handle_save({}))["error"]
            out = json.loads(tool.handle_save(
                {"content": "x", "path": tmp, "format": "pdf"}))
            assert "unknown format" in out["error"]
            assert json.loads(tool.handle_save(
                {"content": {"not": "a string"}}))["error"]
        finally:
            tool._config = saved


def test_config_defaults_and_save_dir():
    saved = tool._CONFIG_GETTER
    try:
        tool.bind_config(None)
        cfg = tool._config()
        # Derived from Path.home() at call time, never a hardcoded literal.
        assert cfg["save_dir"] == str(Path.home() / "Documents" / "toolbox-web")

        tool.bind_config(lambda key, default: {"save_dir": "~/elsewhere"}.get(key, default))
        assert tool._config()["save_dir"] == str(Path.home() / "elsewhere")

        tool.bind_config(lambda key, default: {"save_dir": ""}.get(key, default))
        assert tool._config()["save_dir"].endswith("toolbox-web")
    finally:
        tool.bind_config(saved)


def test_manifest_and_schema_agree():
    manifest = yaml.safe_load(MANIFEST.read_text())
    assert "web_save" in manifest["provides_tools"]
    schema = manifest["config_schema"]
    assert schema["save_dir"]["type"] == "str"
    # The tilde form is what the settings form shows. It expands per call, so
    # it follows the running user and no absolute home path is baked in.
    assert schema["save_dir"]["default"] == "~/Documents/toolbox-web"
    assert schema["screenshot_dir"]["default"] == "~/Pictures/toolbox-web"
    assert Path(schema["save_dir"]["default"]).expanduser() == Path(tool.default_save_dir())
    assert (Path(schema["screenshot_dir"]["default"]).expanduser()
            == Path(tool.default_screenshot_dir()))
    assert tool.SCHEMA_SAVE["name"] == "web_save"
    assert tool.SCHEMA_SAVE["parameters"]["required"] == ["content"]
    assert tool.SCHEMA_SAVE["parameters"]["properties"]["format"]["enum"] == list(
        save.EXTENSIONS)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
