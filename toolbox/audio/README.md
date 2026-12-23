# toolbox-audio

Five tools plus a bundled agent skill over **llama-swap**'s audio
endpoints. Two write a WAV to disk and return its path; one installs a new
cloned voice and writes its files; one composes a voice design; and one
delivers that design as a character WAV plus a JSON character card. The
skill guides the agent through the same description → identity → script →
verification flow. The agent delivers audio as `MEDIA:<path>`. No API key,
no separate server — swap must be running.

| Tool | Model | Shape of the job |
|---|---|---|
| `tts_audiobook` | `qwen3_tts` (GPU clone engine) | Long text, expressive read. Slow. |
| `tts_read` | `pocket_tts` (CPU) | "Read this to me". Fast, never evicts the resident LLM. |
| `clone_voice` | `qwen3_asr` + `qwen3_forced_aligner` + `qwen3_tts` | Register a WAV clip as a new clone voice (transcribe → align → install). |
| `voice_design` | `qwen-35B-A3B` (+ optional `kev_4b`) | Compose description/ten-trait identity/script; optionally verify/refine; returns workflow JSON, no audio. |
| `voice_design_deliver` | `qwen3_tts_vd` (VoiceDesign) | Takes a finished description/identity/script; writes `<name>.wav` and `<name>.json`. |

## Files

| File | Contents |
|---|---|
| `plugin.yaml` | manifest v2, `config_schema`, `provides_tools` |
| `__init__.py` | `register(ctx)`: binds the config resolver, registers the five tools and the bundled skill |
| `tool.py` | the tool schemas, handlers, input resolution, voice validation, config (including delivery) |
| `audiobook.py` | the TTS logic: sentence-aligned chunking, WAV merge, HTTP, safe saving, VoiceDesign `instruct` synthesis |
| `voice_common.py` | shared primitives: WAV validation, slugify, language detection, multipart/model HTTP, atomic writes |
| `clone_voice.py` | the clone_voice pipeline: ASR → align → install, `prompt_text` upsert, swap capabilities edit, idempotency |
| `voice_design.py` | Hermes-free workflow: request normalization, LLM schemas, description/identity/script composition, auto/decision checks, kev client, fix loop |
| `prompts/voice_design_llm_prompts.md`, `prompts/voice_design_ver_prompts` | readable LLM prompt templates and verification question specs |
| `skills/voice-design/SKILL.md` | the agent-side orchestrator: four steps/gates, inputs, delivery, iteration, limits |
| `skills/voice-design/references/*.md` | description, linguistic-identity, script, and verification rules |
| `skills/voice-design/schema/*.json` | complete JSON Schema contracts: workflow, four description types, identity, script, verification report, and character card |
| `docs/voice-design.md` | overview of voice-design features, flow, contracts, verification, delivery, configuration, and code map |
| `docs/voice-registration.md` | clone_voice pipeline and voice-registration standards |

`audiobook.py`, `voice_common.py` and `clone_voice.py` import no Hermes code
and no third-party package — plain `urllib`, `wave`, `json`, `file I/O`.
They are importable and testable without Hermes.

## Data flow

```
agent → registry.dispatch
      → tool.handle / tool.handle_read
           read_input_text()        text XOR input_file
           _config()                base_url, output_dir, voice resolution
           _voice()                 setting → core tts.<provider>.voice → constant
           resolve_voice()          GET /v1/audio/voices, fail listing the ids
      → audiobook.synthesize_audiobook()      tts_audiobook
           split_text()            sentence-aligned chunks, ≤333 chars
           speech() × N            POST /v1/audio/speech per chunk
           merge_wavs()            concat + 150 ms of silence between chunks
        audiobook.speech()         tts_read: ONE call, server chunks internally
      → audiobook.save_audio()     safe_join + slugified filename under output_dir
      → json.dumps({output_path, voice, chars, bytes})
```

The two handlers differ only in which synthesis path they take; everything
else — input, config, voice, saving, error shaping — is shared behaviour.

`clone_voice` (`tool.handle_clone_voice` → `clone_voice.register_voice`, with
primitives from `voice_common`) is a separate path — transcribe → align →
install → register. It never renders speech; see
[docs/voice-registration.md](docs/voice-registration.md) for the endpoint
contracts, the swap entry, and the reload behavior.

