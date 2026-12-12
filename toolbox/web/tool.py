"""SearXNG + Firecrawl Local agent tools: schemas + handlers.

Settings come from the plugin's ``config_schema`` through ``ctx.get_config``;
the resolver is bound at registration (:func:`bind_config`), so ``register()``
stays the only place that touches Hermes. Unbound — unit tests, other
applications — the env-var fallbacks and defaults below apply.

    searxng_url     SearXNG instance           (env SEARXNG_URL)
    firecrawl_url   firecrawl-local            (env FIRECRAWL_API_URL)
    screenshot_dir  PNG landing directory      (~/Pictures/toolbox-web)
    save_dir        saved files land here      (~/Documents/toolbox-web)
    job_deadline_s  crawl/batch poll budget    (clamped to <= 360)
    max_chars       default read cap
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import firecrawl, save, searxng, views

DEFAULT_SEARXNG_URL = os.environ.get("SEARXNG_URL", searxng.DEFAULT_BASE)
DEFAULT_FIRECRAWL_URL = os.environ.get("FIRECRAWL_API_URL", firecrawl.DEFAULT_BASE)
DEFAULT_JOB_DEADLINE_S = 240
DEFAULT_MAX_CHARS = views.DEFAULT_MAX_CHARS
DEFAULT_TOTAL_CHARS = views.DEFAULT_TOTAL_CHARS

# The executor runs plugin tools as sequential barriers under a 420 s
# deadline and gives no way to raise it, so a longer poll budget is a lie:
# the call would be abandoned before the handler could return its job_id.
MAX_JOB_DEADLINE_S = 360


def default_screenshot_dir() -> str:
    """Where screenshots land when ``screenshot_dir`` is not configured."""
    return str(Path.home() / "Pictures" / "toolbox-web")


def default_save_dir() -> str:
    """Where saved research lands when ``save_dir`` is not configured."""
    return str(Path.home() / "Documents" / "toolbox-web")


_CONFIG_GETTER = None


def bind_config(getter) -> None:
    """Bind a ``(key, default) -> value`` resolver at registration time."""
    global _CONFIG_GETTER
    _CONFIG_GETTER = getter


SCHEMA_SEARCH = {
    "name": "searxng_search",
    "description": (
        "Web search through the local metasearch instance. Scope it by "
        "category (news, it, science, images, videos, files, packages, "
        "repos, social media, and more — see searxng_catalog), filter by "
        "recency, language, page, or a specific engine. Returns ranked "
        "result rows; an entity_summary section appears when the query "
        "matches a known entity. Use searxng_entity for facts about a "
        "named thing and searxng_suggest to reformulate a query."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "q": {
                "type": "string",
                "description": "The search query. !bang prefixes (e.g. !images) work.",
            },
            "categories": {
                "type": "string",
                "description": "Comma-separated category names, e.g. 'news' or 'it,science'. Omit for general web.",
            },
            "engines": {
                "type": "string",
                "description": "Comma-separated full engine names, e.g. 'arxiv'. Omit to use all engines of the category.",
            },
            "time_range": {
                "type": "string",
                "enum": list(searxng.TIME_RANGES),
                "description": "Restrict to recent results.",
            },
            "pageno": {
                "type": "integer",
                "description": "Result page, 1-based; increase for deep pagination.",
            },
            "language": {
                "type": "string",
                "description": "Result language tag, e.g. 'it' or 'en-US'. Omit for any.",
            },
            "limit": {
                "type": "integer",
                "description": "Max rows returned; server pages are large, so keep it tight.",
            },
            "safesearch": {
                "type": "integer",
                "enum": [0, 1, 2],
                "description": "0 off, 1 moderate, 2 strict.",
            },
        },
        "required": ["q"],
    },
}

SCHEMA_ENTITY = {
    "name": "searxng_entity",
    "description": (
        "Facts about a named entity (person, place, organization, work, "
        "concept) from Wikipedia/Wikidata: a summary, image, structured "
        "attributes, and source links. Matches the entity's proper name — "
        "not a keyword search; for that use searxng_search."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "The entity's proper name, e.g. 'Ada Lovelace'.",
            },
        },
        "required": ["name"],
    },
}

SCHEMA_SUGGEST = {
    "name": "searxng_suggest",
    "description": (
        "Query completions for a partial or unsatisfying search query — "
        "use to reformulate or widen before searching again. Cheap; no "
        "results, only suggested queries."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "q": {
                "type": "string",
                "description": "The partial query to complete.",
            },
        },
        "required": ["q"],
    },
}

SCHEMA_CATALOG = {
    "name": "searxng_catalog",
    "description": (
        "What is searchable right now on the local search instance: every "
        "category with its engines, and per-engine support flags (paging, "
        "recency, language). Consult when unsure which scope to search or "
        "when results seem thin — engines drop in and out."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "include_disabled": {
                "type": "boolean",
                "description": "Also list engines currently disabled. Omit for enabled only.",
            },
        },
        "required": [],
    },
}


def check_fn() -> bool:
    """Always dispatchable: the handler reports backend-unreachable errors
    clearly instead of gating at startup."""
    return True


def _positive_int(get, key: str, default: int) -> int:
    """Config values arrive as whatever the YAML held: coerce, never trust."""
    try:
        value = int(get(key, default))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def _config() -> dict:
    """Resolved settings for one call. Never raises: a broken or absent
    config falls through to the env/constant defaults, and the handler
    surfaces real backend errors at call time."""
    def get(key, default):
        getter = _CONFIG_GETTER
        if getter is None:
            return default
        try:
            value = getter(key, default)
        except Exception:  # noqa: BLE001 - config must not raise at call time
            return default
        return default if value is None else value

    # Both keys declare the "~" form in the manifest, but get_config returns
    # "" for a key that was never set — a schema default is display-only — so
    # empty resolves to the same path here.
    screenshot = str(get("screenshot_dir", "") or "").strip()
    saved = str(get("save_dir", "") or "").strip()
    return {
        "searxng_url": str(get("searxng_url", DEFAULT_SEARXNG_URL)).rstrip("/"),
        "firecrawl_url": str(get("firecrawl_url", DEFAULT_FIRECRAWL_URL)).rstrip("/"),
        "screenshot_dir": (str(Path(screenshot).expanduser()) if screenshot
                           else default_screenshot_dir()),
        "save_dir": (str(Path(saved).expanduser()) if saved
                     else default_save_dir()),
        "job_deadline_s": _positive_int(get, "job_deadline_s",
                                        DEFAULT_JOB_DEADLINE_S),
        "max_chars": _positive_int(get, "max_chars", DEFAULT_MAX_CHARS),
        "batch_max_chars": _positive_int(get, "batch_max_chars",
                                         DEFAULT_TOTAL_CHARS),
    }


def _deadline(cfg: dict) -> tuple[float, bool]:
    """The poll budget, clamped under the executor's ceiling."""
    value = float(cfg.get("job_deadline_s") or DEFAULT_JOB_DEADLINE_S)
    if value > MAX_JOB_DEADLINE_S:
        return float(MAX_JOB_DEADLINE_S), True
    return value, False



