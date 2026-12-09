# Gap analysis: hermes built-in web tools vs SearXNG / Firecrawl Local

Read from the hermes agent source at `/home/davide/.hermes/hermes-agent/`
(`plugins/web/searxng/provider.py`, `plugins/web/firecrawl/provider.py`,
`plugins/web/_common.py`, `tools/web_tools.py`) — the code the agents actually
run, not documentation.

## Built-in tool surface (agent-facing)

### `web_search(query, limit=5)`

`tools/web_tools.py:310`. Params: `query`, `limit` only (clamped 1..100).

The SearXNG provider (`searxng/provider.py`) sends exactly one request:

```
GET /search?q=<query>&format=json&pageno=1
```

sorts results by `score` descending, caps to `limit`, returns rows
`{title, url, description, position}`. TTL-memoized with single-flight and
per-provider bucket caching (`_memoized_search`).

### `web_extract(urls, format, char_limit)`

`tools/web_tools.py:405`. Params: `urls`, `format` (`"markdown"` | `"html"`),
`char_limit` (default 15000, head+tail truncation; base64 images stripped).

The Firecrawl provider (`firecrawl/provider.py`) calls per URL:

```
client.scrape(url, formats=["markdown", "html"], timeout=60_000)
```

with SSRF and website-policy checks on the requested and post-redirect URL,
sequential per-URL. Anything else the backend offers is unreachable.

## SearXNG: exposed vs missing

| Capability | Status |
|---|---|
| Basic query + result ranking | exposed |
| `!bang` prefixes (`!news`, `!images`, `!google`) | pass through `q`, work server-side |
| `categories` (news, images, videos, it, science, files, social media, music) | **not exposed** |
| `time_range` (day/week/month/year) | **not exposed** |
| `engines` / engine selection | **not exposed** |
| `language` / locale / `region` | **not exposed** |
| `pageno` > 1 (deep pagination) | **not exposed** (hardcoded 1) |
| `safesearch` | **not exposed** |
| `autocomplete` endpoint | **not exposed** |
| `infoboxes`, `answers`, `suggestions`, `unresponsive_engines` in response | **dropped** |
| image/video result payload (thumbnails, embeds) | **dropped** |

`time_range` and `language` cannot be smuggled through the query string —
they need request params.

## Firecrawl Local: exposed vs missing

| Capability | Status |
|---|---|
| Markdown / HTML scrape of a URL | exposed |
| `onlyMainContent`, `includeTags` / `excludeTags`, `removeTags` | **not exposed** |
| `waitFor`, `waitForSelector` | **not exposed** |
| `headers`, `mobile`, `parsePDF`, `maxAge` / `cache` (TTL) | **not exposed** |
| `rawHtml`, `links`, `screenshot`, `screenshot@fullPage`, `pdf` formats | **not requested** |
| `actions` (click / type / scroll / wait scripts) | **not exposed** |
| `/v1/map` (fast site URL discovery) | **not exposed** |
| `/v1/crawl` (multi-page site crawl, status/cancel, limit, includes/excludes) | **not exposed** |
| `/v1/extract` (LLM structured extraction; local availability to verify) | **not exposed** |
| v1 vs v2 endpoint set as implemented by firecrawl-local serve | **to verify** |

Tool-level (not backend) limitation: content truncated at 15,000 chars
head+tail. Full text is stored and referenced by a footer, but the agent has
no way to page through it.

## Verdict

Built-ins cover "plain keyword search" and "markdown scrape of a URL" and
nothing else. A research agent needs the rest: scoped/filtered/recursive
search (SearXNG) and structured/crawled/map extraction (Firecrawl Local).
Specialized tools are required — skill-level work alone cannot pass
parameters the built-ins never accept.
