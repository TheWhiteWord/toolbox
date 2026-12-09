# SearXNG API surface research (Phase 1)

Instance: `http://127.0.0.1:8888` (docker, autostart).
**Version: 2026.12.6+410179429** (master build, from `/config`). JSON format
enabled, limiter disabled, `public_instance: false`, default safesearch 0,
autocomplete provider: duckduckgo. **261 engines in config, 80 enabled**
(after the 2026-12-09 contact_url fix — was 258/77; see the
missing-engines section).

All findings below are **live-verified** on 2026-12-09 unless marked otherwise.

## Endpoints

| Endpoint | Status | Notes |
|---|---|---|
| `GET /search?...&format=json` | verified | main search API |
| `POST /search` (form-encoded body) | verified | same params, form body |
| `GET /autocompleter?q=...` | verified | JSON: `[query, [suggestions], [], [], {extra}]` |
| `GET /config` | verified | version, categories, engine metadata (enabled, paging, time_range_support, language_support, shortcut) |

## Search parameters

| Parameter | Verified | Behavior |
|---|---|---|
| `q` | yes | required; empty → `400 {"error": "No query"}` |
| `format=json` | yes | |
| `categories` | yes | comma list, multi works (`news,it` → 148 results). **Invalid names are silently ignored** → falls back to default category; the tool must validate client-side against `/config` |
| `engines` | yes | comma list, **full engine names** (`duckduckgo`, `stackoverflow`, `google cse`). Shortcuts (`dd`) and unknown names are silently ignored → fallback to category engines. `duckduckgo,bing` correctly selects two |
| `time_range` | yes | `day|week|month|year`; invalid → `400 {"error": "Invalid value ... for parameter time_range"}` (server-validated) |
| `pageno` | yes | p2/p3 verified; engines without paging repeat their page-1 results |
| `language` | yes | e.g. `it`, `en-US`; 62 locales in config; only 19 enabled engines declare `language_support` |
| `safesearch` | yes | numeric `0|1|2` only; strings or >2 → 400 (server-validated) |
| `exclude_categories` | no | silently ignored on this build — results identical with/without |
| `!bang` in `q` | (not re-tested) | server-side feature; safe to pass through in query text |

## Response shape (`format=json`)

Top-level keys: `answers`, `corrections`, `infoboxes`, `query`, `results`,
`suggestions`, `unresponsive_engines`.

Result row fields (union, varies by category): `url`, `title`, `content`,
`engine`, `engines[]`, `score`, `category`, `publishedDate`, `thumbnail`,
`img_src`, `parsed_url`, `positions`, `priority`, `length`, `views`, `author`,
`metadata`, `pubdate`, `template`, `open_group`/`close_group`, `iframe_src`,
`audio_src`.

`unresponsive_engines` carries `(engine, reason)` pairs — a first-class
quality signal (see operational notes).

## What stays empty on this instance

- ~~`infoboxes`~~ **fixed 2026-12-09** (see missing-engines section below):
  entity queries now return infoboxes with content, source urls, and
  structured attributes, fed by the `wikidata` and `wikipedia` engines.
- `answers` / `corrections` / `suggestions`: keys exist but stayed empty in
  all probes; calculator/unit-converter plugins did not produce JSON
  answers. Treat as best-effort, do not design around them.
- `score` is per-row (hermes' built-in sorts by it) but is not normalized
  across engines; useful as tiebreak only.

### The wikipedia engine is a summary engine, not keyword search

`wikipedia.py` (build 2026.12.6) calls the **REST v1 page-summary API**
(`/{wiki_netloc}/api/rest_v1/page/summary/{Title}`) after
`query.title()`-casing the query. It returns an **infobox**, zero web
results. `engines=wikipedia` with a keyword query ("asyncio python") →
title-cased "Asyncio Python" → no such article → 404 → 0 results, no
error. It only fires when the query matches an article name
("albert einstein" → infobox). Design consequence: the pair is exposed as
`searxng_entity` (its own operation), never as an `engines` value in
`searxng_search`.

## Result volumes per probe (page 1, no limit param)

general ~20-30 · news 59 · images 264 · it 62 · general+images 303 ·
news+it 148. The API returns a full page per request; any `limit` must be a
client-side slice. No server-side count/offset beyond `pageno`.

## Operational findings (2026-12-09)

- **duckduckgo is CAPTCHA-blocked from this host right now** (also
  `duckduckgo news` suspended, `google news` CAPTCHA intermittently). The
  `general` category is effectively carried by `google cse` alone (6 enabled
  general engines: currency, duckduckgo, google cse, lingva, dictzone,
  mymemory translated). A research tool must surface
  `unresponsive_engines` so the agent knows coverage shrank.
- `science` category: europepmc/pubmed timeout, google scholar access
  denied — partial coverage; the surviving engines still return results.
- Usable enabled categories for research: `general`, `news`, `it`, `images`,
  `videos`, `science`, `scientific publications`, `files`, `packages`,
  `repos`, `q&a`, `dictionaries`, `define`, `translate`, `music`, `social
  media`, `weather`, `map`, `currency`, `books`, `web`, `wikimedia`, `blogs`,
  `radio`, `stock images`, `scientific publications`, `apps`, `software
  wikis`, `movies`, `lyrics`, `shopping`, `icons`, `cargo`, `q&a`.
- Notable enabled engines: stackoverflow/superuser/askubuntu (q&a, it),
  github, pypi, docker hub, mdn, mankier, arxiv, semantic scholar, reuters,
  bing news, brave.news, wikinews, wttr.in (weather), photon (map),
  wiktionary/wordnik/etymonline (define/dictionaries), dictzone/mymemory/
  lingva (translate), youtube/vimeo, pexels/unsplash/pinterest/500px
  (images/stock), mastodon/lemmy (social), genius (lyrics), soundcloud/
  bandcamp (music), piratebay/kickass/solidtorrents/bt4g (files).

## Missing engines investigation: wikipedia / wikidata / openstreetmap

`/config` has no `wikipedia` / `wikidata` engine at all (not even disabled).
Investigated 2026-12-09; findings:

- The instance's settings (`/home/davide/searxng/searxng/settings.yml`, 10
  lines) is `use_default_settings: true` with **no engine overrides** — the
  pruning is not user config.
