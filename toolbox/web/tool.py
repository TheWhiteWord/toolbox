"""SearXNG + Firecrawl Local agent tools: schemas + handlers.

Config (Hermes ``config.yaml``):

    toolbox_web:
      searxng_url: http://127.0.0.1:8888    # SearXNG instance (default)
      firecrawl_url: http://localhost:3002  # firecrawl-local (default)
      screenshot_dir: /home/davide/Pictures/firecrawl  # PNG landing dir
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import firecrawl, searxng

CONFIG_KEY = "toolbox_web"
DEFAULT_SEARXNG_URL = os.environ.get("SEARXNG_URL", searxng.DEFAULT_BASE)
DEFAULT_FIRECRAWL_URL = os.environ.get("FIRECRAWL_API_URL", firecrawl.DEFAULT_BASE)
DEFAULT_SCREENSHOT_DIR = "/home/davide/Pictures/firecrawl"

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


def _config() -> dict:
    """Read the ``toolbox_web:`` block from Hermes config.yaml; defaults
    when missing/broken (handler surfaces real errors at call time)."""
    base = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    try:
        import yaml

        data = yaml.safe_load(
            (base / "config.yaml").read_text(encoding="utf-8")) or {}
        block = data.get(CONFIG_KEY) or {}
    except Exception:  # noqa: BLE001 - unreadable config -> defaults
        block = {}
    return {
        "searxng_url": str(block.get("searxng_url") or DEFAULT_SEARXNG_URL).rstrip("/"),
        "firecrawl_url": str(block.get("firecrawl_url") or DEFAULT_FIRECRAWL_URL).rstrip("/"),
        "screenshot_dir": str(block.get("screenshot_dir") or DEFAULT_SCREENSHOT_DIR),
    }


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
        "Clean content of one web page: markdown by default, or HTML, raw "
        "HTML, the page's links, or a screenshot (saved as an image file; "
        "deliver it as MEDIA:<path>). JavaScript pages are rendered. For "
        "several pages at once use firecrawl_batch_scrape; to discover a "
        "site's URLs use firecrawl_map; to walk a whole site use "
        "firecrawl_crawl."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "The page to fetch."},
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
        },
        "required": [],
    },
}


def handle_scrape(args: dict, **kwargs) -> str:  # noqa: ARG001
    try:
        cfg = _config()
        return json.dumps(firecrawl.scrape(
            cfg["firecrawl_url"], args.get("url") or "",
            formats=args.get("formats"),
            only_main_content=bool(args.get("only_main_content", True)),
            include_tags=args.get("include_tags"),
            exclude_tags=args.get("exclude_tags"),
            wait_for=args.get("wait_for"),
            screenshot_dir=cfg["screenshot_dir"],
        ), ensure_ascii=False)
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
        return json.dumps(firecrawl.crawl(
            cfg["firecrawl_url"], args.get("url") or None,
            job_id=args.get("job_id"),
            limit=args.get("limit") or 10,
            max_depth=args.get("max_depth"),
            include_paths=args.get("include_paths"),
            exclude_paths=args.get("exclude_paths"),
            formats=args.get("formats"),
            only_main_content=bool(args.get("only_main_content", True)),
            screenshot_dir=cfg["screenshot_dir"],
        ), ensure_ascii=False)
    except firecrawl.FirecrawlError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)})


def handle_batch(args: dict, **kwargs) -> str:  # noqa: ARG001
    try:
        cfg = _config()
        return json.dumps(firecrawl.batch_scrape(
            cfg["firecrawl_url"], args.get("urls"),
            job_id=args.get("job_id"),
            formats=args.get("formats"),
            only_main_content=bool(args.get("only_main_content", True)),
            include_tags=args.get("include_tags"),
            exclude_tags=args.get("exclude_tags"),
            screenshot_dir=cfg["screenshot_dir"],
        ), ensure_ascii=False)
    except firecrawl.FirecrawlError as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)})
