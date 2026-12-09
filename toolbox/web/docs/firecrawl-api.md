# Firecrawl Local API surface research (Phase 3)

Instance: `http://localhost:3002` (systemd user service `firecrawl-local`,
`FIRECRAWL_CLOUD=off`). Extraction only — search is not used from this
backend (SearXNG is the search backend).

## Method

1. Determine which firecrawl version / API generation (v1 vs v2) the local
   serve implements; enumerate endpoints and scrape options from that version.
2. Live-verify each capability against :3002; record requests and pruned
   response shapes below.
3. Note which features need optional config (e.g. LLM key for `/extract`,
   browser features for actions) and whether they are usable locally.

## Verification checklist

| Capability | Docs say | Live-verified | Notes |
|---|---|---|---|
| `/scrape` markdown + html | | yes (built-in provider works) | |
| `/scrape` `onlyMainContent` | | | |
| `/scrape` `includeTags` / `excludeTags` / `removeTags` | | | |
| `/scrape` `waitFor` / `waitForSelector` | | | |
| `/scrape` `headers` / `mobile` / `maxAge` / `cache` | | | |
| `rawHtml` / `links` formats | | | |
| `screenshot` / `screenshot@fullPage` / `pdf` | | | |
| `actions` | | | |
| `/map` | | | |
| `/crawl` (+ status / cancel, `limit`, `includes`/`excludes`) | | | |
| `/extract` (LLM; needs key locally?) | | | |
| auth header expectations (no key local) | | | |
| endpoint generation: v1 vs v2 on this build | | | |

## Findings

(to be filled during Phase 3)
