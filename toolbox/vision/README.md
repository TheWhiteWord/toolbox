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
| `tool.py` | the schema builder, the handler, model validation, config |
| `vision.py` | the logic: data-URL encoding, `/v1/models` capability filter, one chat call |
| `tasks.py` | the task registry — prompts, thinking flags, token caps |

`vision.py` and `tasks.py` import no Hermes code and no third-party package.
`tasks.py` is content, `vision.py` is mechanism.

## Data flow

```
agent → registry.dispatch
      → tool.handle
           _config()              base_url, default model
           _model_problem()       GET /v1/models, refuse a non-vision id with the list
      → vision.analyze
           tasks.TASKS[task]      prompt + thinking flag + max_tokens
           prompt + instruction   addendum appended LAST, labelled
           _data_url() per image  read the file, base64, mime from the extension
      → vision.chat                POST /v1/chat/completions
           thinking off →         reasoning_effort: "none"   (the only OpenAI-side signal)
      → json.dumps({task, text})
```

`schema()` runs at registration, not per call: the task enum and the
per-task one-liners come from `tasks.py`, so adding a task is one dict entry.

Errors are data: `VisionError` and everything else become
`{"error": "..."}`. Nothing raises out of the handler.

## Configuration

Set via `hermes plugins config toolbox-vision` (declared in `plugin.yaml`,
stored at `plugins.entries.toolbox-vision.settings.*`):

| Key | Default | Meaning |
|---|---|---|
| `base_url` | `http://127.0.0.1:8080` | llama-swap base; env fallback `SWAP_BASE_URL` |
| `model` | `glm46v-vision` | default vision model; also the schema's `default` |

## Testing

```bash
python3 tests/test_vision.py
```

Covers the task registry shape and prompt/sampling defaults, schema
generation from the registry, the model enum with and without a live list and
without a configured default, the configured default reaching the schema,
prompt composition and image encoding, unknown tasks listing the available
ids, missing images, the thinking flag reaching the payload, and the
`/v1/models` capability filter. No network.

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
- **The model enum is read at registration — the repo's one exception to "no
  network in `register()`".** It is bounded at 5 s, a failure degrades the
  parameter to a plain string, and the handler re-validates against the live
  list on every call. The trade is a useful dropdown and a schema that cannot
  be wrong about capability, against load latency when swap is unreachable.
- **Images are read whole and base64-encoded.** No resize, tiling or chunking:
  a multi-hundred-MB image is out of scope until one actually appears.
- **One tool, five tasks.** The task is a parameter, so the tool surface stays
  one entry in the agent's schema rather than five near-identical ones.
- **`check_fn` returns `True` unconditionally** so the tool is always listed;
  an unreachable swap is reported by the handler.
