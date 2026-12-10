# Firecrawl extraction — formats, sites, jobs

## Single page: `firecrawl_scrape`

- Default returns clean markdown of the main content. `only_main_content:
  false` adds navigation/footers/ads — rarely wanted.
- `formats` picks several at once: `markdown`, `html`, `rawHtml`, `links`,
  `screenshot`.
- `links` gives the page's outbound URLs — a cheap way to find the next
  page to scrape.
- `screenshot` saves a PNG to the configured directory and returns its
  path — deliver it as `MEDIA:<path>`. Never request screenshots in bulk.
- `wait_for` (ms) for slow JavaScript pages; rendering is automatic when
  a page needs it (`engine: local-browser` in the payload shows it
  rendered).
- `include_tags` / `exclude_tags` (CSS selectors) trim a noisy page down
  to the part that matters.

Every page returns `status_code`. The fetch succeeds on 404 pages too —
check `status_code` before treating a body as content.

## Several pages: `firecrawl_batch_scrape`

Pass known URLs; they fetch in parallel. Use it instead of one scrape per
URL — fewer round trips, one payload. Skip pages already fetched this
task.

## Site discovery: `firecrawl_map` before any crawl

`firecrawl_map` reads a site's sitemaps and start page — no pages
fetched, very fast. `search` filters URLs by text. Map first, then scrape
the few URLs that matter. Only escalate to a crawl when bulk content is
genuinely needed.

## Site walk: `firecrawl_crawl`

- Start small: `limit` 5–10, `max_depth` 1–2. Crawl cost grows with
  every page.
- `include_paths` / `exclude_paths` are regexes on the URL path — use
  them to stay inside one section (`^/docs/`).
- The call waits for the walk to finish. If it outlasts the wait, the
  payload carries partial pages plus a `job_id` — re-call
  `firecrawl_crawl` with that `job_id` to collect the rest (the job
  lives server-side for about an hour).
- Output is a `pages` list, each with `url`, `title`, `status_code`, and
  content — triage by `status_code` and title before reading bodies.

## Screenshot payloads

Screenshots land as files named `<site-slug>-<timestamp>.png`. The tool
returns the path only. Reference it in the answer; do not paste image
data into context.