def handle_search(args: dict, **kwargs) -> str:  # noqa: ARG001 - registry passes session kwargs
    try:
        cfg = _config()
        return json.dumps(searxng.search(
            cfg["searxng_url"], args.get("q") or "",
            categories=args.get("categories"),
            engines=args.get("engines"),
            time_range=args.get("time_range"),
            pageno=args.get("pageno") or 1,
            language=args.get("language"),
            limit=args.get("limit") or 10,
            safesearch=args.get("safesearch"),
        ), ensure_ascii=False)
    except searxng.SearxngError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})


def handle_entity(args: dict, **kwargs) -> str:  # noqa: ARG001
    try:
        cfg = _config()
        return json.dumps(searxng.entity(
            cfg["searxng_url"], args.get("name") or ""),
            ensure_ascii=False)
    except searxng.SearxngError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)})


def handle_suggest(args: dict, **kwargs) -> str:  # noqa: ARG001
    try:
        cfg = _config()
        return json.dumps(searxng.suggest(
            cfg["searxng_url"], args.get("q") or ""), ensure_ascii=False)
    except searxng.SearxngError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)})


def handle_catalog(args: dict, **kwargs) -> str:  # noqa: ARG001
    try:
        cfg = _config()
        return json.dumps(searxng.catalog(
            cfg["searxng_url"],
            include_disabled=bool(args.get("include_disabled"))),
            ensure_ascii=False)
    except searxng.SearxngError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)})


# --- Firecrawl Local (extraction) ---------------------------------------------

_FORMATS_ENUM = list(firecrawl.FORMATS)
_CONTENT_FORMATS_ENUM = list(firecrawl._CRAWL_FORMATS)

