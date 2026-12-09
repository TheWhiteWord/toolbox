"""toolbox-web: search & extraction tools for the research agent.

Two backends, both always available on this machine:
- SearXNG (:8888) — scoped keyword search, entity facts from the
  Wikipedia/Wikidata infobox pair, query suggestions, live catalog.
- Firecrawl Local (:3002, extraction only) — page scrape with screenshot
  saved to file, sitemap URL discovery, bounded site crawl, batch scrape.

Logic is Hermes-free in ``searxng.py`` / ``firecrawl.py``; this package
is the plugin skin: schemas + config + thin handlers. No API key; the
backends must be running.
"""

from __future__ import annotations


def register(ctx) -> None:
    from .tool import (
        SCHEMA_BATCH,
        SCHEMA_CATALOG,
        SCHEMA_CRAWL,
        SCHEMA_ENTITY,
        SCHEMA_MAP,
        SCHEMA_SCRAPE,
        SCHEMA_SEARCH,
        SCHEMA_SUGGEST,
        check_fn,
        handle_batch,
        handle_catalog,
        handle_crawl,
        handle_entity,
        handle_map,
        handle_scrape,
        handle_search,
        handle_suggest,
    )

    for name, schema, handler, emoji in (
        ("searxng_search", SCHEMA_SEARCH, handle_search, "🔎"),
        ("searxng_entity", SCHEMA_ENTITY, handle_entity, "📖"),
        ("searxng_suggest", SCHEMA_SUGGEST, handle_suggest, "💡"),
        ("searxng_catalog", SCHEMA_CATALOG, handle_catalog, "🗂️"),
        ("firecrawl_scrape", SCHEMA_SCRAPE, handle_scrape, "📄"),
        ("firecrawl_map", SCHEMA_MAP, handle_map, "🗺️"),
        ("firecrawl_crawl", SCHEMA_CRAWL, handle_crawl, "🕷️"),
        ("firecrawl_batch_scrape", SCHEMA_BATCH, handle_batch, "📚"),
    ):
        ctx.register_tool(
            name=name,
            toolset=name,
            schema=schema,
            handler=handler,
            check_fn=check_fn,
            emoji=emoji,
        )
