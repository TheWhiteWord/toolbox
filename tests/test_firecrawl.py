"""Checks for the web/firecrawl category — `python tests/test_firecrawl.py`.
No Hermes, no network: HTTP is a stubbed _request; the poll loop runs on
patched clock functions."""
from __future__ import annotations

import base64
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolbox.web import firecrawl  # noqa: E402
from toolbox.web import tool  # noqa: E402


def _png() -> bytes:
    return b"\x89PNG" + b"0" * 16


def _data_uri() -> str:
    return "data:image/png;base64," + base64.b64encode(_png()).decode()


def _doc(url="https://x.example/a", markdown="# Page", **extra):
    doc = {
        "markdown": markdown,
        "metadata": {"sourceURL": url, "url": url, "statusCode": 200,
                     "engine": "local-fetch", "title": "A page"},
        "source": "local",
    }
    doc.update(extra)
    return doc


class _Scripted:
    """_request stub: callables keyed by (path); each returns a dict or
    raises. Records every call for assertions."""

    def __init__(self):
        self.calls = []
        self.routes = {}

    def __call__(self, base_url, path, payload, timeout):
        self.calls.append({"path": path, "payload": payload})
        for key, fn in self.routes.items():
            if path == key or (callable(key) and key(path)):
                return fn(payload)
        raise AssertionError(f"unexpected request to {path}")


def _with_stub(routes, fn, patch_clock=True):
    saved_req = firecrawl._request
    stub = _Scripted()
    stub.routes = routes
    firecrawl._request = stub
    saved = (firecrawl._sleep, firecrawl._monotonic)
    if patch_clock:
        firecrawl._sleep = lambda s: None
        ticks = iter([])
        firecrawl._monotonic = lambda: next(ticks, 0.0)
    try:
        return fn(stub)
    finally:
        firecrawl._request = saved_req
        firecrawl._sleep, firecrawl._monotonic = saved


def _expect_error(fn, *fragments):
    try:
        fn()
    except firecrawl.FirecrawlError as exc:
        for fragment in fragments:
            assert fragment in str(exc), (fragment, str(exc))
        return
    raise AssertionError("expected FirecrawlError")


# --- scrape --------------------------------------------------------------------

def test_scrape_sends_defaults_and_prunes():
    def run(stub):
        firecrawl.scrape("http://x", "https://x.example/a")
        sent = stub.calls[0]["payload"]
        assert sent == {"url": "https://x.example/a", "formats": ["markdown"],
                        "onlyMainContent": True}
    _with_stub({"/v2/scrape": lambda p: {"success": True, "data": _doc()}}, run)


def test_scrape_surfaces_page_facts_and_warning():
    doc = _doc(engine="local-browser", warning="slow page", html="<p>x</p>")
    doc["metadata"]["statusCode"] = 404
    doc["metadata"]["engine"] = "local-browser"

    def run(stub):
        page = firecrawl.scrape("http://x", "https://x.example/a")
        assert page["status_code"] == 404
        assert page["engine"] == "local-browser"
        assert page["url"] == "https://x.example/a"
        assert page["markdown"] == "# Page"
        assert page["html"] == "<p>x</p>"
        assert page["warning"] == "slow page"
        assert "metadata" not in page and "source" not in page
    _with_stub({"/v2/scrape": lambda p: {"success": True, "data": doc}}, run)


def test_scrape_screenshot_saved_to_file():
    tmp = tempfile.mkdtemp()
    def run(stub):
        doc = _doc(screenshot=_data_uri())
        page = firecrawl.scrape("http://x", "https://x.example/deep/path",
                                formats=["markdown", "screenshot"],
                                screenshot_dir=tmp)
        path = Path(page["screenshot"])
        assert path.exists() and path.read_bytes() == _png()
        assert path.parent == Path(tmp)
        assert "data:" not in json.dumps(page)
    _with_stub({"/v2/scrape": lambda p: {"success": True, "data": _doc(screenshot=_data_uri())}}, run)


def test_scrape_screenshot_without_dir_warns():
    def run(stub):
        page = firecrawl.scrape("http://x", "https://x.example/a",
                                formats=["screenshot"])
        assert "screenshot" not in page
        assert "no output directory" in page["warning"]
    _with_stub({"/v2/scrape": lambda p: {"success": True, "data": _doc(screenshot=_data_uri())}}, run)


def test_scrape_rejects_bad_format_and_empty_url():
    _expect_error(lambda: firecrawl.scrape("http://x", "u", formats=["pdf"]),
                  "unknown format", "pdf")
    _expect_error(lambda: firecrawl.scrape("http://x", "  "), "empty url")


# --- map -----------------------------------------------------------------------

def test_map_prunes_links_and_passes_filters():
    def run(stub):
        firecrawl.map_site("http://x", "https://x.example", search="docs", limit=5,
                           include_subdomains=True)
        sent = stub.calls[0]["payload"]
        assert sent == {"url": "https://x.example", "search": "docs",
                        "limit": 5, "includeSubdomains": True}
        out = firecrawl.map_site("http://x", "https://x.example", limit=2)
        assert out["links"] == ["https://x.example/a", "https://x.example/b"]
        assert out["returned"] == 2
    _with_stub({"/v2/map": lambda p: {"success": True, "links": [
        {"url": "https://x.example/a"}, {"url": "https://x.example/b"}, {"url": None}]}}, run)