SCHEMA_SCRAPE = {
    "name": "firecrawl_scrape",
    "description": (
        "Read one web page. By default the clean markdown of its main "
        "content, capped and resumable. Ask for the part that matters "
        "instead of the whole page: 'focus' returns the passages that "
        "answer a question, 'toc' the outline, 'section' one heading, "
        "'must_contain' whether it mentions given phrases. Also returns "
        "HTML, raw HTML, the page's links, or a screenshot (saved as an "
        "image file; deliver it as MEDIA:<path>). JavaScript pages are "
        "rendered. For several pages at once use firecrawl_batch_scrape; "
        "to discover a site's URLs use firecrawl_map; to walk a whole site "
        "use firecrawl_crawl."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "The page to fetch."},
            "focus": {
                "type": "string",
                "description": "A question or phrase; returns the passages that answer it, best first.",
            },
            "toc": {
                "type": "boolean",
                "description": "Return the heading outline with section ids and sizes, no body.",
            },
            "section": {
                "type": "string",
                "description": "A section id from toc ('s3') or a heading title. Narrows focus and must_contain.",
            },
            "must_contain": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Up to 8 phrases or /regex/flags to check for, with counts and excerpts.",
            },
            "max_chars": {
                "type": "integer",
                "description": "Cap on returned characters; default 12000.",
            },
            "offset": {
                "type": "integer",
                "description": "Resume at the next_offset of a previous read, same view.",
            },
            "formats": {
                "type": "array",
                "items": {"type": "string", "enum": _FORMATS_ENUM},
                "description": "Content forms to return. Omit for markdown.",
            },
            "only_main_content": {
                "type": "boolean",
                "description": "False to also keep navigation, footers, and ads. Omit for main content only.",
            },
            "include_tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "CSS selectors; only matching content is kept.",
            },
            "exclude_tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "CSS selectors to strip from the content.",
            },
            "wait_for": {
                "type": "integer",
                "description": "Milliseconds to wait after load, for slow JavaScript pages.",
            },
        },
        "required": ["url"],
    },
}

SCHEMA_MAP = {
    "name": "firecrawl_map",
    "description": (
        "Discover a site's URLs from its sitemaps and start page — fast, "
        "no pages fetched, no content returned. Filter with a search term. "
        "Prefer this over firecrawl_crawl whenever page content is not "
        "needed."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "The site to map."},
            "search": {
                "type": "string",
                "description": "Keep only URLs containing this text.",
            },
            "limit": {"type": "integer", "description": "Max URLs to return."},
            "include_subdomains": {
                "type": "boolean",
                "description": "Also include subdomains of the site.",
            },
        },
        "required": ["url"],
    },
}

SCHEMA_CRAWL = {
    "name": "firecrawl_crawl",
    "description": (
        "Walk a site from a start URL and scrape every page found, up to a "
        "limit — the expensive move; use firecrawl_map first when URLs "
        "alone are enough. Waits for completion; if a crawl outlasts the "
        "wait, partial pages come back with a job_id to resume."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "Start URL of the walk. Omit when resuming a job."},
            "job_id": {
                "type": "string",
                "description": "Resume polling a crawl started earlier (from a previous call that timed out).",
            },
            "limit": {
                "type": "integer",
                "description": "Max pages to scrape. Omit for 10.",
            },
            "max_depth": {
                "type": "integer",
                "description": "How many links deep to follow from the start URL.",
            },
            "include_paths": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Regexes; a URL must match one when given.",
            },
            "exclude_paths": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Regexes; a URL matching any is skipped.",
            },
            "formats": {
                "type": "array",
                "items": {"type": "string", "enum": _CONTENT_FORMATS_ENUM},
                "description": "Page content forms. Omit for markdown.",
            },
            "max_chars": {
                "type": "integer",
                "description": ("Cap on characters returned per page; default 12000. The whole result is also held to a total budget, so pages share it."),
            },
        },
        "required": [],
    },
}

SCHEMA_BATCH = {
    "name": "firecrawl_batch_scrape",
    "description": (
        "Scrape a list of pages in parallel with one call — the pick for "
        "several known URLs at once. For a single page firecrawl_scrape "
        "is enough; if the URLs are not known yet, search or firecrawl_map "
        "first."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "urls": {
                "type": "array",
                "items": {"type": "string"},
                "description": "The pages to fetch. Omit when resuming a job.",
            },
            "job_id": {
                "type": "string",
                "description": "Resume polling a batch started earlier.",
            },
            "formats": {
                "type": "array",
                "items": {"type": "string", "enum": _CONTENT_FORMATS_ENUM},
                "description": "Page content forms. Omit for markdown.",
            },
            "only_main_content": {
                "type": "boolean",
                "description": "False to also keep navigation, footers, and ads. Omit for main content only.",
            },
            "include_tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "CSS selectors; only matching content is kept.",
            },
            "exclude_tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "CSS selectors to strip from the content.",
            },
            "max_chars": {
                "type": "integer",
                "description": ("Cap on characters returned per page; default 12000. The whole result is also held to a total budget, so pages share it."),
            },
        },
        "required": [],
    },
}


def _with_view(page: dict, args: dict, cfg: dict) -> dict:
    """Apply the requested read view to one page."""
    try:
        return views.apply(page, args,
                           default_max_chars=cfg.get("max_chars") or DEFAULT_MAX_CHARS)
    except views.ViewError as exc:
        return {"error": str(exc)}


