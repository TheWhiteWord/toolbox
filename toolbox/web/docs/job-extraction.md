# Job ONE — extraction: read less, keep the evidence

Status: **executed 2026-12-12** — `toolbox-web` v0.4.0, installed and
validated. Results in [Result](#result).
Conventions this job must satisfy: [docs/hermes-plugin-conventions.md](../../docs/hermes-plugin-conventions.md).

## Goal

Make `toolbox/web`'s extraction side return *the part of the page that answers
the question* instead of a whole markdown dump, and fix the correctness debt
that sits in the same files.

## Non-goals (decided — do not reopen)

- **Not** porting DonSeTch's fetch engine. Its extraction path is ~90k lines of
  Rust (`fetch` + `crates/fetch` ≈ 49k, `extract` 22k, `pdf` 8.6k, `detect`
  4.8k, `browser` 3.2k) behind a 45 MB binary. Unreachable under this repo's
  stdlib-only rule, and any partial reimplementation is a regression against
  `firecrawl-local`.
- **Not** removing `firecrawl-local`. It is a 24 MB cargo binary idling at
  22.5 MB RSS, already wired to flatpak Chrome (JS rendering + screenshots
  verified, `firecrawl-api.md:52-68`). Removing it buys nothing and costs the
  browser.
- **Not** touching the search side (`searxng.py` + the four `searxng_*` tools).
  It is strictly better than any alternative over the same backend.
- **Not** a crawl digest with `pN` page handles. Deferred; see
  [Deferred](#deferred).

## Why the view model is the whole point

`firecrawl_scrape` currently returns the full markdown of a page. Real research
targets come back 50–135 KB, and an agent that reads three of them has spent
its context on navigation, footers, and sidebars. The measured claim from the
DonSeTch comparison is not about their engine — it is that choosing an excerpt,
a section, or an outline *before* reading is what keeps a research loop cheap.

That mechanism is pure post-processing over markdown we already have. It needs
no engine, no network, and no new dependency.

---

## Work items

| ID | Item | Blocking | Est. |
|---|---|---|---|
| J1-1 | Config: `config_schema` + `ctx.get_config` resolver, kill hardcoded paths | yes | S |
| J1-2 | Register the `web-research` skill (it has never loaded) | yes | XS |
| J1-3 | Manifest v2 + presentation fields | yes | XS |
| J1-4 | Deadline coupling: internal budget under the 420 s ceiling | yes | S |
| J1-5 | View model: `focus`, `toc`, `section`, `must_contain`, `offset` | — | L |
| J1-6 | Skill + docs update for the new views | — | S |

Do J1-1…J1-4 first: they are correctness, they are small, and J1-5 rides on
top of the config they introduce.

### J1-1 — Config

Add `config_schema` to `plugin.yaml`; `_config()` switches to
`ctx.get_config`. Handlers never receive `ctx`, so bind a resolver at
registration:

```python
# tool.py
_CONFIG_GETTER = None
def bind_config(getter) -> None:
    global _CONFIG_GETTER
    _CONFIG_GETTER = getter
```

`register(ctx)` calls `tool.bind_config(lambda k, d: ctx.get_config(k, d))`
inside a `try/except`. `_config()` uses the getter when bound and falls back to
env vars + defaults otherwise — that is what keeps `tests/` runnable outside
Hermes and what makes the validate probe work (it returns defaults).

Keys:

| Key | `type` | `default` | Notes |
|---|---|---|---|
| `searxng_url` | `str` | `http://127.0.0.1:8888` | env fallback `SEARXNG_URL` |
| `firecrawl_url` | `str` | `http://localhost:3002` | env fallback `FIRECRAWL_API_URL` |
| `screenshot_dir` | `str` | `""` | empty resolves to `~/Pictures/toolbox-web` **at call time**, never at import |
| `job_deadline_s` | `int` | `240` | see J1-4 |
| `max_chars` | `int` | `12000` | default read cap |

**Acceptance:** no `"/home/davide"` literal anywhere in `toolbox/web`; settings
appear in `hermes plugins config toolbox-web`; a config.yaml edit takes effect
without a code change; `python tests/test_firecrawl.py` still passes with the
getter unbound.

### J1-2 — Register the skill

`toolbox/web/skills/web-research/SKILL.md` has **never reached an agent**: the
installed plugin is `0.2.0` and predates it, and native `plugin.yaml` plugins
get no `skills/` auto-discovery at all — registration is a `ctx` call
(`hermes_cli/plugins_loader.py:836-840` is portable-only).

```python
# register(), after tools
try:
    for md in sorted((Path(__file__).parent / "skills").glob("*/SKILL.md")):
        ctx.register_skill(md.parent.name, md)
except Exception:          # a missing/broken skill must not fail the plugin
    pass
```

Resolvable as `toolbox-web:web-research`. Name must match `[a-zA-Z0-9_-]+`.

**Acceptance:** `skills_list` shows `toolbox-web:web-research` with the plugin
enabled and it disappears when disabled; deleting `skills/` from a test copy
still loads the plugin without error.

### J1-3 — Manifest

`manifest_version: 2`, `author`, `license`, `homepage`, `tags`, version
`0.4.0`. Keep `provides_tools` exact — `hermes plugins validate` fails on an
undeclared registration. Do not add `provides_web_providers` (inert).

**Acceptance:** `hermes plugins validate toolbox-web` passes with no
unknown-field warning.

### J1-4 — Deadline coupling

Plugin tools are always sequential and capped at 420 s
(`agent/tool_executor.py:144`); `ctx.register_tool` cannot raise it. Today
`JOB_DEADLINE = 300.0` is hardcoded in `firecrawl.py` and the handlers never
pass a `deadline`, so the two are unlinked — raise `limit` on a slow site and
the call dies mid-poll, losing the partial pages *and* the `job_id` that the
docstring promises.

- Add `deadline` plumbing: `handle_crawl` / `handle_batch` pass
  `deadline=cfg["job_deadline_s"]`.
- Clamp in the handler to `<= 360` and, when clamped, add
  `"deadline_clamped": true` to the payload rather than failing.
- Keep the existing partial-data + `job_id` return path as the only exit at
  the budget.

**Acceptance:** a stubbed poll loop that never completes returns partial data +
`job_id` at the configured deadline; a config value of `9999` is clamped to
360; the unit test asserts the elapsed poll count matches the deadline.

### J1-5 — View model

New module **`toolbox/web/views.py`** — Hermes-free, stdlib only, pure
functions over a markdown string. Transport stays in `firecrawl.py`; views are
applied in `tool.py` so `scrape`, `batch_scrape` and `crawl` share one
implementation. `views.py` is unit-testable with no HTTP at all.

#### Document model

```
parse(markdown) -> Doc
  headings: [Heading(level, title, sid, start, end)]
  blocks:   [Block(kind, text, path, sid)]     kind ∈ para | list_item | table_row | code
  chars:    int
```

`sid` is `s1…sN` assigned in document order to headings only, so it is stable
across calls on the same page. Every block carries the `path` of its enclosing
headings (`["## API", "### Cancellation"]`).

#### Views (mutually exclusive)

| View | Params | Returns |
|---|---|---|
| full (default) | `max_chars`, `offset` | markdown, `next_offset`, `truncated` |
| `focus` | `focus`, `max_chars` | best-first passages: `{score, section, text}`, `fell_back_to_outline: bool` |
| `toc` | — | `{sections: [{id, level, title, path, chars}], total_chars}` |
| `section` | `section` (`s3` or a heading title) | that section + subsections, with its `id` |
| `must_contain` | `must_contain` (≤8, strings or `/regex/flags`) | per-needle `{needle, verdict, count, sections, excerpts}`, plus `overall` |

- `focus` scoring: tokenized query (lowercase, punctuation stripped, small
  embedded stopword set) scored per block by summed term rarity within the
  document, with an adjacency bonus for consecutive query terms and a bonus
  when a query term appears in the block's section path. Miss → fall back to
  the outline rather than returning nothing.
- `must_contain` normalizes case and whitespace when matching literals;
  `verdict` is `match` / `partial` (matches exist only outside the requested
  section) / `no_match`.
- `section` narrows `focus` and `must_contain`; combining `focus` with `toc`
  is an error returned as `{"error": ...}`, not an exception.
- Measured in characters, so `max_chars` and `offset` mean the same thing in
  every view.

Schema changes to `firecrawl_scrape`: `focus`, `toc`, `section`,
`must_contain`, `max_chars`, `offset`. `firecrawl_batch_scrape` and
`firecrawl_crawl` gain `max_chars` only (per page).

Two phases so the value lands early:

- **J1-5a** — `parse` + `max_chars`/`offset` + `focus` + `must_contain`.
- **J1-5b** — `toc` + `section`.

**Acceptance:** a 100 KB real page read with `focus` returns under 3 KB and
the top passage actually contains the answer; `toc` ids round-trip into
`section`; `must_contain` on a present phrase reports `match` with an excerpt,
on an absent one `no_match`, and never a false `no_match` for a phrase that
exists outside the narrowed section.

### J1-6 — Skill and docs

- `skills/web-research/references/firecrawl-extract.md`: document the views and
  when to pick each; keep the escalation ladder, add "read the outline before
  the body".
- `SKILL.md` routing table: add a row for "does this page mention X" →
  `must_contain`, "where is the answer" → `focus`.
- `docs/firecrawl-api.md`: note that views are local post-processing, not a
  backend capability.

---

## Test plan

`tests/test_views.py` (new, no network):

| Case | Asserts |
|---|---|
| heading/block parse | sids in document order, block paths correct, nested levels |
| `focus` hit | expected passage ranks first on a synthetic doc |
| `focus` miss | falls back to outline, does not return empty |
| `must_contain` literal + regex | verdicts, counts, excerpts |
| `must_contain` outside section | `partial`, not `no_match` |
| `toc` → `section` round-trip | section text matches the source slice |
| `max_chars` / `offset` | no loss, no overlap, terminates |
| mutually exclusive views | error payload, no raise |

`tests/test_firecrawl.py` (extend): deadline plumbing, clamp at 360, partial
return carries `job_id`.

`tests/test_searxng.py`: untouched, must stay green.

Live verification against `firecrawl-local` on `:3002` (it is up):

1. `https://docs.python.org/3/library/asyncio-task.html` — `toc`, then
   `section` on the cancellation heading, then `must_contain ["cancelled"]`.
2. `https://doc.rust-lang.org/std/vec/struct.Vec.html` — `max_chars` +
   `offset` continuation, no gaps.
3. A Stack Overflow thread — `focus "accepted answer"` keeps code blocks
   intact.
4. Record `chars` before/after per call. Success = an order of magnitude
   reduction on all four with the answering passage present.

## Rollback

Each item is independent. J1-5 lands behind the default full-read path, so a
page requested without view params behaves exactly as today — reverting is
removing the params, not reverting code.

## Deferred

- Crawl digest with `pN` page handles (needs a page store; separate job).
- `since_last` diffing (needs the same page store).
- Inline multimodal screenshots instead of a `MEDIA:<path>` file. The
  dispatcher accepts `{"_multimodal": True, "content": [...]}`
  (`tools/registry.py:996-1012`), so this is cheap — but it changes the skill's
  contract, so it belongs in its own job.
- Porting anything from DonSeTch's engine.

## Open questions

1. Default `max_chars` 12000 or 16000? 12000 is the conservative pick; a
   hundred-page crawl is where it shows.
2. Should `focus` return one merged passage or up to N separate ones? Start
   with N=5 separate — merging hides section boundaries the agent needs to
   cite.
3. Do the search tools need the same treatment? No — their payload is already
   pruned per row.

## Result (2026-12-12)

All items landed except the deliberately deferred ones. Measured live against
`firecrawl-local` on `docs.python.org/3/library/asyncio-task.html`
(62,294 chars of markdown):

| Read | Payload | Finding |
|---|---|---|
| full (`max_chars` 200000) | 62,294 chars | baseline |
| default read | 12,000 chars + `next_offset` | capped and resumable |
| `toc` | 22 sections, 3.1 KB | `s6` = "Task cancellation", 1,537 chars |
| `section s6` | 1,537 chars | the whole cancellation section |
| `focus "how do I cancel a task"` | 5 passages, 2.6 KB | top passage under "Task cancellation" |
| `must_contain ["shield","CancelledError",/regex/]` | match / match / no_match | `overall: partial` |

Other live checks: `batch_scrape` applies `max_chars` per page; a 404 still
reports `status_code: 404` with its body; a Stack Overflow thread resolves
literal and regex needles (118 and 7 matches) and reports an absent one as
`no_match`.

Two flaws the live run caught, both fixed before the commit: heading titles
kept link markup (`[Task cancellation](https://…#id5)` → "Task cancellation"),
and `focus` ranked a code block that merely mentioned both query words above
the section that actually answered — coverage is now weighted above term
rarity, and a block whose section path hits the query outranks one that does
not.

Tests: `tests/test_views.py` (21 checks, new) plus 4 new checks in
`tests/test_firecrawl.py`; all five suites in `tests/` pass.
`hermes plugins validate` passes on both the repo directory and the installed
copy, which registers 8 tools and the `web-research` skill.

Still open: `hermes plugins config toolbox-web` renders the new settings, but
no agent session has run against the new views yet — first real use is the
honest verification. Deferred items unchanged.

## Verification pass (2026-12-12)

Job ONE was re-verified by driving the **real Hermes registry**
(`tools.registry.dispatch`, with argument validation and result
normalisation) and a live matrix across page shapes, not just the handler
functions. Eight defects surfaced and were fixed:

| # | Found | Effect | Fix |
|---|---|---|---|
| 1 | `must_contain: "shield"` (a string, not a list) | iterated into six one-character needles and reported `overall: match` — a **false positive** an agent would trust | `_needle_list` coerces |
| 2 | `max_chars: "big"` | raw `int()` text as the error | `_int_arg` → clean `ViewError` |
| 3 | Non-ASCII queries | `[a-z0-9_]+` cut accents: `attività` → `attivit` | Unicode `[^\W_]+` |
| 4 | A view with `formats: ["html"]` | parsed HTML as markdown, garbage outline | refused with a clear error |
| 5 | `focus` on a huge page | per-passage cap only: 5 × `max_chars` | one shared budget |
| 6 | `must_contain` counting | `count` (blocks) disagreed with `count_on_page` (markdown); a heading mention read as `partial` | count over the page text |
| 7 | `toc` on an index page | unbounded: hundreds of headings | capped, with `total_sections` + `truncated` |
| 8 | `/(unclosed/` needle | bare `re.error`, no needle named | wrapped with the needle |

Plus one gap the live crawl exposed: `max_chars` was per page, so a 25-page
crawl returned 100 KB+ in one result. `apply_to_pages` now bounds the whole
payload with `batch_max_chars` (default 48 000) shared across pages, each
page keeping its own `next_offset`. Measured: 25 pages → exactly 48 000
characters returned, all 25 resumable.

Live matrix, all with a correct top hit and no failures: Wikipedia (281 KB),
GitHub, PEP 8, `example.com` (156 chars), Hacker News, rust-lang, a Stack
Overflow thread, a 41 KB arXiv PDF (`engine: local-pdf`, 36-section toc,
`focus` correct). Edge cases exercised: `offset` past the end, empty
markdown, unknown section id, 404 body, blank query, 9 needles, conflicting
views. Parse cost is ~1 ms on a 281 KB page; every call was dominated by
network.

Tests: `tests/test_views.py` now 33 checks; all five suites pass.
