# Firecrawl Local API surface research (Phase 3)

Instance: `http://localhost:3002` — systemd user service `firecrawl-local`
(`FIRECRAWL_CLOUD=off`, `FIRECRAWL_CHROME_PATH` → the flatpak Chrome
binary; see "Chrome wiring" below).

**It is not the Node self-hosted Firecrawl.** It is `firecrawl-local`
v0.1.1 (Rust, crates.io, `~/.cargo/bin/firecrawl-local serve`) serving the
**Firecrawl v2 API** on loopback. Verified live 2026-12-09; option structs
read from the crate source in the cargo registry (authoritative for this
exact version).

## Served locally (all verified)

| Endpoint | Shape | Verified |
|---|---|---|
| `POST /v2/scrape` | sync — one URL, `{success, data}` | yes |
| `POST /v2/map` | sync — `{success, links: [{url}...]}` | yes |
| `POST /v2/crawl` | async job → `{success, id, url}`; poll `GET /v2/crawl/{id}`, cancel `DELETE` | yes (3/3 pages) |
| `POST /v2/batch/scrape` | async job over a URL list; `GET/DELETE /v2/batch/scrape/{id}` | yes (2/2) |
| `GET /health` | `{status, engine, version}` | yes |

Everything else under `/v2/*` (search, extract, agent, parse, team, ...)
forwards to Firecrawl cloud — and with `FIRECRAWL_CLOUD=off` answers
`501 CLOUD_ONLY` with a clear message. **No LLM `/extract`, no `/search`
locally. No v1 endpoints at all.**

Hardening (from source): loopback bind, no token needed; `Host` header
must name the machine; body must be `application/json`.

## Scrape options (source-verified + live)

| Option | Status | Notes |
|---|---|---|
| `formats` | yes | `markdown` (default), `html`, `rawHtml`, `links`, `screenshot`/`screenshot@fullPage` |
| `onlyMainContent` | yes | default **true** |
| `includeTags` / `excludeTags` | yes | CSS selectors, both verified |
| `timeout` | yes | ms; exhausted → `408 SCRAPE_TIMEOUT` |
| `headers` | yes | custom headers accepted |
| `waitFor` | yes | ms after load; real with the local browser (JS pages) |
| `screenshot` | **available** (2026-12-09, after Chrome wiring) | base64 data-URI PNG in `data.screenshot` (~110 KB on a simple page); `screenshot@fullPage` accepted but identical to viewport — no full-page distinction |
| `pdf`, `parsePDF` | not supported locally | PDF inputs produce `numPages` metadata; no pdf format |
| `actions`, `mobile`, `proxy`, `maxAge`/cache, `extract`/`json` | not supported | unknown fields are accepted and ignored |

`data` payload: one key per requested format + `metadata` (`sourceURL`,
final `url`, `statusCode`, `contentType`, `engine`, `title`, `numPages`,
`creditsUsed: 0`) + `source: "local"`. Un-producible formats yield a
`warning` string instead of failing. `metadata.engine` is `local-fetch`
for plain HTTP and `local-browser` when Chrome rendered the page (JS
pages auto-render in the default `FIRECRAWL_LOCAL_BROWSER=auto` mode).

## Chrome wiring (2026-12-09)

The machine's Chrome is the **flatpak** `com.google.Chrome` (user install)
— the binary is not in any path firecrawl-local probes, so the engine
reported "no Chrome found" and skipped browser features. Fix: one
environment line in the systemd unit:

```
Environment=FIRECRAWL_CHROME_PATH=/home/davide/.local/share/flatpak/app/com.google.Chrome/current/active/files/extra/chrome
```

then `systemctl --user daemon-reload && systemctl --user restart
firecrawl-local`. firecrawl-local never touches the running desktop
Chrome: it spawns its own headless instance in a throwaway profile.
`current/active` symlinks keep the path valid across flatpak updates.
Verified after the fix: screenshot (base64 PNG), JS page rendered
(`engine: local-browser`), `waitFor` honored. (The Playwright cache also
holds a Chrome-for-Testing 149 at `~/.cache/ms-playwright/chromium-1228/`
— a working fallback, but pinned to a prunable cache.)

## Map options (verified)

`search` (substring filter on URLs), `limit`, `includeSubdomains`,
`sitemap` (`include` default | `skip` | `only`). Sitemap-driven — fast, no
page fetching; `search`+`limit` verified on docs.searxng.org.

## Crawl options (verified)

`limit`, `maxDiscoveryDepth` (v1 `maxDepth` accepted), `includePaths` /
`excludePaths` (regexes on URL path), `crawlEntireDomain`,
`allowSubdomains`, `allowExternalLinks`, `sitemap` mode,
`ignoreRobotsTxt` (default false), `maxConcurrency`, `delay` (ms),
`scrapeOptions` (nested, same as scrape). Jobs are in-memory, **TTL 1
hour**, status shape: `{status: scraping|completed|failed|cancelled,
total, completed, expiresInSeconds, errors, data}`. Poll loop verified:
3-page crawl completed in ~4 s.

## Error shapes (verified)

- Origin 404 → `success: true` with `metadata.statusCode: 404` (the page
  *was* fetched; check `statusCode`, don't cache the body as content)
- Invalid URL / missing url → `400 BAD_REQUEST` with clear message
- Scrape timeout → `408 SCRAPE_TIMEOUT`
- Cloud-only routes → `501 CLOUD_ONLY`
- Every error body: `{"success": false, "code": ..., "error": ...}`

## Tool-design implications (input to Phase 4)

1. Split by operation (same principle as the searxng side):
   **scrape** (one page, formats/onlyMainContent/tags), **map** (fast URL
   discovery), **crawl** (bounded site walk), **batch scrape** (parallel
   URL list). No single mega-tool.
2. Async jobs: crawl/batch return an id; the tool handler should poll to
   completion (small crawls finish in seconds) with an internal deadline,
   returning partial data + job id if exceeded — the agent should not
   have to drive a poll loop itself.
3. `metadata.statusCode` must be surfaced per page (origin 404 reads as
   success otherwise).
4. Expose now: `screenshot` works (consider a file-output or size-capped
   path — a 110 KB+ base64 data-URI is heavy in a tool payload) and
   `waitFor` is meaningful. Still don't expose: `extract`/`search`
   (cloud-only), v1-style options, `screenshot@fullPage` (no distinct
   behavior).
5. `map` + `search` + `limit` is the cheap "what's on this site" move;
   `crawl` is the expensive one — the skill layer should enforce
   map-before-crawl.

## Read views (2026-12-12, plugin-side)

The `focus` / `toc` / `section` / `must_contain` / `max_chars` / `offset`
views are **not** a Firecrawl capability: `firecrawl-local` has no such
parameters, and none of them reach the backend. They are local
post-processing over the markdown it returns, implemented in
`toolbox/web/views.py` and applied in `tool.py` to `scrape`, `batch_scrape`
and `crawl` alike.

Why it matters: a documentation page returns 60 KB+ of markdown, most of it
navigation and unrelated sections. The views let the agent ask for the
answer instead of the page — measured on `asyncio-task.html`, a 62 KB read
becomes a 2.6 KB focus payload, a 3 KB outline, or a 1.5 KB section.

Consequences for anyone swapping the backend: the transport contract stays
`formats` in, `{url, title, status_code, engine, markdown|html|…}` out.
Anything that satisfies that gets the views for free, which is why the
choice of scraper is now an implementation detail rather than an
architectural commitment.
