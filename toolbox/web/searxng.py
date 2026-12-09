"""SearXNG operations: scoped search, entity lookup, suggest, catalog.

Pure logic + plain HTTP — no Hermes imports, so apps import this module
directly while the plugin layer (``tool.py``) is only schemas + config.

- :func:`search` — ``/search`` with client-side validation against a cached
  ``/config`` (the server silently ignores invalid categories/engines, so
  validation here is what keeps results honest)
- :func:`entity` — the wikipedia/wikidata infobox pair as its own operation
- :func:`suggest` — ``/autocompleter`` query suggestions
- :func:`catalog` — live categories/engines with support flags

All calls take ``base_url`` explicitly; ``time_now`` can be injected for
tests (config-cache expiry).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE = "http://127.0.0.1:8888"
_TIMEOUT = 30          # /search; engines race their own timeouts server-side
_CONFIG_TIMEOUT = 10
CONFIG_TTL = 300       # catalog + validation data; engine pool drifts slowly

TIME_RANGES = ("day", "week", "month", "year")

# Summary engines: exact-title page lookups, not keyword search. They are
# the payload of :func:`entity` and are rejected as a search() target.
SUMMARY_ENGINES = frozenset({"wikipedia", "wikidata"})

# Result-row fields worth returning to the agent (server sends ~20; the rest
# is template plumbing that never carries data).
_ROW_FIELDS = ("title", "url", "content", "category", "engines", "score",
               "publishedDate", "thumbnail", "img_src", "length", "views",
               "author")


class SearxngError(RuntimeError):
    """SearXNG call failed (unreachable, HTTP error, or invalid input)."""


def _fail(message: str) -> "SearxngError":
    return SearxngError(message)


# --- HTTP ----------------------------------------------------------------------

def _get_json(base_url: str, path: str, params: dict,
              timeout: int = _TIMEOUT) -> object:
    """GET ``base_url + path?params`` and parse JSON, mapping every failure
    mode to :class:`SearxngError` with a message the agent can act on."""
    url = f"{base_url.rstrip('/')}{path}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:200].decode("utf-8", "replace").strip()
        raise _fail(f"SearXNG returned HTTP {exc.code}"
                    + (f": {detail}" if detail else "")) from exc
    except urllib.error.URLError as exc:
        raise _fail(f"could not reach SearXNG at {base_url}: {exc.reason}") from exc
    try:
        return json.loads(body)
    except ValueError as exc:
        raise _fail(f"could not parse SearXNG response as JSON: {exc}") from exc


# --- /config cache (validation + catalog) --------------------------------------

def fetch_config(base_url: str, timeout: int = _CONFIG_TIMEOUT) -> dict:
    """Fetch ``/config`` (live engine registry)."""
    data = _get_json(base_url, "/config", {}, timeout=timeout)
    if not isinstance(data, dict) or "engines" not in data:
        raise _fail("SearXNG /config response has no engine registry")
    return data


_CONFIG_CACHE: dict[str, tuple[float, dict]] = {}


def cached_config(base_url: str, time_now: float | None = None) -> dict:
    """:func:`fetch_config` with a per-base-url TTL cache. Newer wins: a
    cached-but-older entry is always replaced by a live fetch (the engine
    pool drifts — captchas, timeouts, restarts)."""
    now = time.time() if time_now is None else time_now
    entry = _CONFIG_CACHE.get(base_url)
    if entry and entry[0] > now:
        return entry[1]
    data = fetch_config(base_url)
    _CONFIG_CACHE[base_url] = (now + CONFIG_TTL, data)
    return data


def enabled_engines(cfg: dict) -> list[dict]:
    return [e for e in cfg.get("engines", []) if e.get("enabled")]


def searchable_categories(cfg: dict) -> list[str]:
    """Category names with at least one enabled engine, sorted."""
    return sorted({c for e in enabled_engines(cfg)
                   for c in e.get("categories", []) if c})


def _quote(names: list[str]) -> str:
    return ", ".join(sorted(names)) or "none"


def validate_categories(cfg: dict, categories: list[str]) -> None:
    """The server silently ignores invalid category names and falls back to
    its default tab — reject here so a typo can't masquerade as 'no
    results in that scope'."""
    valid = set(searchable_categories(cfg))
    bad = [c for c in categories if c not in valid]
    if bad:
        raise _fail(f"unknown categor{'y' if len(bad) == 1 else 'ies'} "
                    f"{_quote(bad)}. Available: {_quote(sorted(valid))}")