def _with_view_pages(result: dict, args: dict, cfg: dict) -> dict:
    """Apply the same read view to every page of a crawl/batch result."""
    try:
        pages = views.apply_to_pages(
            result.get("pages"), args,
            default_max_chars=cfg.get("max_chars") or DEFAULT_MAX_CHARS,
            total_chars=cfg.get("batch_max_chars") or DEFAULT_TOTAL_CHARS)
    except views.ViewError as exc:
        return {"error": str(exc)}
    out = {k: v for k, v in result.items() if k != "pages"}
    out["pages"] = pages
    return out


def handle_scrape(args: dict, **kwargs) -> str:  # noqa: ARG001
    try:
        cfg = _config()
        page = firecrawl.scrape(
            cfg["firecrawl_url"], args.get("url") or "",
            formats=args.get("formats"),
            only_main_content=bool(args.get("only_main_content", True)),
            include_tags=args.get("include_tags"),
            exclude_tags=args.get("exclude_tags"),
            wait_for=args.get("wait_for"),
            screenshot_dir=cfg["screenshot_dir"],
        )
        return json.dumps(_with_view(page, args, cfg), ensure_ascii=False)
    except firecrawl.FirecrawlError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - handler must never raise raw
        return json.dumps({"error": str(exc)})


def handle_map(args: dict, **kwargs) -> str:  # noqa: ARG001
    try:
        cfg = _config()
        return json.dumps(firecrawl.map_site(
            cfg["firecrawl_url"], args.get("url") or "",
            search=args.get("search"),
            limit=args.get("limit"),
            include_subdomains=bool(args.get("include_subdomains")),
        ), ensure_ascii=False)
    except firecrawl.FirecrawlError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)})


def handle_crawl(args: dict, **kwargs) -> str:  # noqa: ARG001
    try:
        cfg = _config()
        deadline, clamped = _deadline(cfg)
        result = firecrawl.crawl(
            cfg["firecrawl_url"], args.get("url") or None,
            job_id=args.get("job_id"),
            limit=args.get("limit") or 10,
            max_depth=args.get("max_depth"),
            include_paths=args.get("include_paths"),
            exclude_paths=args.get("exclude_paths"),
            formats=args.get("formats"),
            only_main_content=bool(args.get("only_main_content", True)),
            screenshot_dir=cfg["screenshot_dir"],
            deadline=deadline,
        )
        if clamped:
            result["deadline_clamped"] = True
        return json.dumps(_with_view_pages(result, args, cfg), ensure_ascii=False)
    except firecrawl.FirecrawlError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)})


def handle_batch(args: dict, **kwargs) -> str:  # noqa: ARG001
    try:
        cfg = _config()
        deadline, clamped = _deadline(cfg)
        result = firecrawl.batch_scrape(
            cfg["firecrawl_url"], args.get("urls"),
            job_id=args.get("job_id"),
            formats=args.get("formats"),
            only_main_content=bool(args.get("only_main_content", True)),
            include_tags=args.get("include_tags"),
            exclude_tags=args.get("exclude_tags"),
            screenshot_dir=cfg["screenshot_dir"],
            deadline=deadline,
        )
        if clamped:
            result["deadline_clamped"] = True
        return json.dumps(_with_view_pages(result, args, cfg), ensure_ascii=False)
    except firecrawl.FirecrawlError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)})


# --- saving -------------------------------------------------------------------

SCHEMA_SAVE = {
    "name": "web_save",
    "description": (
        "Write gathered material to a file: research notes, a synthesis, "
        "scraped pages, search results. The content is written verbatim, in "
        "whatever shape you compose — markdown, plain text, JSON, HTML. "
        "Pass a full filename to write there, a relative name to place it "
        "in the default directory, a directory to have the name derived "
        "inside it, or nothing to land in that directory. "
        "It refuses to replace an existing file unless overwrite "
        "is true. The contents are not echoed back — tell the user where "
        "the file was written."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "content": {
                "type": "string",
                "description": "The file's exact contents, in any format.",
            },
            "path": {
                "type": "string",
                "description": "A full filename, a relative name (placed in the default directory), or a directory to derive the name in. Omit for the default directory.",
            },
            "format": {
                "type": "string",
                "enum": list(save.EXTENSIONS),
                "description": "Extension for a derived filename; ignored when path names a file. Omit for md.",
            },
            "overwrite": {
                "type": "boolean",
                "description": "Replace an existing file instead of failing.",
            },
        },
        "required": ["content"],
    },
}


def handle_save(args: dict, **kwargs) -> str:  # noqa: ARG001
    try:
        cfg = _config()
        return json.dumps(save.write(
            args.get("path"), args.get("content") or "",
            default_dir=cfg["save_dir"],
            extension=args.get("format") or save.DEFAULT_EXTENSION,
            overwrite=bool(args.get("overwrite")),
        ), ensure_ascii=False)
    except save.SaveError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)})
