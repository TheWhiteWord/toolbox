# SearXNG search — categories, query craft, quality

## The category matrix

Pick the scope that matches the question. Two or three categories per
topic beat one giant `general` query. Verified live on this instance:

| Question shape | Categories to try |
|---|---|
| General web, definitions, company/product background | `general` |
| Current events, announcements, "latest" | `news` (+ `time_range`) |
| Code, libraries, sysadmin, error messages | `it`, `q&a`, `repos`, `packages` |
| Papers, science topics | `science`, `scientific publications` (arxiv, semantic scholar, pubmed — some are flaky; read `unresponsive_engines`) |
| Torrents, downloads, files | `files` |
| Images, stock art | `images`, `stock images` |
| Video | `videos` (youtube, vimeo) |
| Word meanings, translations | `define`, `dictionaries`, `translate` |
| Social sentiment, community talk | `social media`, `q&a` |
| Weather, maps, currency conversion | `weather`, `map`, `currency` |
| Music, lyrics, radio | `music`, `lyrics`, `radio` |
| Docs of specific projects | `software wikis`, `apps`, `web` |

`categories` accepts a comma list (`it,science`). `engines` pins specific
engines by full name (`arxiv`, `stackoverflow`) — never `wikipedia` /
`wikidata` (they are summary engines; use `searxng_entity` instead).

## Query craft

- Search the user's actual question first; reformulate with
  `searxng_suggest` only when results miss.
- `time_range` (`day|week|month|year`) for recency; without it a news
  search can surface years-old pages.
- `pageno` walks deeper pages — engines without paging repeat page 1, so
  don't expect fresh results past their depth.
- `language` steers engines that support it (e.g. `it`, `en-US`).
- `!bang` prefixes pass through inside `q` (`!images cats`).
- Server pages are large (60–300 results); keep `limit` tight (5–10) and
  slice more later rather than dumping a page into context.

## The engine pool drifts — trust live state, not memory

Engines drop in and out (captcha blocks, timeouts, restarts). When a
search feels thin or one-sided:

1. Read `unresponsive_engines` in the payload — it lists what failed
   and why.
2. Consult `searxng_catalog` for what is live right now and which
   engines support recency, paging, or language.
3. Re-run with different categories or explicit `engines`.

## Reading the payload

- Rows carry `publishedDate` (news/recent), `engines` (which found it),
  and media fields for image/video results.
- An `entity_summary` section appears when the query matched a known
  entity — free structured facts; cite its `urls` for the claim.
- `applied` echoes what the search actually ran with.