def validate_engines(cfg: dict, engines: list[str]) -> None:
    """Full names only (shortcuts are ignored server-side); summary engines
    redirect to :func:`entity` instead of returning silent nothing."""
    known = {e.get("name") for e in enabled_engines(cfg)}
    for name in engines:
        if name in SUMMARY_ENGINES:
            raise _fail(f"'{name}' is an entity-summary engine, not keyword "
                        f"search — use searxng_entity for facts about a "
                        f"named thing")
        if name not in known:
            raise _fail(f"unknown engine '{name}'. Enabled engines: "
                        f"{_quote(sorted(known))}")


# --- payload pruning -----------------------------------------------------------

def _clean(value):
    """Drop empty strings/None/empty lists so rows stay dense at any volume."""
    if isinstance(value, str):
        return value or None
    if isinstance(value, (list, tuple)):
        return list(value) if value else None
    return value


def prune_row(row: dict) -> dict:
    out = {}
    for key in _ROW_FIELDS:
        value = _clean(row.get(key))
        if value is not None:
            if key == "score":
                try:
                    value = round(float(value), 2)
                except (TypeError, ValueError):
                    continue
            out[key] = value
    return out


def prune_infobox(box: dict) -> dict:
    """Infobox -> the agent-facing ``entity_summary``: name, text, image,
    source links, structured attributes. Unknown attribute shapes are kept
    as-is minus empty fields (wikidata attributes vary by entity)."""
    out = {}
    for key in ("infobox", "content", "img_src"):
        value = _clean(box.get(key))
        if value is not None:
            out[key] = value
    urls = [{"title": u.get("title", ""), "url": u.get("url")}
            for u in (box.get("urls") or []) if isinstance(u, dict) and u.get("url")]
    if urls:
        out["urls"] = urls
    attributes = []
    for a in (box.get("attributes") or []):
        if not isinstance(a, dict):
            continue
        item = {k: v for k, v in a.items() if _clean(v) is not None}
        if item:
            attributes.append(item)
    if attributes:
        out["attributes"] = attributes
    return out


# --- operations ----------------------------------------------------------------

def search(base_url: str, q: str, *, categories: str | None = None,
           engines: str | None = None, time_range: str | None = None,
           pageno: int = 1, language: str | None = None,
           limit: int = 10, safesearch: int | None = None,
           cfg: dict | None = None) -> dict:
    """/search with client-side validation and a pruned payload.

    ``categories`` / ``engines`` are comma-separated. ``language`` is passed
    through unvalidated (the server accepts tags like ``it`` or ``en-US``
    and applies them only to engines that support a language). Returns
    ``results`` (sliced to *limit*), ``entity_summary`` when the query
    matched a known entity, and ``unresponsive_engines`` as a coverage
    signal.
    """
    q = (q or "").strip()
    if not q:
        raise _fail("empty query")
    if cfg is None:
        cfg = cached_config(base_url)

    cat_list = [c.strip() for c in (categories or "").split(",") if c.strip()]
    validate_categories(cfg, cat_list)
    eng_list = [e.strip() for e in (engines or "").split(",") if e.strip()]
    validate_engines(cfg, eng_list)
    if time_range is not None and time_range not in TIME_RANGES:
        raise _fail(f"invalid time_range '{time_range}'. "
                    f"Valid: {', '.join(TIME_RANGES)}")
    if safesearch is not None and safesearch not in (0, 1, 2):
        raise _fail("safesearch must be 0, 1, or 2")
    try:
        pageno = max(int(pageno), 1)
    except (TypeError, ValueError):
        raise _fail("pageno must be a positive integer")
    try:
        limit = max(int(limit), 1)
    except (TypeError, ValueError):
        raise _fail("limit must be a positive integer")

    params: dict = {"q": q, "format": "json", "pageno": pageno}
    if cat_list:
        params["categories"] = ",".join(cat_list)
    if eng_list:
        params["engines"] = ",".join(eng_list)
    if time_range:
        params["time_range"] = time_range
    if language:
        params["language"] = language
    if safesearch is not None:
        params["safesearch"] = safesearch

    data = _get_json(base_url, "/search", params)
    if not isinstance(data, dict) or "results" not in data:
        raise _fail("SearXNG /search response is missing its results block")

    rows = [prune_row(r) for r in data.get("results", []) if isinstance(r, dict)]
    payload = {
        "query": q,
        "applied": {k: v for k, v in {
            "categories": cat_list or None,
            "engines": eng_list or None,
            "time_range": time_range,
            "language": language or None,
            "pageno": pageno,
            "safesearch": safesearch,
        }.items() if v is not None},
        "results": rows[:limit],
        "returned": min(len(rows), limit),
        "total_on_page": len(rows),
        "truncated": len(rows) > limit,
        "unresponsive_engines": [
            {"engine": e, "reason": r} for e, r in
            (data.get("unresponsive_engines") or [])
        ],
    }
    boxes = [prune_infobox(b) for b in (data.get("infoboxes") or [])
             if isinstance(b, dict)]
    boxes = [b for b in boxes if b]
    if boxes:
        payload["entity_summary"] = boxes
    return payload