`voice_design_deliver` (`tool.handle_voice_design_deliver` →
`audiobook.synthesize_voice_design`) sends the final script with the
description as `instruct` to `qwen3_tts_vd`, writes `<slug>.wav`, then
`<slug>.json` (name, description, identity, script, meta; no request).

The bundled `toolbox-audio:voice-design` skill is the agent-side path for
the same fragments: description → linguistic identity → script →
verification, with gates. It is registered explicitly in `register(ctx)`
(a plugin's `skills/` directory is not auto-scanned); it is read-only and
disappears when the plugin is disabled. It does not synthesize; the tool
does. Both forms produce compatible fragments, so the tool and the skill
can be mixed.

Errors are data: all five handlers catch `VoiceError`/`SpeechError` and
everything else, and return `{"error": "..."}`. Nothing raises out of a
handler.

## Configuration

Set via `hermes plugins config toolbox-audio` (declared in `plugin.yaml`,
stored at `plugins.entries.toolbox-audio.settings.*`):

| Key | Default | Meaning |
|---|---|---|
| `base_url` | `http://127.0.0.1:8080` | llama-swap base; env fallback `SWAP_BASE_URL` |
| `output_dir` | `""` | empty → `~/Music`, resolved per call; `~` is expanded |
| `voice` | `clara` | default voice for `tts_audiobook`; empty inherits `tts.qwen3_tts.voice` |
| `voice_read` | `alba` | default voice for `tts_read`; empty inherits `tts.pocket_tts.voice` |
| `voices_dir` | the qwen3_tts `voices/` folder | clone_voice output folder |
| `swap_config` | `/mnt/AI/AI_Runtimes/llama-swap/config.yaml` | llama-swap config clone_voice edits (`capabilities.voices`) |
| `timeout_s` | `300` | clone_voice wall-clock budget (ASR+align+install); keep under the 420 s tool ceiling |
| `delivery_model` | `qwen3_tts_vd` | voice_design_deliver swap model (Qwen3 TTS VoiceDesign) |

Limits that are code, not config: input capped at 20 000 characters
(`MAX_INPUT_CHARS`), audiobook chunks at 333 characters, 150 ms of silence
between chunks, a 600 s timeout per chunk, `clone_voice` capped at 300 s of
audio (`MAX_REFERENCE_SECONDS`), and PCM-WAV-only input for `clone_voice`
(swap's upload limit; no ffmpeg dependency). `clone_voice` also has a
wall-clock budget (`timeout_s`, default 300) under the 420 s tool ceiling.

## Testing

```bash
python3 tests/test_audiobook.py
```

Covers chunking (paragraph → sentence → word → oversized word), WAV merge and
format-mismatch refusal, `read_file_text`, the `text` XOR `input_file` rule,
`safe_join` traversal refusal, `save_audio`, slug fallback, config resolution
with the resolver unbound, and both schemas. No network, no swap.

```bash
python3 tests/test_voice_common.py
python3 tests/test_clone_voice.py
```

`test_voice_common` covers WAV validation, slugify, script-based language
detection, the multipart encoder, and the HTTP/model-list roundtrip.
`test_clone_voice` covers `prompt_text` upsert/replace/flatten, the
swap-config YAML editor (append/no-op/missing list/indent/backup), the full
flow with faked ASR+align (files, JSON, idempotency, different-clip
refusal, overwrite, missing-config preflight, budget enforcement, handler
wiring), the schema, and config defaults. No network, no swap.

```bash
python3 tests/test_voice_design_deliver.py
```

`test_voice_design_deliver` covers the WAV/card write, slug names, JSON-string
inputs, argument validation, and the `instruct` payload. No network, no swap.

```bash
python3 tests/test_voice_design.py
```

`test_voice_design` covers request normalization/random gates, LLM schemas,
description/identity/script composition, auto checks, decision questions,
and report/loop behavior with injectable fakes. No network, no swap.

```bash
python3 tests/test_voice_design_skill.py
```

`test_voice_design_skill` covers the skill files and key rules, the
`register(ctx)` skill registration, the schema folder/required keys/
cross-references, and the four references (description gates/rules, ten
traits/template, script matrix/BAD-GOOD/checklist,
verification D1–D7/N1–N9/decider/set phrases). No network, no swap.

## Install and verify

```bash
hermes plugins install "file:///mnt/AI/Projects/toolbox#toolbox/audio" --force --enable
hermes plugins validate toolbox/audio
diff -r --exclude=__pycache__ ~/.hermes/profiles/dev/plugins/toolbox-audio toolbox/audio
```

The install clones from git HEAD, so **commit before installing**. `--force`
keeps files the source no longer has, so remove deleted files from the
installed copy by hand; the `diff` reports them as `Only in …`.

`hermes plugins validate` audits the five declared tools against the
registrations; `clone_voice` and `voice_design_deliver` are included. It
does not audit skills; the `voice-design` registration is covered by
`tests/test_voice_design_skill.py` and should be checked after a live
reinstall/load.

## Deliberate choices

- **Chunks are synthesized sequentially.** The model is one process behind
  swap, so parallel chunks would queue at best and thrash at worst.
  Parallelize only against a measured slow render.
- **Only `tts_audiobook` splits client-side.** It needs control of the pause
  between chunks; `tts_read` sends the text whole because the server already
  chunks at sentence boundaries and returns one WAV.
- **Voice ids are validated against the live `/v1/audio/voices` list** before
  synthesis, so a wrong voice fails immediately and lists the valid ids
  instead of dying mid-render.
- **An unset voice inherits the core Hermes preference.** `tts.<provider>.voice`
  in `~/.hermes/config.yaml` is already the user's answer to "which voice", so
  the plugin reads it (via `load_config`, bound at registration) before falling
  back to its own constant. Without this the plugin silently spoke in `alba`
  while the config asked for `eve`. A plugin setting still wins.
- **The agent supplies only a filename hint.** `safe_join` refuses traversal,
  absolute paths and URLs, so `output_dir` is a real boundary.
- **Delivery has one VoiceDesign model.** `voice_design_deliver` defaults to
  `qwen3_tts_vd`; the runtime swap must map that name to the VoiceDesign GGUF.
  It does not fall back to a clone, because the card's point is the designed
  voice. If the model is missing, the handler returns the swap's unknown-model
  error instead of silently using `qwen3_tts`.
- **Voice and instruction are exclusive.** `tts_audiobook` sends `voice` only;
  `voice_design_deliver` sends `instruct` only. The helpers raise if both are
  supplied, so the instruction can't silently override a selected voice.
- **Two compatible voice-design paths.** The `voice_design` tool is the
  LLM-driven path; the bundled `voice-design` skill is the agent-side path.
  Both produce the same description/identity/script fragments; the skill
  does not synthesize, and only `voice_design_deliver` writes files.
- **Bundled skills are registered explicitly.** A `plugin.yaml` `skills/`
  directory is not auto-scanned; `register(ctx)` registers `voice-design`
  via `ctx.register_skill`, guarded so a missing skill cannot fail the
  plugin. Registered skills are read-only and vanish with the plugin.
- **No post-processing.** No normalisation, fade, resampling or MP3 — bytes
  from swap are written as they arrive.
- **`check_fn` returns `True` unconditionally** so the tools are always
  listed; an unreachable swap is reported by the handler with the URL it
  tried.
- **One toolset per tool**, so Hermes can toggle them per profile and platform.
- **Voice code is split common vs pipeline.** `voice_common.py` holds
  primitives any future voice tool can use; `clone_voice.py` holds the
  qwen3_asr → aligner → qwen3_tts pipeline. New voice tools should reuse
  the common layer and add their own pipeline module/test, not grow a
  shared god-module.
- **`clone_voice` provisions, it does not synthesize**, and it reaches the
  aligner only through `/upstream/<model>/...` while editing the swap
  config's `capabilities.voices` (backup + atomic replace). That config
  edit is discovery, so synthesis works immediately but the name needs a
  swap reload to appear in `/v1/audio/voices` (`reload_required`).
  WAV-only/300 s/no post-processing/idempotency/language details and the
  endpoint contracts are in [docs/voice-registration.md](docs/voice-registration.md).
