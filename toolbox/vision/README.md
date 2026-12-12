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
           _config()              base_url, configured model ("" = unset)
           resolve_model()        GET /v1/models: asked → configured → first → constant
      → vision.analyze
           tasks.TASKS[task]      prompt + thinking flag + max_tokens
           prompt + instruction   addendum appended LAST, labelled
           _data_url() per image  read the file, base64, mime from the extension
      → vision.chat                POST /v1/chat/completions
           thinking off →         reasoning_effort: "none"   (the only OpenAI-side signal)
      → json.dumps({task, model, text})
```

`schema()` runs at registration, not per call, and touches no network: the
task enum and the per-task one-liners come from `tasks.py`, so adding a task
is one dict entry. The model is chosen per call, so a model added to swap
needs no plugin change.

Errors are data: `VisionError` and everything else become
`{"error": "..."}`. Nothing raises out of the handler.

## Configuration

Set via `hermes plugins config toolbox-vision` (declared in `plugin.yaml`,
stored at `plugins.entries.toolbox-vision.settings.*`):

| Key | Default | Meaning |
|---|---|---|
| `base_url` | `http://127.0.0.1:8080` | llama-swap base; env fallback `SWAP_BASE_URL` |
| `model` | `""` | pin one vision model id; empty resolves per call from swap's list |

Model resolution, per call: the id the agent passed → the configured id →
the first vision-capable id swap reports → `glm46v-vision`. An explicit id
that swap does not list is refused with the valid ids; when the list cannot
be read nothing is refused and the chat call reports its own error.

## Testing

```bash
python3 tests/test_vision.py
```

Covers the task registry shape and prompt/sampling defaults, schema
generation from the registry, the schema building without a network call,
model resolution precedence (asked, configured, first listed, constant, list
unreachable, non-vision id refused with the list), prompt composition and
image encoding, unknown tasks listing the available ids, missing images, the
thinking flag reaching the payload, and the `/v1/models` capability filter.
No network.

## Install and verify

```bash
hermes plugins install "file:///mnt/AI/Projects/toolbox#toolbox/vision" --force --enable
hermes plugins validate toolbox-vision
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
- **The model is resolved per call, never frozen at load.** The schema's
  `model` parameter is a plain string: an enum read at registration would
  make `register()` do network I/O (conventions §3) and would go stale the
  moment a model is hot-added to swap. Sorting keeps the auto-pick stable,
  and `glm46v-vision` is only a preference — a machine that does not have it
  still works with zero config.
- **Images are read whole and base64-encoded.** No resize, tiling or chunking:
  a multi-hundred-MB image is out of scope until one actually appears.
- **One tool, five tasks.** The task is a parameter, so the tool surface stays
  one entry in the agent's schema rather than five near-identical ones.
- **`check_fn` returns `True` unconditionally** so the tool is always listed;
  an unreachable swap is reported by the handler.
