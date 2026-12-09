"""SearXNG agent tools: schemas + handlers.

Config (Hermes ``config.yaml``):

    toolbox_web:
      searxng_url: http://127.0.0.1:8888   # SearXNG instance (default)
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import searxng

CONFIG_KEY = "toolbox_web"
DEFAULT_SEARXNG_URL = os.environ.get("SEARXNG_URL", searxng.DEFAULT_BASE)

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
    """Always dispatchable: the handler reports SearXNG-unreachable errors
    clearly instead of gating at startup."""
    return True


def _config() -> dict:
    """Read the ``toolbox_web:`` block from Hermes config.yaml; default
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