def entity(base_url: str, name: str, cfg: dict | None = None) -> dict:
    """Facts about a named entity via the wikipedia/wikidata infobox pair.
    The wiki engines are exact-title summary lookups (title-cased server
    side), so a keyword phrase matches nothing — pass the entity's name."""
    name = (name or "").strip()
    if not name:
        raise _fail("empty entity name")
    data = _get_json(base_url, "/search", {
        "q": name, "format": "json", "engines": "wikipedia,wikidata",
    })
    boxes = [prune_infobox(b) for b in (data.get("infoboxes") or [])
             if isinstance(b, dict)]
    boxes = [b for b in boxes if b]
    if not boxes:
        return {
            "entity": name, "matched": False,
            "hint": "no Wikipedia/Wikidata article matched this exact name; "
                    "try the entity's proper name, or searxng_search for "
                    "keyword results",
        }
    return {"entity": name, "matched": True, "summaries": boxes}


def suggest(base_url: str, q: str) -> dict:
    """/autocompleter — completed queries for a partial one."""
    q = (q or "").strip()
    if not q:
        raise _fail("empty query")
    data = _get_json(base_url, "/autocompleter", {"q": q}, timeout=10)
    # shape: [echoed query, [suggestions], ...plugin slots...]
    suggestions = (data[1] if isinstance(data, list) and len(data) > 1
                   and isinstance(data[1], list) else [])
    return {"query": q, "suggestions": [str(s) for s in suggestions]}


def catalog(base_url: str, *, include_disabled: bool = False,
            cfg: dict | None = None) -> dict:
    """Live categories + engines with support flags. Live, not hardcoded:
    the pool drifts (engine captchas, timeouts, restarts)."""
    if cfg is None:
        cfg = cached_config(base_url)
    pool = cfg.get("engines", []) if include_disabled else enabled_engines(cfg)
    engines = []
    for e in pool:
        entry = {
            "name": e.get("name"),
            "shortcut": e.get("shortcut", ""),
            "categories": e.get("categories", []),
            "paging": bool(e.get("paging")),
            "time_range": bool(e.get("time_range_support")),
            "language": bool(e.get("language_support")),
            "enabled": bool(e.get("enabled")),
            "summary_engine": e.get("name") in SUMMARY_ENGINES,
        }
        engines.append(entry)
    categories: dict[str, list[str]] = {}
    for e in enabled_engines(cfg):
        for c in e.get("categories", []):
            categories.setdefault(c, []).append(e.get("name"))
    for c in categories:
        categories[c].sort()
    return {
        "version": cfg.get("version"),
        "categories": dict(sorted(categories.items())),
        "engines": sorted(engines, key=lambda x: x["name"]),
    }
