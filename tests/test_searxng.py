"""Checks for the web/searxng category — `python tests/test_searxng.py`.
No Hermes, no network: the HTTP path is a stubbed _get_json in the one
place it matters (validation, pruning, and payload shape are exercised
through the operations)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolbox.web import searxng  # noqa: E402
from toolbox.web import tool  # noqa: E402


FAKE_CONFIG = {
    "version": "test-1",
    "locales": {"en": "English", "it": "Italian"},
    "engines": [
        {"name": "duckduckgo", "enabled": True, "categories": ["general"],
         "shortcut": "ddg", "paging": True, "time_range_support": True,
         "language_support": True},
        {"name": "bing", "enabled": True, "categories": ["general", "web"],
         "shortcut": "bi", "paging": True, "time_range_support": False,
         "language_support": False},
        {"name": "wikipedia", "enabled": True, "categories": ["general"],
         "shortcut": "wp", "paging": False, "time_range_support": False,
         "language_support": True},
        {"name": "dead engine", "enabled": False, "categories": ["general"],
         "shortcut": "de", "paging": True, "time_range_support": False,
         "language_support": False},
    ],
}


def _fake_search_response(n=3, with_infobox=True):
    rows = [
        {"title": f"Result {i}", "url": f"https://x.example/{i}",
         "content": f"snippet {i}", "category": "general",
         "engines": ["duckduckgo"], "score": 1.234 + i, "thumbnail": "",
         "img_src": "", "publishedDate": None, "template": "default.html",
         "positions": [i], "open_group": False}
        for i in range(1, n + 1)
    ]
    data = {"query": "q", "results": rows, "answers": [],
            "corrections": [], "suggestions": [],
            "unresponsive_engines": [["dead engine", "timeout"]]}
    if with_infobox:
        data["infoboxes"] = [{
            "infobox": "Test Entity", "content": "A summary.",
            "img_src": "https://img", "urls": [{"title": "Wikipedia",
                                                "url": "https://en.w.org/T"}],
            "attributes": [{"label": "Field", "value": "V", "empty": ""}],
            "template": "default.html", "score": 0,
        }]
    return data


class _Stub:
    """Record-and-reply _get_json: no network, params captured."""

    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def __call__(self, base_url, path, params, timeout=searxng._TIMEOUT):
        self.calls.append({"path": path, "params": params})
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def _with_stubs(monkey_fetch=None, reply=None, fn=None):
    """Run fn() with _get_json and cached_config stubbed; restore after."""
    saved = (searxng._get_json, searxng.cached_config)
    stub = _Stub(reply if not isinstance(reply, Exception) else reply)
    searxng._get_json = stub
    searxng.cached_config = monkey_fetch or (lambda base_url, time_now=None: FAKE_CONFIG)
    try:
        return fn(stub) if fn else stub
    finally:
        searxng._get_json, searxng.cached_config = saved


def _expect_error(fn, *fragments):
    saved = searxng.cached_config
    searxng.cached_config = lambda base_url, time_now=None: FAKE_CONFIG
    try:
        fn()
    except searxng.SearxngError as exc:
        for fragment in fragments:
            assert fragment in str(exc), (fragment, str(exc))
        return
    finally:
        searxng.cached_config = saved
    raise AssertionError("expected SearxngError")


# --- validation ----------------------------------------------------------------

def test_search_rejects_empty_query():
    _expect_error(lambda: searxng.search("http://x", "  "),
                  "empty query")


def test_search_rejects_unknown_category():
    _expect_error(lambda: searxng.search("http://x", "q", categories="newz"),
                  "unknown category", "Available:", "general")


def test_search_rejects_unknown_engine():
    _expect_error(lambda: searxng.search("http://x", "q", engines="googl"),
                  "unknown engine", "duckduckgo")


def test_summary_engine_redirects_to_entity():
    _expect_error(lambda: searxng.search("http://x", "q", engines="wikipedia"),
                  "entity-summary", "searxng_entity")


def test_search_rejects_bad_time_range():
    _expect_error(lambda: searxng.search("http://x", "q", time_range="hour"),
                  "time_range", "day")


def test_search_rejects_bad_safesearch():
    _expect_error(lambda: searxng.search("http://x", "q", safesearch=3),
                  "safesearch")


def test_search_rejects_disabled_engine():
    _expect_error(lambda: searxng.search("http://x", "q", engines="dead engine"),
                  "unknown engine", "dead engine")


# --- search payload -------------------------------------------------------------

def test_search_prunes_rows_and_slices():
    def run(stub):
        payload = searxng.search("http://x", "q", limit=2)
        assert payload["returned"] == 2
        assert payload["total_on_page"] == 3
        assert payload["truncated"] is True
        row = payload["results"][0]
        assert set(row) == {"title", "url", "content", "category",
                            "engines", "score"}
        assert row["score"] == 2.23  # rounded to 2 decimals
        assert payload["unresponsive_engines"] == [
            {"engine": "dead engine", "reason": "timeout"}]
        assert payload["entity_summary"][0]["infobox"] == "Test Entity"
        attrs = payload["entity_summary"][0]["attributes"]
        assert attrs == [{"label": "Field", "value": "V"}]  # empties dropped
        return payload
    _with_stubs(reply=_fake_search_response(), fn=run)


def test_search_applies_params_and_omits_absent():
    def run(stub):
        searxng.search("http://x", "q", categories="general,web",
                       engines="duckduckgo", time_range="week",
                       pageno=2, language="it", safesearch=1)
        sent = stub.calls[0]["params"]
        assert sent["categories"] == "general,web"
        assert sent["engines"] == "duckduckgo"
        assert sent["time_range"] == "week"
        assert sent["pageno"] == 2
        assert sent["language"] == "it"
        assert sent["safesearch"] == 1
        # defaults carry no filter params at all
        stub.calls.clear()
        searxng.search("http://x", "q")
        sent = stub.calls[0]["params"]
        assert set(sent) == {"q", "format", "pageno"}
    _with_stubs(reply=_fake_search_response(), fn=run)


def test_search_entity_summary_omitted_when_absent():
    def run(stub):
        payload = searxng.search("http://x", "q")
        assert "entity_summary" not in payload
    _with_stubs(reply=_fake_search_response(with_infobox=False), fn=run)


# --- entity / suggest / catalog -------------------------------------------------

def test_entity_matched():
    def run(stub):
        payload = searxng.entity("http://x", "Test Entity")
        assert payload["matched"] is True
        assert payload["summaries"][0]["urls"] == [
            {"title": "Wikipedia", "url": "https://en.w.org/T"}]
        assert stub.calls[0]["params"]["engines"] == "wikipedia,wikidata"
    _with_stubs(reply=_fake_search_response(), fn=run)


def test_entity_unmatched_is_clean():
    def run(stub):
        payload = searxng.entity("http://x", "nothing here")
        assert payload["matched"] is False
        assert "searxng_search" in payload["hint"]
    _with_stubs(reply=_fake_search_response(with_infobox=False), fn=run)


def test_suggest_parses_shape():
    def run(stub):
        payload = searxng.suggest("http://x", "pyth")
        assert payload["suggestions"] == ["python", "python asyncio"]
    _with_stubs(reply=["pyth", ["python", "python asyncio"], [], [], {}], fn=run)


def test_catalog_lists_enabled_with_flags():
    def run(stub):
        cat = searxng.catalog("http://x")
        assert cat["version"] == "test-1"
        # categories with at least one enabled engine only
        assert set(cat["categories"]) == {"general", "web"}
        names = [e["name"] for e in cat["engines"]]
        assert names == ["bing", "duckduckgo", "wikipedia"]  # sorted, enabled only
        wp = cat["engines"][2]
        assert wp["summary_engine"] is True
        assert wp["language"] is True and wp["paging"] is False
    _with_stubs(fn=run)


def test_catalog_include_disabled():
    def run(stub):
        cat = searxng.catalog("http://x", include_disabled=True)
        names = [e["name"] for e in cat["engines"]]
        assert "dead engine" in names
        dead = [e for e in cat["engines"] if e["name"] == "dead engine"][0]
        assert dead["enabled"] is False
    _with_stubs(fn=run)


# --- config cache ----------------------------------------------------------------

def test_cached_config_ttl():
    saved = searxng.fetch_config
    fetched = {"count": 0}

    def fake_fetch(base_url, timeout=searxng._CONFIG_TIMEOUT):
        fetched["count"] += 1
        return FAKE_CONFIG

    searxng.fetch_config = fake_fetch
    try:
        searxng._CONFIG_CACHE.clear()
        searxng.cached_config("http://x", time_now=1000.0)
        searxng.cached_config("http://x", time_now=1000.0 + searxng.CONFIG_TTL - 1)
        assert fetched["count"] == 1  # within TTL: cached
        searxng.cached_config("http://x", time_now=1000.0 + searxng.CONFIG_TTL + 1)
        assert fetched["count"] == 2  # expired: refetched
    finally:
        searxng.fetch_config = saved
        searxng._CONFIG_CACHE.clear()


# --- handlers (plugin layer) ------------------------------------------------------

def test_handlers_return_error_json():
    saved = (tool._config, searxng.cached_config, searxng._get_json)
    tool._config = lambda: {"searxng_url": "http://x"}
    searxng.cached_config = lambda base_url, time_now=None: FAKE_CONFIG
    searxng._get_json = _Stub(_fake_search_response(with_infobox=False))
    try:
        out = json.loads(tool.handle_search({"q": "q", "categories": "newz"}))
        assert "unknown category" in out["error"]
        out = json.loads(tool.handle_entity({"name": "x"}))
        assert out["matched"] is False
    finally:
        tool._config, searxng.cached_config, searxng._get_json = saved


def test_schemas_are_wellformed():
    for schema in (tool.SCHEMA_SEARCH, tool.SCHEMA_ENTITY,
                   tool.SCHEMA_SUGGEST, tool.SCHEMA_CATALOG):
        assert schema["name"] and schema["description"]
        props = schema["parameters"]["properties"]
        assert all(p.get("description") for p in props.values())
    assert tool.SCHEMA_SEARCH["parameters"]["required"] == ["q"]
    assert tool.SCHEMA_ENTITY["parameters"]["required"] == ["name"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