- Upstream default settings for this exact build (docs.searxng.org
  "Configured Engines", 2026.12.6+410179429) list 261 engines / 80 enabled;
  the instance has 258 / 77. **Exactly 3 engines missing: `wikipedia` (!wp),
  `wikidata` (!wd), `openstreetmap` (!os)** — all enabled by default
  upstream, which also explains the 80→77 enabled delta.
- The three engines form an import chain (`openstreetmap.py` →
  `wikidata.py` → `wikipedia.py`), which is why they were investigated as a
  group, but the actual drop reason (below) was per-engine: all three
  independently require a contact URL and refuse to register without one.
- Consequences while missing: **infoboxes always empty**, no
  wikipedia/wikidata summaries in `general`, no `map` category results from
  OSM (photon still provides map search).

**RESOLVED 2026-12-09.** Container logs gave the exact cause:

```
ERROR:searx.engines.wikipedia: wikipedia engine requires general.contact_url (SEARXNG_CONTACT_URL)
ERROR:searx.engines.wikidata:  wikidata engine requires general.contact_url (SEARXNG_CONTACT_URL)
ERROR:searx.engines.openstreetmap: OSM engine requires general.contact_url (SEARXNG_CONTACT_URL)
```

Wikimedia/OSM API policies demand the instance declare a contact; the
minimal settings.yml never set it. Fix: appended to
`/home/davide/searxng/searxng/settings.yml` (dir is owned by the container
uid, needs sudo):

```yaml
general:
  contact_url: "https://github.com/TheWhiteWord"
```

then `sudo docker compose restart searxng`. Verified after restart:
261 engines / 80 enabled — exact match with upstream defaults;
`wikipedia`, `wikidata`, `openstreetmap` all restored and enabled;
infoboxes populate for entity queries. (`ahmia` and `torch` also log
"can't register engine" — unrelated, both minor, not investigated.)

## Tool design (agreed 2026-12-09, input to Phase 2 implementation)

**Principle: split tools by operation (endpoint/semantics), never by
parameter value.** Categories/engines/time_range are enum params inside one
operation, not separate tools; strategy (which category when) is skill
layer.

Four tools over this instance:

1. **`searxng_search`** — the `/search` endpoint. Params: `q`,
   `categories` (validated enum), `engines` (validated enum, **excluding**
   `wikipedia`/`wikidata` — they are summary engines, rejected with a
   redirect message to `searxng_entity`), `time_range`, `pageno`,
   `language`, `limit` (client-side slice; volumes run 60-300/page).
   `safesearch` optional. `exclude_categories` is a no-op on this build —
   skip. Payload: pruned result rows (`title`, `url`, `content`,
   `category`, `engines`, `publishedDate`, media fields when present) +
   `entity_summary` section when infoboxes came back (clearly separated,
   never mixed into rows) + `unresponsive_engines` + applied params.
   Client-side validation against a cached `/config` — the server's silent
   fallback on invalid names otherwise lies to the caller.
2. **`searxng_entity`** — the wikipedia/wikidata infobox pair as its own
   operation (`/search` with `engines=wikipedia,wikidata`, infoboxes
   only). Input: an entity name. Output: summary, source urls, structured
   attributes, or a clean "no entity matched". Rationale: the wiki pair is
   an exact-title summary lookup, not keyword search (the trap that
   returned silent 0-results when selected via `engines`); agents asking
   "facts about X" need an explicit tool for that intent.
3. **`searxng_suggest`** — `/autocompleter`, query reformulation.
4. **`searxng_catalog`** — live categories/engines from `/config`
   (annotated: engine -> categories, paging, time_range_support,
   language_support, summary-engine flags). The engine pool drifts (DDG
   captcha, science timeouts) so the catalog must be live, not hardcoded.
