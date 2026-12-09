"""toolbox-web: search & extraction tools for the research agent.

First backend: SearXNG (self-hosted metasearch, :8888) — scoped keyword
search, entity facts from the Wikipedia/Wikidata infobox pair, query
suggestions, and a live catalog. Logic is Hermes-free in ``searxng.py``;
this package is the plugin skin: schemas + config + thin handlers.

Firecrawl Local (extraction) tools land here after their own API-surface
research (docs/firecrawl-api.md). No API key; SearXNG must be running.
"""

from __future__ import annotations


def register(ctx) -> None:
    from .tool import (
        SCHEMA_CATALOG,
        SCHEMA_ENTITY,
        SCHEMA_SEARCH,
        SCHEMA_SUGGEST,
        check_fn,
        handle_catalog,
        handle_entity,
        handle_search,
        handle_suggest,
    )

    ctx.register_tool(
        name="searxng_search",
        toolset="searxng_search",
        schema=SCHEMA_SEARCH,
        handler=handle_search,
        check_fn=check_fn,
        emoji="🔎",
    )
    ctx.register_tool(
        name="searxng_entity",
        toolset="searxng_entity",
        schema=SCHEMA_ENTITY,
        handler=handle_entity,
        check_fn=check_fn,
        emoji="📖",
    )
    ctx.register_tool(
        name="searxng_suggest",
        toolset="searxng_suggest",
        schema=SCHEMA_SUGGEST,
        handler=handle_suggest,
        check_fn=check_fn,
        emoji="💡",
    )
    ctx.register_tool(
        name="searxng_catalog",
        toolset="searxng_catalog",
        schema=SCHEMA_CATALOG,
        handler=handle_catalog,
        check_fn=check_fn,
        emoji="🗂️",
    )
