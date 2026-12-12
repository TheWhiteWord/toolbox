# toolbox-vision

One tool, `vision_analyze_task`, over **llama-swap**'s vision models. Each
task is a curated prompt with its own sampling defaults; the tool returns the
model's text, written to be dropped straight into a generation prompt or a
reference document. No API key — swap must be running.

Five tasks, one per job rather than one tool per job:

| Task | Returns |
|---|---|
| `character_sheet` | Structured character reference: face, hair, build, clothing, marks |
| `setting_document` | Structured location/setting document for generation continuity |
| `style_block` | Compact visual-style block: palette, lighting, texture |
| `ocr_transcribe` | Exact transcription of all visible text, structure preserved |
| `continuity_check` | Continuity between shots: placement, costume, props (needs 2+ images) |

## Files

| File | Contents |
|---|---|
| `plugin.yaml` | manifest v2, `config_schema`, `provides_tools` |
| `__init__.py` | `register(ctx)`: binds the config resolver, builds the schema, registers the tool |
| `tool.py` | the schema builder, the handler, model resolution, config |
| `vision.py` | the logic: data-URL encoding, `/v1/models` capability filter, one chat call |
| `tasks.py` | the task registry — prompts, thinking flags, token caps |

`vision.py` and `tasks.py` import no Hermes code and no third-party package.
`tasks.py` is content, `vision.py` is mechanism.

## Data flow

```
agent → registry.dispatch
      → tool.handle
           _config()              base_url, vision_model ("" = unset)
           resolve_model()        GET /v1/models: configured → first → constant
      → vision.analyze
           tasks.TASKS[task]      prompt + thinking flag + max_tokens
           prompt + instruction   addendum appended LAST, labelled
           _data_url() per image  read the file, base64, mime from the extension
      → vision.chat                POST /v1/chat/completions
           thinking off →         reasoning_effort: "none"   (the only OpenAI-side signal)
      → json.dumps({task, model, text})
```

`schema()` runs at registration without network access: the task enum and
one-liners come from `tasks.py`, so adding a task is one dict entry.

Errors are data: `VisionError` and everything else become `{"error": "..."}`.

## Configuration

Set via `hermes plugins config toolbox-vision` (declared in `plugin.yaml`,
stored at `plugins.entries.toolbox-vision.settings.*`):

| Key | Default | Meaning |
|---|---|---|
| `base_url` | `http://127.0.0.1:8080` | llama-swap base; env fallback `SWAP_BASE_URL` |
| `vision_model` | `""` | the vision model, picked from a list; empty = auto |

`vision_model` renders as a picker and is never the agent's choice. Hermes reads
`config_schema` statically, so the choices are shipped in `plugin.yaml`:
**add a new vision model's id there (and in the repo copy) to select it.**
Per call, swap's list decides the rest — a configured id is refused with the
live ids when swap no longer serves it, and an empty setting takes the first
vision-capable id reported.

## Testing

```bash
python3 tests/test_vision.py
```

Covers the task registry, schema generation and its freedom from the network,
model resolution (configured, first listed, constant, unreadable list,
non-vision id refused, no `model` parameter, a stray one ignored), prompt
composition and image encoding, unknown tasks, missing images, the thinking
flag reaching the payload, the `/v1/models` filter, and the manifest's
picker list. No network.

## Install and verify

```bash
hermes plugins install "file:///mnt/AI/Projects/toolbox#toolbox/vision" --force --enable
hermes plugins validate toolbox/vision
diff -r --exclude=__pycache__ ~/.hermes/plugins/toolbox-vision toolbox/vision
```

The install clones from git HEAD, so **commit before installing**. `--force`
keeps files the source no longer has; remove deleted files from the installed
copy by hand and the `diff` reports them as `Only in …`.

## Deliberate choices

- **`tasks.py` is the single source of truth.** The schema is generated from
  it, so the enum, the descriptions and the prompts cannot drift; adding a
  task is one dict entry, with no schema edit.
- **The optional `instruction` is appended last and labelled.** Instruction-first
  composition makes the model treat the instruction as content to transcribe —
  observed on `ocr_transcribe`. The task prompt must open the turn.
- **Thinking off rides on `reasoning_effort: "none"`.** That is the only
  thinking-off signal an OpenAI-compatible client has. Thinking on sends no
  effort field and lets the template default.
- **The setting is `vision_model`, not `model`.** A plugin key may not start
  with a core root — `model`, `plugins`, `security`, `settings` are reserved
  (`hermes_cli/plugins_state.py:14`) — and `get_config` raises for one, so
  `model` read as permanently unset and never appeared in the form.
- **The model is a user setting, not an agent parameter.** Which model runs
  is a machine decision, answered once for every call; a per-call parameter
  only invites the agent to guess. The reply names the model that ran. The
  picker list itself is static because Hermes reads `config_schema` verbatim
  and no `ctx` API extends it at runtime — a live list would mean the plugin
  rewriting its own manifest.
- **Nothing about the model is frozen at load.** `register()` reads no network
  (conventions §3); `resolve_model` runs per call, sorts the ids so the
  auto-pick is stable, and treats `glm46v-vision` as a preference rather than
  a requirement — a machine that does not serve it still works, unconfigured.
- **Images are read whole and base64-encoded.** No resize, tiling or chunking:
  a multi-hundred-MB image is out of scope until one actually appears.
- **One tool, five tasks.** The task is a parameter, so the tool surface stays
  one entry in the agent's schema rather than five near-identical ones.
- **`check_fn` returns `True` unconditionally** so the tool is always listed;
  an unreachable swap is reported by the handler.
