# toolbox-web

Nine agent tools over two local HTTP backends: **SearXNG** for search,
**Firecrawl Local** for page extraction, plus a file writer for what the agent
produces. No API key, no MCP server, no bundled engine — both backends must
already be running.

| Backend | Default | Serves |
|---|---|---|
| SearXNG | `http://127.0.0.1:8888` | `searxng_search`, `searxng_entity`, `searxng_suggest`, `searxng_catalog` |
| Firecrawl Local | `http://localhost:3002` | `firecrawl_scrape`, `firecrawl_map`, `firecrawl_crawl`, `firecrawl_batch_scrape` |

## Files

| File | Contents |
|---|---|
| `plugin.yaml` | manifest v2, `config_schema`, `provides_tools` |
| `__init__.py` | `register(ctx)`: binds the config resolver, registers the 9 tools, registers the bundled skill |
| `tool.py` | the 9 JSON schemas, their thin handlers, config resolution, deadline clamp, view application |
| `searxng.py` | SearXNG HTTP: search, entity, suggest, catalog; `/config` cache + client-side validation |
| `firecrawl.py` | Firecrawl v2 HTTP: scrape, map, crawl, batch scrape; job polling, screenshot to file |
| `views.py` | the markdown view model: parse, toc, section, focus, must_contain, truncate, apply |
| `save.py` | verbatim file writes: path resolution, derived names, overwrite guard, size cap |
| `skills/web-research/` | the research skill: `SKILL.md` + routing references |
| `docs/` | the two backend API surfaces the code depends on |

Logic modules (`searxng.py`, `firecrawl.py`, `views.py`, `save.py`) import no
Hermes code and no third-party package — plain `urllib`, `re`, `json`,
`pathlib`. They are importable and testable without Hermes.

## Data flow

```
agent → registry.dispatch
      → tool.handle_*          args → _config() → logic module
      → searxng.* / firecrawl.*  HTTP to the backend, response pruned to a dict
      → views.apply (scrape/batch/crawl only)   markdown → the requested view
      → save.write (web_save)  composed content → verbatim UTF-8 file
      → json.dumps(...)        always a JSON string, never a dict
```

`tool._config()` reads settings through a resolver bound by `__init__.py` to
`ctx.get_config`. Unbound — tests, other applications — it falls back to env
vars (`SEARXNG_URL`, `FIRECRAWL_API_URL`) and then constants, so the logic
modules never need to know Hermes exists.

Errors are data: every handler catches its own failures and returns
`{"error": "..."}`. Nothing raises out of a handler.

## Configuration

Set via `hermes plugins config toolbox-web` (declared in `plugin.yaml`, stored
at `plugins.entries.toolbox-web.settings.*`):

| Key | Default | Meaning |
|---|---|---|
| `searxng_url` | `http://127.0.0.1:8888` | SearXNG base, JSON format required |
| `firecrawl_url` | `http://localhost:3002` | Firecrawl Local base |
| `screenshot_dir` | `~/Pictures/toolbox-web` | where screenshot PNGs land |
| `save_dir` | `~/Documents/toolbox-web` | where `web_save` puts a file when no path is given, or the path is a directory |
| `job_deadline_s` | `240` | crawl/batch poll budget, clamped to 360 |
| `max_chars` | `12000` | per-read cap |
| `batch_max_chars` | `48000` | total for one crawl/batch payload, shared across pages |

Both path keys declare the `~/...` form, so the settings form shows the real
location and `~` expands per call — no absolute home path is baked in, and the
path follows whichever user runs the process. The schema default is
display-only (`get_config` returns the caller's default, never the schema's),
so an unset key falls through to the same path derived in `_config()`.

`job_deadline_s` cannot exceed 360: the executor runs plugin tools as
sequential barriers under a 420 s deadline and exposes no way to raise it. A
longer budget would be cut off mid-poll, losing the partial pages and the
`job_id` that the tool promises to return.

## Read views

`firecrawl_scrape` takes a view instead of the whole page: `focus` (passages
that answer a question), `toc` (outline with `sN` ids), `section` (one
heading), `must_contain` (presence verdicts), plus `max_chars`/`offset` for
bounded, resumable reads. `focus`, `toc` and `must_contain` are mutually
exclusive; `section` narrows the other two.

Views are **local post-processing over the markdown the backend returns**, not
a Firecrawl capability. That is deliberate: the transport contract stays
`formats` in, `{url, title, status_code, engine, markdown}` out, so changing
the scraper costs nothing in the tool layer. See `docs/firecrawl-api.md`.

## Testing

Tests live at the repo root, not in the plugin:

```bash
python3 tests/test_searxng.py     # validation, pruning, entity, suggest, catalog
python3 tests/test_firecrawl.py   # scrape/map/crawl/batch, screenshots, jobs, handlers
python3 tests/test_views.py       # the view model, end to end
python3 tests/test_save.py        # path resolution, verbatim writes, the guards
```

No network and no Hermes: HTTP is a stubbed `_request`, the clock is patched,
and the config resolver is unbound.

## Install and verify

```bash
hermes plugins install "file:///mnt/AI/Projects/toolbox#toolbox/web" --force --enable
hermes plugins validate toolbox/web
diff -r --exclude=__pycache__ ~/.hermes/plugins/toolbox-web toolbox/web
```

The install clones from git HEAD, so **commit before installing** — uncommitted
work is silently left out. `--force` replaces files but keeps any file the new
source no longer has, so after deleting a file remove it from the installed
copy too. The `diff` is the only reliable check that the running copy matches
the working tree.

## Deliberate choices

- **Backends must be running.** `check_fn` returns `True` unconditionally so
  the tools are always listed; an unreachable backend is reported by the
  handler with the URL it tried. Do not turn `check_fn` into a probe — it
  would hide the tools and cache the "down" state.
- **Category and engine names are validated client-side** against a cached
  `/config`. SearXNG silently ignores unknown names and falls back to the
  default tab, which would look like "no results in that scope".
- **One toolset per tool**, so Hermes can toggle them per profile and platform.
- **Depth is not a tool.** There is no `deep_research` composite: the agent
  loop plus the skill is the depth, and a monolithic tool would take judgment
  away from the caller.
- **Screenshots are files**, not inline image data — a base64 page in the
  context window is the problem, not the solution.
- **`web_save` writes verbatim and refuses instead of truncating.** The file
  is the caller's own bytes: no view, no header, no envelope, so composed
  markdown arrives as composed and a saved JSON document still parses. Past
  the 48k cap it returns an error — a silently shortened research file is
  worse than a failed call.
- **Any absolute path is allowed.** A research task may target a project
  folder, so `web_save` is not fenced to `save_dir`; the guard against
  accidents is the overwrite rule, not a sandbox. Empty `save_dir` means the
  default directory, never "save nowhere". A relative path resolves inside
  `save_dir`, so a filename the agent picks never lands in whatever the
  process working directory happens to be.
- **Saving is a separate call, never a side effect of reading.** A scrape
  stays a read, so the screenshot is still the only implicit write in the
  category, and the agent decides what deserves to outlive the session.
