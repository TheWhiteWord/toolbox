# toolbox/web — plan: research-agent search & extraction tools

Consumer: the research agent (Hermes profile) that researches on behalf of all
other agents. Backends already deployed and always available:

- **SearXNG** — `http://127.0.0.1:8888` (docker, autostart)
- **Firecrawl Local** — `http://localhost:3002` (systemd user service
  `firecrawl-local`, `FIRECRAWL_CLOUD=off`) — extraction only

Hermes' built-in `web_search` / `web_extract` are configured on these backends
but expose only a thin slice of their APIs (see
[builtin-gap-analysis.md](builtin-gap-analysis.md)). Specialized tools are
required; skills alone cannot unlock the missing capabilities.

## Deep search / iteration — layering (agreed 2026-12-09)

Depth is not a tool; it is the agent loop over primitive tools, directed by
a skill:

- **Tools** = primitives, one call one operation, no hidden loops, no
  judgment in Python.
- **Agent loop** = iteration: search → read → reformulate (suggest) →
  re-search (category switch / pageno) → extract → follow leads →
  synthesize. Breadth via hermes subagents (one per sub-question, parallel
  query variants).
- **Skill layer** = strategy: question decomposition, query matrix across
  categories, stop rules (saturation / budget), `unresponsive_engines` as
  a quality gate, source triage, synthesis template.
- **Composites become tools only when mechanical** (writable as plain
  Python, no LLM inside): `searxng_multi_search` (batched query fan-out)
  and Firecrawl `/crawl` / `/map` qualify. A monolithic `deep_research`
  tool is an anti-pattern: its inner LLM would lack conversation context
  and the outer agent would lose control of mid-course judgment.

Build order: primitives (Phase 2/4) → deep-research skill → mechanical
composites only if token/latency costs show up in practice.

## Phases

Search first, extraction second; one phase at a time, verify before designing.

| # | Phase | Output | Status |
|---|---|---|---|
| 0 | Read hermes built-in tool source, map gaps vs both backends | [builtin-gap-analysis.md](builtin-gap-analysis.md) | done |
| 1 | SearXNG: enumerate API surface from docs for the installed version; live-verify each capability against :8888 (categories, time_range, engines, pageno, language, autocomplete, infoboxes/answers) | [searxng-api.md](searxng-api.md) | done 2026-12-09 |
| 2 | SearXNG tool design: tool granularity, params, descriptions; then implement + test. Design agreed 2026-12-09: 4 tools (`searxng_search`, `searxng_entity`, `searxng_suggest`, `searxng_catalog`) — see [searxng-api.md](searxng-api.md). Implemented in `searxng.py` + `tool.py` + `plugin.yaml`; `tests/test_searxng.py` all pass; all 4 tools live-verified against :8888 through the real handlers | `toolbox/web/` code | done 2026-12-09 |
| 3 | Firecrawl Local: enumerate API surface (v1 vs v2 as implemented by the local serve); live-verify each capability: scrape options, formats, map, crawl, extract-LLM availability | [firecrawl-api.md](firecrawl-api.md) | done 2026-12-09 — it's `firecrawl-local` v0.1.1 (Rust, v2 API; scrape/map/crawl/batch local; extract+search cloud-only; no Chrome → no screenshot) |
| 4 | Firecrawl tool design: same as 2 for extraction tools | `toolbox/web/` code | done 2026-12-09 — 4 tools (`firecrawl_scrape` with screenshot-to-file, `firecrawl_map`, `firecrawl_crawl`, `firecrawl_batch_scrape`); job polling inside the handler; `status_code` surfaced per page; `tests/test_firecrawl.py` 14 checks; live-verified incl. JS page, 404 origin, bogus-job resume |
| 5 | Skills for the research agent: tool-selection guide + deep-research workflow (decomposition, query matrix, saturation/budget stop rules, quality gates, synthesis template) | `skills/web-research/` | done 2026-12-10 — SKILL.md entry point + 3 references (searxng-search, firecrawl-extract, deep-research), adapted from firecrawl/skills structure, local-only |

## Constraints (repo conventions, non-negotiable)

- Self-contained category: no imports from `toolbox.audio` / `toolbox.vision`;
  a subdir install must stand alone.
- Logic modules carry zero Hermes imports — plain HTTP (stdlib `urllib`) and
  filesystem only, unit-testable outside Hermes. Plugin layer = schemas +
  thin handlers.
- Stdlib only. No vendor SDKs.
- Tool descriptions: consumer-essential only — what it does, when to pick it
  over siblings; nothing about engines, endpoints, or config keys.
- Each tool gets its own toolset string; Hermes toggles per profile.

## Environment facts (verified 2026-12)

- `~/.hermes/config.yaml`: `web.search_backend: searxng`, `web.backend: firecrawl`
- `~/.hermes/.env`: `SEARXNG_URL=http://127.0.0.1:8888`,
  `FIRECRAWL_API_URL=http://localhost:3002`
- Hermes agent source readable at `/home/davide/.hermes/hermes-agent/`
  (built-in web plugin: `plugins/web/`)
