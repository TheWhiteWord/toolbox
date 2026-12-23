# Hermes plugin conventions — toolbox

Rules for every category under `toolbox/`, derived from the installed Hermes
Agent source (`~/.hermes/hermes-agent` @ `2e0157dd93`, 2026-12-08) rather than
from its docs, which disagree with the code in several places (see
[Where Hermes contradicts itself](#where-hermes-contradicts-itself)).

Read this before creating a plugin or changing one. It complements the
[README Conventions](../README.md#conventions) (tool descriptions, Hermes-free
logic, stdlib only) and does not repeat them.

Audit date: 2026-12-12. Re-verify after a Hermes upgrade — every rule below is
a fact about a specific revision, not a stable promise.

---

## 1. Identity

| Rule | Why |
|---|---|
| `name:` in `plugin.yaml` is the plugin's **registry key**, its `plugins.enabled` entry, its config namespace and its skill namespace | A flat plugin's key is the manifest `name`, not the directory name (`hermes_cli/plugins_manifest.py:572`) |
| Install is **always flat**: `~/.hermes/plugins/<manifest name>/` | `_sanitize_plugin_name` rejects `/`, so a subdir install never creates a category path (`hermes_cli/plugins_cmd.py:283-306`) |
| Keep `kind: backend` for toolbox categories | `backend` is "pluggable backend for a core tool"; bundled backends auto-load, user-installed ones are gated on `plugins.enabled` (`hermes_cli/plugins_discovery.py:307-328`) |
| Match the directory name to `name:` | When overriding a bundled plugin, a differing directory name trips the impostor rule (`hermes_cli/plugins_discovery.py:228-239`) |

Config and state therefore live at `plugins.entries.<name>.settings.*` and
`<home>/plugin-data/<name>/` (`hermes_cli/plugins_state.py:79-80`).

**Check:** `grep -E '^name:' toolbox/*/plugin.yaml` must match the directory
leaf of each installed plugin under `~/.hermes/plugins/`.

## 2. Manifest fields

Declare `manifest_version: 2`. Never guess a higher number: load tolerates it
with a warning, but `hermes plugins install` **hard-rejects** anything above 2
(`pm/plugin_declarations.py:77-79`).

Fields we use, and their real effect:

| Field | Effect | Notes |
|---|---|---|
| `name`, `version`, `description`, `author` | metadata + identity | `description` is what the Plugins hub shows |
| `kind` | load gating | `backend` (see above) |
| `manifest_version` | schema level | `2` |
| `provides_tools` | **audited** | `hermes plugins validate` fails on an undeclared registration; warns on a declared-but-unregistered tool (`hermes_cli/plugin_validate.py:537-561`). Must be exact. |
| `provides_hooks` | **audited, same rule** | The hook names `register()` passes to `ctx.register_hook`. Same file, same comparison — so a hook that only registers under a non-default setting is missed by the probe, and one that registers by default must be declared or validation fails. |
| `requires_hermes` | **load-blocking** | A mismatch records an error and skips the plugin *before import* (`hermes_cli/plugins_loader.py:659-665`). Only declare it if you mean it. |
| `config_schema` | settings UI + validation | Section 4 |
| `license`, `homepage`, `tags`, `label` | presentation | Cheap; improves the catalog card |
| `python_dependencies` | **warn only** | Hermes never installs them (`hermes_cli/plugins_manifest.py:401-403`) |
| `requires_env` | install-time prompt | Bare `UPPER_SNAKE_CASE` names, written to `<home>/.env` (`hermes_cli/plugins_cmd_install.py:242-271`) |

Inert — declare only for human readers: `provides_web_providers`,
`provides_browser_providers`, `capabilities`, `emits`, `listens`, `depends`,
`hermes`. Nothing reads them (`hermes_cli/plugins_manifest.py:33-40` plus a
repo-wide grep). Registering a real web provider is a `ctx` call, not a
manifest field.

Unknown fields warn once you are on `manifest_version: 2` (debug on v1). Keep
the manifest to known keys so warnings stay meaningful.

## 3. `register(ctx)`

`register` is called **exactly once**, after the module body runs, on a worker
thread under a **10 s default deadline** (`hermes_cli/plugins_loader.py:44`,
`:703`). A timeout abandons the thread — it is never killed — and eight
abandoned loaders block further loads (`:92-103`).

| Rule | Why |
|---|---|
| All registration happens **inside** `register(ctx)`, never at import | Only `ctx.register_tool` creates the ledger entry that unload disposes and that `hermes plugins list` counts (`hermes_cli/plugins_context.py:335-345`) |
| No network I/O, no subprocess, no thread, no `spawn_task`, no writes to `~/.hermes` in `register()` | `hermes plugins validate` runs it in a probe subprocess with a scratch home, a stub `ctx.state`, defaults-only `get_config`, and a 30 s cap (`hermes_cli/plugin_validate.py:41`, `:258`, `:321-338`) |
| **Never raise** for a missing backend or optional dependency | An exception in `register()` disposes the plugin's registrations and marks it failed; other plugins are unaffected (`hermes_cli/plugins_loader.py:714-727`). Report unavailability from the handler, or gate with `check_fn` |
| Do not touch `ctx.manifest` or `ctx.plugin_config` | `manifest` raises `AttributeError` in the probe; `plugin_config` exists *only* in the probe (`hermes_cli/plugin_validate.py:256`) |
| Pair every acquire with `ctx.on_unload` | Teardown is reverse-acquisition order and best-effort (`hermes_cli/plugins_ledger.py:241-251`) |

Do not branch on `ctx.plugin_id == "hermes_validate_probe_plugin"` unless you
must: a plugin whose `register()` is already side-effect-free never needs to.

`validate` sees **one** configuration: the probe's `get_config` returns the
default you pass to it, so a conditional registration is audited against
whichever branch those defaults select. Declare the capability that branch
registers — and remember the other branch is exercised only by a live load.

## 4. Configuration

**Rule: `config_schema` is the only declaration of plugin settings, and
`ctx.get_config` is the only reader.**

Values live at `plugins.entries.<plugin_id>.settings.<key>`.
`ctx.get_config(key, default)` walks `settings.*`, then the legacy `config.*`,
then your default, stopping at the first missing segment
(`hermes_cli/plugins_context.py:80-90`). The schema is *not* consulted on read:
a key absent from `config_schema` still resolves if it is in YAML.

Schema shape per key: `type` (`str|int|float|bool|list|dict|secret`),
`default`, `description`, and optionally `choices`, `required`, `label`.
Declaring `type` **and** `default` is what keeps the load silent and the
settings form useful — `required: true` with no default warns on every load
(`hermes_cli/plugins_manifest.py:218-224`).

Two writers with different behaviour:

| Writer | Validation |
|---|---|
| Settings UI / `hermes plugins config` (`save_plugin_settings`) | Rejects unknown keys, wrong types, out-of-`choices` values, and secrets; **no coercion** (`hermes_cli/plugins_settings/fields.py:136-153`) |
| `ctx.set_config` (the plugin's own path) | **No schema check at all** (`hermes_cli/plugins_state.py:66-90`) |

A wrong type in a hand-edited `config.yaml` is only *warned* about at the next
load (`hermes_cli/plugins_manifest.py:225-235`). So coerce defensively in your
own code: `int(ctx.get_config("timeout_s", 300))`.

Other rules:

- **Never read `config.yaml` yourself.** Hand-parsing a top-level
  `<plugin>:` block bypasses validation, the settings UI, per-profile homes,
  and the probe's stub.
- **One exception: inheriting a core preference.** When Hermes already owns a
  core key that answers the same question — `tts.<provider>.voice` for a
  speech plugin — read it as the *lowest-precedence* fallback beneath your own
  setting, through `hermes_cli.config.load_config()` at a dotted path, never by
  hand-parsing YAML. `get_config_value` is unusable here: it is schema-gated
  and *prints* rather than returns for keys it does not know.
  Precedence is: plugin setting → core key → your constant. To make the middle
  step reachable, the corresponding `config_schema` key must default to `""`
  (an unset key otherwise resolves to your non-empty default and the
  inheritance never fires). Never invent the core key: if Hermes has no such
  key, there is nothing to inherit.
- **A key may not start with `model`, `plugins`, `security` or `settings`.**
  Those are reserved core roots (`hermes_cli/plugins_state.py:14`) and
  `ctx.get_config` **raises** `ValueError` for them. A defensive getter that
  catches every exception turns that raise into "value absent", so the setting
  is silently ignored and never appears in the settings form (whose renderer
  skips the same key). Name it `vision_model`, not `model`.
- **A schema `default:` is display-only.** `get_config` returns the default
  *you pass* for an unset key — the schema is never consulted on read — so
  `default: "pocket_tts"` in YAML plus `get("tts_model", "")` in code yields
  `""`. Pass the constant: `get("tts_model", DEFAULT_TTS_MODEL)`, keep the
  constant in code, and pin it to the manifest with a test.
- **A `choices` list is what makes a field a picker.** `config_schema` is read
  verbatim from the installed `plugin.yaml`; there is no hook to fill choices
  from a backend, so a picker's list is maintained by hand. `save_plugin_settings`
  refuses a value outside `choices`, so a stale list blocks the newer value —
  keep it current.
- **No absolute user paths as defaults.** Derive defaults from
  `Path.home()` / `tempfile.gettempdir()` or make the key required.
- Credentials use `type: secret`, which stores the value in `.env` under
  `env:` or `<PLUGIN_ID>_<KEY>` — and therefore **`get_config` will not return
  it**; read the env var (`hermes_cli/plugins_settings/fields.py:66-74`).
- Keep the env-var fallback for non-Hermes consumers, but name it after the
  key and document it once.

## 5. Tool handlers

A handler returns either

1. a **`str`** (conventionally `json.dumps(payload)`), or
2. exactly `{"_multimodal": True, "content": [...]}` with `content` a list.

A plain `dict` is **rejected** as `tool_result_contract`
(`tools/registry.py:996-1012`).

- Catch expected failures and return `json.dumps({"error": "..."})`. Anything
  you let escape becomes an opaque `Tool execution failed: <ExcType>: <msg>`
  with the traceback only in the log (`tools/registry.py:1027-1048`).
- Signature: `handler(args)` or `handler(args, **kwargs)` — the dispatcher
  injects extra kwargs by inspection (`tools/registry.py:1028-1031`).
- `check_fn` is **not** a registration-time probe. It runs when tool
  definitions are built, cached 30 s, with a 10 s timeout, and **a raise means
  "tool unavailable"** (`tools/registry.py:208-211`, `:413-470`). Keep it
  cheap and non-raising; prefer returning `True` and reporting backend
  failures from the handler, as `toolbox-web` does.
- One toolset string per tool so Hermes can toggle per profile × platform.
- `is_async: True` only when the handler really is an `async def`.

## 6. Timeouts — the hard ceiling

Plugin tools are always **sequential barriers** (they are absent from
`_PARALLEL_SAFE_TOOLS`, a name allowlist in
`agent/tool_dispatch_helpers.py:36-47`). Their deadline resolves
`timeouts.tools.sequential_call` → `timeouts.tools.concurrent_batch` → env
`HERMES_CONCURRENT_TOOL_TIMEOUT_S` → **420 s** default
(`agent/tool_executor.py:144`, `:857-864`).

**You cannot raise your own deadline.** `execution_timeout` and
`deadline_floor` exist on the registry entry but are not exposed by
`ctx.register_tool` (`tools/registry.py:168`, `:176-179` vs
`hermes_cli/plugins_context.py:302-307`).

Consequences for any handler that polls:

- Keep the internal budget comfortably under 420 s (~300 s) and make it a
  config key.
- Return a resume handle (`job_id`, `next_offset`) **before** the budget ends,
  never after.
- On timeout the run is abandoned with a terminal event but the worker thread
  is not killed — a runaway poll keeps running invisibly.
- Never block on `input()`; there is no interactive channel.

## 7. Skills

**A `skills/` directory inside a `plugin.yaml` plugin is never scanned.**
There is no auto-discovery for native plugins — only `plugin.json` packages
get `skills/*/SKILL.md` registered automatically
(`hermes_cli/plugins_loader.py:836-840`).

Register each one explicitly, from `register()`:

```python
from pathlib import Path
for md in sorted((Path(__file__).parent / "skills").glob("*/SKILL.md")):
    ctx.register_skill(md.parent.name, md)
```

Rules (`hermes_cli/plugins_content.py:42-60`):

- Name must match `[a-zA-Z0-9_-]+` and must not contain `:`. It is exposed as
  `<plugin name>:<name>` — e.g. `toolbox-web:web-research`.
- The path must exist or it raises `FileNotFoundError` — guard the glob so a
  missing optional skill cannot fail `register()`.
- Registered skills are **read-only** (not editable via `skill_manage`), are
  not copied into `~/.hermes/skills/`, and vanish when the plugin is disabled.

**Profile-list exposure.** `hermes skills list` does not enumerate skills
registered by a plugin at runtime (`toolbox-web:web-research`). If a plugin
skill must appear as a normal local skill in a profile, symlink it into
that profile's skills tree, pointing at the installed plugin skill:

```bash
mkdir -p ~/.hermes/profiles/<profile>/skills/<category>
ln -s ~/.hermes/plugins/<plugin>/skills/<skill> \
  ~/.hermes/profiles/<profile>/skills/<category>/<skill>
```

Do this only for profiles with the plugin enabled, so a disabled plugin
does not leave a dangling/unwanted skill. Precedent:
`researcher/skills/research/web-research` is a local copy (now stale);
`dev/skills/audio/voice-design` is a symlink to the current installed
plugin skill. Prefer the symlink so plugin updates propagate.

## 8. Verifying a plugin

```bash
hermes plugins validate <name>          # capability probe: declared vs actual
hermes plugins list                     # loaded?, tools registered?, errors
python -m compileall -q toolbox/<cat>   # syntax
python tests/test_<cat>.py              # logic tests, outside Hermes
```

`hermes plugins validate` is the authority on declared-vs-registered drift: an
undeclared tool is a **failure**, a declared-but-missing tool is a **warning**.
It does **not** audit skills, web providers, or browser providers
(`hermes_cli/plugin_validate.py:537-541`), so those need manual checks.

After installing or reinstalling, confirm the installed copy matches the repo —
a stale `~/.hermes/plugins/<name>/` is silent and total:

```bash
diff -r --exclude=__pycache__ ~/.hermes/plugins/<name> toolbox/<cat>
```

`--force` replaces changed files but **keeps files the source no longer has**,
so a deleted file lingers in the installed copy until removed by hand — the
`diff` reports it as `Only in …`.

## 9. Repo-level rules (already in the README, restated as tests)

- Logic modules import **zero** Hermes code — plain HTTP/filesystem, unit
  testable outside Hermes (`python tests/test_<cat>.py`). The plugin layer is
  schemas + thin handlers.
- Stdlib only. No vendor SDKs.
- Tool descriptions are for the agent as consumer: what it does, when to pick
  it over its siblings. No endpoints, config keys, or pipeline mechanics.
- A category never imports another category.

## 10. A README per plugin, and a `docs/` that earns its place

### `README.md` is mandatory, at the plugin root

It is the **architecture document** for that category, and its reader is
someone — human or agent — who has just landed in the directory knowing
nothing. If they cannot answer "what is this, how is it wired, how do I run
it, what can I safely change" from the README alone, the README is wrong.

Required, in this order:

1. **What it is** — two or three lines. What the tools do, what they sit on
   top of, what must be running.
2. **File map** — one line per file, saying what lives in it.
3. **Data flow** — how a call travels: entry point → handler → logic module →
   backend → back, and where output is shaped.
4. **Configuration** — the keys, their source, their defaults.
5. **Testing** — the exact commands, and what each suite covers.
6. **Install and verify** — the commands, including the `diff` that catches a
   stale install (§8).
7. **Deliberate choices** — what is intentionally not handled, so the next
   reader does not "fix" a decision.

Banned, because the repository already remembers it:

- history — phases, "we first tried", "agreed on `<date>`", what an earlier
  version did, resolved incidents;
- changelogs and per-version notes (that is `git log`);
- TODOs describing work that was dropped;
- comments or prose explaining a decision that is visible in the code.

Target 60–120 lines. Longer means a section belongs in `docs/`.

### `docs/` holds only what describes the system as it is now

Keep a document there when it describes something the code depends on and
that cannot be re-derived from the code quickly:

- an external API surface (endpoints, options, response shapes, error
  shapes) — the backend's contract, verified against its source or a live
  instance;
- an operational procedure (how a service is wired, how to fix a known
  failure);
- a protocol or file format.

Delete the moment it becomes history: plans, phase tables, gap analyses, job
specs, "why we changed this last month". `git log` keeps them forever, and a
reader standing in the directory is not helped by them. There is no `plan.md`,
`todo.md`, `job-*.md`, `*-analysis.md` or `CHANGELOG.md` inside a plugin.

Every file left in `docs/` is linked from the README. A doc nobody links is
either linked or deleted — unused documentation rots into a lie.

---

## Where Hermes contradicts itself

Do not encode these in a plugin; they are traps we have already hit.

| # | Issue |
|---|---|
| 1 | `manifest_version > 2` "warns and loads" per `plugins_manifest.py:3` — but `hermes plugins install` **hard-rejects** it (`pm/plugin_declarations.py:77-79`) |
| 2 | `plugins_settings/fields.py:5-8` claims `ctx.set_config` is "the same writer" — same storage, but **no validation** |
| 3 | `tools/registry.py:1064` says "plugin tools can declare" a `deadline_floor` — unreachable through `ctx.register_tool` |
| 4 | The validate probe exposes `plugin_config` (absent at runtime) and lacks `manifest` (present at runtime) |
| 5 | `provides_web_providers` / `provides_browser_providers` are accepted manifest fields with **no reader anywhere** |
| 6 | The probe audits tools/hooks/middleware only, so skills and provider registrations are never diffed against declarations |

---

## Audit — what the conventions found

Every category has been brought into line under these rules. The table is
kept as the record of what was found and where the rule for each item lives —
new categories should be checked against the same list.

| # | Issue | `audio` | `vision` | `web` | Fix |
|---|---|---|---|---|---|
| 1 | `config_schema` absent, config hand-parsed from a top-level `<plugin>:` block in `config.yaml` | **fixed 0.3.0** | **fixed 0.3.0** | **fixed 0.4.0** | §4 |
| 2 | Hardcoded absolute user path as a default | **fixed 0.3.0** (`~/Music`) | — | **fixed 0.4.0** | §4 |
| 3 | No `manifest_version: 2` | **fixed 0.3.0** | **fixed 0.3.0** | **fixed 0.4.0** | §2 |
| 4 | `provides_tools` accuracy | ok | ok | ok | §2 |
| 5 | Bundled `skills/` never registered via `ctx.register_skill` | **fixed 0.8.0** | n/a | **fixed 0.4.0** | §7 |
| 6 | Installed copy stale vs repo | **fixed 0.3.0** | **fixed 0.3.0** | **fixed 0.4.0** | §8 |
| 7 | Internal poll budget not tied to the 420 s ceiling | n/a | n/a | **fixed 0.4.0** | §6 |
| 8 | Missing presentation fields (`license`, `homepage`, `tags`) | `homepage` + `tags` | `homepage` + `tags` | `homepage` + `tags` | §2 |
| 9 | No plugin `README.md`; `docs/` carries plans, phase tables and job specs | **fixed 0.3.0** | **fixed 0.3.0** | **fixed 0.4.2** | §10 |

All four categories are compliant and verified with `hermes plugins validate`
on both the repo directory and the installed copy. No `license` is declared
anywhere: the repository has no licence file, and inventing one would be worse
than the warning.

`toolbox/utils` joined last and has no tool surface at all: it registers TTS and
transcription providers, so `provides_tools` is legitimately absent and the
"declared tools — matches registrations" check has nothing to compare. A
provider adapter must import Hermes's ABC, which is the one place the
"logic modules carry zero Hermes imports" rule bends — the adapter stays a thin
shim over a Hermes-free transport module, and the transport is what the tests
cover.

Defects found while applying the conventions, each now covered by a test:

| Category | Defect | Fix |
|---|---|---|
| `audio` | `read_file_text` called `os.path.expanduser` without importing `os` — every `input_file` call raised `NameError`, and no test touched that path | `Path(path).expanduser()` |
| `vision` | the handler indexed `args["task"]` / `args["images"]`, so a call missing one returned the bare string `"'images'"` | both are checked and named |
| `web` | nine, all in the view layer: a string `must_contain` split into single-character needles (a false positive), ASCII-only tokenizer, per-passage rather than total budget, `toc` unbounded on index pages, block-vs-page counting disagreement, views applied to HTML, raw `int()`/`re.error` messages, and no aggregate cap on a crawl payload | fixed in v0.4.1; each has a regression test |

The last deviation from §3 — `vision`'s registration-time `/v1/models` read,
kept for a `model` enum — is gone. The enum was the wrong trade: a schema
built from a live list goes stale the moment a model is hot-added to swap, and
it made load depend on a backend. The model id is now a plain string resolved
per call (asked → configured → first vision-capable id reported → constant),
which is the same shape as `voice` in `audio`. Nothing in any plugin reaches
the network inside `register()`.