# --- crawl / batch (job polling) --------------------------------------------------

def test_crawl_starts_with_right_payload_and_polls():
    poll_states = [
        {"success": True, "status": "scraping", "total": 0, "completed": 0,
         "data": [], "errors": []},
        {"success": True, "status": "completed", "total": 2, "completed": 2,
         "data": [_doc(), _doc(url="https://x.example/b")], "errors": []},
    ]

    def run(stub):
        out = firecrawl.crawl("http://x", "https://x.example", limit=2, max_depth=1)
        sent = stub.calls[0]
        assert sent["path"] == "/v2/crawl"
        assert sent["payload"]["limit"] == 2
        assert sent["payload"]["maxDiscoveryDepth"] == 1
        assert sent["payload"]["scrapeOptions"]["formats"] == ["markdown"]
        assert [c["path"] for c in stub.calls[1:]] == ["/v2/crawl/job-1", "/v2/crawl/job-1"]
        assert out["status"] == "completed" and out["job_id"] == "job-1"
        assert len(out["pages"]) == 2
        assert out["pages"][1]["url"] == "https://x.example/b"
    _with_stub({
        "/v2/crawl": lambda p: {"success": True, "id": "job-1"},
        "/v2/crawl/job-1": lambda p: poll_states.pop(0),
    }, run)


def test_crawl_resume_by_job_id_only_polls():
    def run(stub):
        out = firecrawl.crawl("http://x", job_id="job-9")
        assert [c["path"] for c in stub.calls] == ["/v2/crawl/job-9"]
        assert stub.calls[0]["payload"] is None
        assert out["status"] == "completed" and out["job_id"] == "job-9"
        assert len(out["pages"]) == 1
    _with_stub({
        "/v2/crawl/job-9": lambda p: {"success": True, "status": "completed",
                                      "total": 1, "completed": 1,
                                      "data": [_doc()], "errors": []},
    }, run)


def test_crawl_deadline_returns_partial_with_resume_hint():
    def always_scraping(payload):
        return {"success": True, "status": "scraping", "total": 5,
                "completed": 1, "data": [_doc()], "errors": []}

    ticks = iter([0.0, 1000.0, 2000.0, 10_000.0, 20_000.0, 30_000.0, 40_000.0])
    saved_req, saved_mono = firecrawl._request, firecrawl._monotonic
    firecrawl._request = lambda b, p, pl, t: (
        {"success": True, "id": "slow"} if pl else always_scraping(pl))
    firecrawl._monotonic = lambda: next(ticks, 100_000.0)
    firecrawl._sleep = lambda s: None
    try:
        out = firecrawl.crawl("http://x", "https://x.example", deadline=300.0)
        assert out["status"] == "scraping"
        assert out["job_id"] == "slow"
        assert "Re-call with job_id" in out["hint"]
        assert out["pages"][0]["url"] == "https://x.example/a"
    finally:
        firecrawl._request, firecrawl._monotonic = saved_req, saved_mono


def test_batch_posts_urls_and_keeps_errors():
    def run(stub):
        firecrawl._sleep = lambda s: None
        out = firecrawl.batch_scrape("http://x", ["https://a.example", "https://b.example"],
                                     formats=["markdown"])
        sent = stub.calls[0]["payload"]
        assert sent["urls"] == ["https://a.example", "https://b.example"]
        assert sent["formats"] == ["markdown"]
        assert out["status"] == "completed"
        assert out["errors"] == [{"url": "https://b.example", "error": "boom", "code": "X"}]
        assert len(out["pages"]) == 1
    _with_stub({
        "/v2/batch/scrape": lambda p: {"success": True, "id": "batch-1"},
        "/v2/batch/scrape/batch-1": lambda p: {
            "success": True, "status": "completed", "total": 2, "completed": 1,
            "data": [_doc()], "errors": [{"url": "https://b.example", "error": "boom", "code": "X"}]},
    }, run)


def test_batch_rejects_screenshot_and_empty_list():
    _expect_error(lambda: firecrawl.batch_scrape("http://x", ["https://a.example"],
                                                  formats=["screenshot"]),
                  "unknown format")
    _expect_error(lambda: firecrawl.batch_scrape("http://x", []),
                  "empty url list")


# --- slug + handlers -------------------------------------------------------------

def test_slugify():
    assert firecrawl._slugify("https://Example.com/A/B?x=1") == "example-com-a-b"
    assert firecrawl._slugify("notaurl") == "notaurl"


