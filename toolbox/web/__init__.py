"""toolbox-web: search & extraction tools for the research agent.

Two backends, both always available on this machine:
- SearXNG (:8888) — scoped keyword search, entity facts from the
  Wikipedia/Wikidata infobox pair, query suggestions, live catalog.
- Firecrawl Local (:3002, extraction only) — page reads with the
  focus/toc/section/must_contain views, screenshot saved to file, sitemap
  URL discovery, bounded site crawl, batch scrape.

No backend behind ``web_save``: it writes what the agent composed to a
file, verbatim, at a path it names or the configured directory.

Logic is Hermes-free in ``searxng.py`` / ``firecrawl.py`` / ``views.py`` /
``save.py``; this package is the plugin skin: schemas + config + thin
handlers. No API key; the backends must be running.

Settings live in the manifest's ``config_schema`` and are read through
``ctx.get_config`` — bound into ``tool.py`` here, so the logic modules never
import Hermes and stay runnable in tests.
"""

from __future__ import annotations

from pathlib import Path


def register(ctx) -> None:
    from . import tool
    from .tool import (
        SCHEMA_BATCH,
        SCHEMA_CATALOG,
        SCHEMA_CRAWL,
        SCHEMA_ENTITY,
        SCHEMA_MAP,
        SCHEMA_SAVE,
        SCHEMA_SCRAPE,
        SCHEMA_SEARCH,
        SCHEMA_SUGGEST,
        check_fn,
        handle_batch,
        handle_catalog,
        handle_crawl,
        handle_entity,
        handle_map,
        handle_save,
        handle_scrape,
        handle_search,
        handle_suggest,
    )

    tool.bind_config(lambda key, default: ctx.get_config(key, default))

    for name, schema, handler, emoji in (
        ("searxng_search", SCHEMA_SEARCH, handle_search, "🔎"),
        ("searxng_entity", SCHEMA_ENTITY, handle_entity, "📖"),
        ("searxng_suggest", SCHEMA_SUGGEST, handle_suggest, "💡"),
        ("searxng_catalog", SCHEMA_CATALOG, handle_catalog, "🗂️"),
        ("firecrawl_scrape", SCHEMA_SCRAPE, handle_scrape, "📄"),
        ("firecrawl_map", SCHEMA_MAP, handle_map, "🗺️"),
        ("firecrawl_crawl", SCHEMA_CRAWL, handle_crawl, "🕷️"),
        ("firecrawl_batch_scrape", SCHEMA_BATCH, handle_batch, "📚"),
        ("web_save", SCHEMA_SAVE, handle_save, "💾"),
    ):
        ctx.register_tool(
            name=name,
            toolset=name,
            schema=schema,
            handler=handler,
            check_fn=check_fn,
            emoji=emoji,
        )

    _register_skills(ctx)


def _register_skills(ctx) -> None:
    """Register the bundled skills.

    A ``plugin.yaml`` plugin's ``skills/`` directory is never scanned — only
    portable ``plugin.json`` packages get automatic discovery — so each skill
    has to be registered explicitly, resolvable as ``toolbox-web:<name>``.
    """
    try:
        for md in sorted((Path(__file__).parent / "skills").glob("*/SKILL.md")):
            ctx.register_skill(md.parent.name, md)
    except Exception:  # noqa: BLE001 - a broken skill must not fail the plugin
        pass
