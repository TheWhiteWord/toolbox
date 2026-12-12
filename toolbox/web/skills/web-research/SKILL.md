---
name: web-research
description: Web research task — finding sources, reading pages, gathering material, saving notes or a report to a file, or producing a cited analytical report with toolbox-web tools.
metadata:
  hermes:
    tags:
      - keyword search
      - entity facts
      - query suggestions
      - page extraction
      - site mapping
      - crawling
      - saving research to a file
      - deep-research workflow
    related_skills: [obsidian-vault, arxiv, youtube-content, xurl]
    category: research
---

# Web research

Two backends, nine tools. Search side: `searxng_*`. Extraction side:
`firecrawl_*`. Output side: `web_save`. Prefer these over the built-in
`web_search` / `web_extract`: same backends, but scoped, validated, and
carrying quality signals the built-ins drop.

## Routing — what do you need?

| You need | Tool |
|---|---|
| Facts about a named person, place, org, work, concept | `searxng_entity` |
| Pages about a topic, scoped and filtered | `searxng_search` |
| To know what scopes exist, or why results are thin | `searxng_catalog` |
| A better query | `searxng_suggest` |
| Content of one known URL | `firecrawl_scrape` |
| The passages that answer a question | `firecrawl_scrape` with `focus` |
| To know what a page contains before reading it | `firecrawl_scrape` with `toc` |
| One section of a page | `firecrawl_scrape` with `section` |
| Whether a page mentions something | `firecrawl_scrape` with `must_contain` |
| Several known URLs at once | `firecrawl_batch_scrape` |
| A site's URLs (cheap, no content) | `firecrawl_map` |
| Bulk content from a site or section | `firecrawl_crawl` |
| To keep the result — notes, a report, extracted pages | `web_save` |
| A rigorous, cited, multi-source report | [references/deep-research.md](references/deep-research.md) |

Detail lives in `references/`:
[searxng-search.md](references/searxng-search.md) — categories, query craft;
[firecrawl-extract.md](references/firecrawl-extract.md) — views, sites, jobs,
saving; [deep-research.md](references/deep-research.md) — report-scale
workflow.

## Escalation: cheap before expensive

```
suggest → search → entity → toc → section/focus → scrape → batch → map → crawl
```

Always take the cheapest step that can answer the question. Outline before
body: `toc` then `section` is one extra call that usually saves two. Never
crawl a site when map + a few targeted scrapes suffice. Never batch what one
scrape answers. Never read 60 KB when `focus` returns the 2 KB that answer.

## Quality gates

- **`unresponsive_engines`** in search payloads names engines that failed
  mid-query — coverage shrank. Do not conclude from a thin pool; check
  `searxng_catalog` and retry with other categories or engines.
- **`status_code`** rides on every scraped page. A 404 page is returned
  with `status_code: 404` and its body — never treat that body as content.
- Prefer primary sources. Cross-check claims across at least two
  independent sources before they anchor a conclusion.

## Hygiene

- Keep crawl limits small (start at 10); always `firecrawl_map` first.
- Do not re-fetch URLs already scraped in this task.
- No secrets in queries — search terms reach external engines.
- `screenshot` returns a saved PNG path — deliver it as `MEDIA:<path>`.
- `web_save` writes what you pass, verbatim — the shape of the file is
  yours. It never fetches: to keep a page you scraped, pass that markdown as
  `content`, trimmed to the view you needed. Name the written path in your
  answer; the contents are not echoed back. An existing file is refused
  unless you pass `overwrite`.