def test_handler_error_json_and_scrape_save():
    saved = (tool._config, firecrawl._request)
    tmp = tempfile.mkdtemp()
    tool._config = lambda: {"searxng_url": "http://x", "firecrawl_url": "http://x",
                            "screenshot_dir": tmp}
    firecrawl._request = lambda b, p, pl, t: {"success": False, "code": "BAD_REQUEST",
                                              "error": "The 'url' field is required."}
    try:
        out = json.loads(tool.handle_scrape({"url": ""}))
        assert "url" in out["error"]
        firecrawl._request = lambda b, p, pl, t: {"success": True, "data": _doc()}
        out = json.loads(tool.handle_scrape({"url": "https://x.example/a"}))
        assert out["markdown"] == "# Page"
    finally:
        tool._config, firecrawl._request = saved


def test_schemas_wellformed():
    for schema in (tool.SCHEMA_SCRAPE, tool.SCHEMA_MAP, tool.SCHEMA_CRAWL, tool.SCHEMA_BATCH):
        assert schema["name"] and schema["description"]
        props = schema["parameters"]["properties"]
        assert all(p.get("description") for p in props.values())
    assert tool.SCHEMA_SCRAPE["parameters"]["required"] == ["url"]
    assert tool.SCHEMA_CRAWL["parameters"]["required"] == []  # url or job_id


def test_handler_passes_and_clamps_job_deadline():
    saved = (tool._config, firecrawl.crawl)
    seen = {}

    def fake_crawl(base, url=None, **kwargs):
        seen.update(kwargs)
        return {"status": "scraping", "job_id": "j1", "pages": []}

    try:
        firecrawl.crawl = fake_crawl
        tool._config = lambda: {"firecrawl_url": "http://x", "screenshot_dir": "/tmp",
                                "job_deadline_s": 240, "max_chars": 100}
        out = json.loads(tool.handle_crawl({"url": "https://x.example"}))
        assert seen["deadline"] == 240.0
        assert "deadline_clamped" not in out

        tool._config = lambda: {"firecrawl_url": "http://x", "screenshot_dir": "/tmp",
                                "job_deadline_s": 9999, "max_chars": 100}
        out = json.loads(tool.handle_crawl({"url": "https://x.example"}))
        assert seen["deadline"] == tool.MAX_JOB_DEADLINE_S
        assert out["deadline_clamped"] is True
        assert tool.MAX_JOB_DEADLINE_S < 420  # executor ceiling
    finally:
        tool._config, firecrawl.crawl = saved


def test_handler_scrape_applies_view():
    saved = tool._config, firecrawl._request
    page = "# Tasks\n\nIntro.\n\n## Cancel\n\nCall `task.cancel()` to cancel.\n"
    tool._config = lambda: {"firecrawl_url": "http://x", "screenshot_dir": "/tmp",
                            "max_chars": 12000}
    firecrawl._request = lambda b, p, pl, t: {"success": True,
                                              "data": _doc(markdown=page)}
    try:
        out = json.loads(tool.handle_scrape({"url": "https://x.example/a",
                                             "focus": "cancel"}))
        assert out["view"] == "focus"
        assert "task.cancel()" in out["passages"][0]["text"]
        assert "markdown" not in out

        out = json.loads(tool.handle_scrape({"url": "https://x.example/a",
                                             "toc": True}))
        assert out["view"] == "toc" and out["returned"] == 2

        out = json.loads(tool.handle_scrape({"url": "https://x.example/a"}))
        assert out["markdown"].startswith("# Tasks")
        assert out["truncated"] is False
    finally:
        tool._config, firecrawl._request = saved


def test_handler_rejects_conflicting_views_as_error_json():
    saved = tool._config, firecrawl._request
    tool._config = lambda: {"firecrawl_url": "http://x", "screenshot_dir": "/tmp",
                            "max_chars": 12000}
    firecrawl._request = lambda b, p, pl, t: {"success": True,
                                              "data": _doc(markdown="# A\n\nb\n")}
    try:
        out = json.loads(tool.handle_scrape({"url": "https://x.example/a",
                                             "focus": "b", "toc": True}))
        assert "cannot be combined" in out["error"]
    finally:
        tool._config, firecrawl._request = saved


def test_config_resolves_without_hermes():
    saved = tool._CONFIG_GETTER
    try:
        tool.bind_config(None)
        cfg = tool._config()
        assert cfg["searxng_url"].startswith("http://")
        assert cfg["screenshot_dir"].endswith("toolbox-web")
        assert cfg["job_deadline_s"] > 0 and cfg["max_chars"] > 0

        tool.bind_config(lambda key, default: {"max_chars": "not a number",
                                               "screenshot_dir": ""}.get(key, default))
        cfg = tool._config()
        assert cfg["max_chars"] == tool.DEFAULT_MAX_CHARS  # coerced, not crashed
        # Derived from Path.home() at call time, never a hardcoded literal.
        assert cfg["screenshot_dir"] == str(Path.home() / "Pictures" / "toolbox-web")

        # The manifest default is the "~" form; it expands per call too.
        tool.bind_config(lambda key, default: {"screenshot_dir":
                                               "~/Pictures/toolbox-web"}.get(key, default))
        assert tool._config()["screenshot_dir"] == str(
            Path.home() / "Pictures" / "toolbox-web")
    finally:
        tool.bind_config(saved)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
