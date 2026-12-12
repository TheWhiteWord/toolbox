# Firecrawl extraction — views, sites, jobs

## Read the answer, not the page

A documentation page is 60 KB of markdown; the part that answers you is 2 KB.
`firecrawl_scrape` takes a **view** so you can ask for the part:

| You want | Pass | You get |
|---|---|---|
| Does this page mention X? | `must_contain` (≤8 phrases or `/regex/flags`) | verdict + counts + excerpts per needle |
| Where is the answer? | `focus` (a question or phrase) | passages, best first, with their section |
| What is in this document? | `toc` | heading outline with `sN` ids and sizes |
| Read that part | `section` (`s3` or a heading title) | one section and its subsections |
| Keep going | `offset` = the `next_offset` from a previous read | continuation of the same view |

Rules of thumb:

- **Outline before body** on anything long: `toc`, then one `section`. It is
  one extra call and usually saves two.
- `section` **narrows** `focus` and `must_contain` — combine them to ask a
  question inside one section.
- `focus`, `toc` and `must_contain` are mutually exclusive; a bad combination
  comes back as an `error` payload, not a crash.
- `max_chars` (default 12000) caps any read. The default read is already
  capped and hands you `next_offset` — a 60 KB page arrives in bounded
  slices.
- Views read **markdown**. Asking for `formats: ["html"]` together with a
  view is refused with an `error`; drop the view or ask for markdown.
- `no_match` from `must_contain` means the page does not contain it; `partial`
  means it is on the page but outside the section you narrowed to. Never
  report `partial` as absent.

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
check `status_code` before treating a body as content. A 404 body is short
and often contains the words you searched for, so `must_contain` alone is
not proof the page exists.

## Several pages: `firecrawl_batch_scrape`

Pass known URLs; they fetch in parallel. Use it instead of one scrape per
URL — fewer round trips, one payload. Skip pages already fetched this task.

`max_chars` applies per page, and the whole result shares one total budget
(about 48k characters by default), so a wide batch stays bounded: each page
gets its share and keeps its own `next_offset` for the rest.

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
- The call waits for the walk to finish, inside the configured poll budget
  (`job_deadline_s`, default 240 s and clamped to 360 s — the harness
  abandons a tool call at 420 s and gives the plugin no way to raise it).
  If it outlasts the wait, the payload carries
  partial pages plus a `job_id` — re-call `firecrawl_crawl` with that
  `job_id` to collect the rest (the job lives server-side for about an
  hour).
- Output is a `pages` list, each with `url`, `title`, `status_code`, and
  markdown capped by `max_chars`, all sharing the same total budget as a
  batch — a 25-page walk is bounded, not 25 pages of markdown. Every
  truncated page still carries its `next_offset`. Triage by `status_code`
  and title before reading bodies.

## Screenshot payloads

Screenshots land as files named `<site-slug>-<timestamp>.png`. The tool
returns the path only. Reference it in the answer; do not paste image
data into context.

## Persisting: `web_save`

A read persists nothing unless you asked for a screenshot. To keep content,
pass it to `web_save`: the tool never fetches, so what it writes is text you
already hold — a scraped page's markdown, a batch of results, your own notes.
Saving a page you read re-sends that text, so save the view you needed rather
than the whole page.

- `content` is written verbatim — markdown, plain text, JSON, HTML, whatever
  you composed. No header, no wrapper, no view applied on the way in, so a
  saved JSON document still parses.
- `path` is a full filename or a directory. A relative name resolves inside
  the configured save directory, so picking `q1-market-notes.md` lands it
  there rather than in the working directory. A directory (or no `path` at
  all) gets `research-<timestamp>.<ext>` derived inside it, with `format`
  choosing the extension (`md` default, `txt`, `json`, `html`). `format` is
  ignored when `path` names a file: the name you gave wins. Any absolute path
  is accepted — target the project folder when there is one.
- No `path` lands the file in the configured save directory.
- An existing file is refused unless `overwrite: true`.
- Past ~48k characters it returns an error instead of truncating: split the
  work across files.
- The payload carries `path`, `bytes`, `chars` — the contents are not echoed
  back. Name the path in the answer.
