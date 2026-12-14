# toolbox-utils

Hermes capabilities that expose **no agent tools** — they change what Hermes
itself is, not what the agent can call. Two components, each with its own
per-profile master switch (`audio_enabled` / `comfy_enabled`, both default on):

1. **Audio** — three providers on **llama-swap**, so the machine speaks and
   hears through swap. No API key.
2. **ComfyUI VRAM guard** — the machine's one GPU is shared between the local
   model server and ComfyUI renders. When a render tool is about to run, the
   guard unloads whatever llama-swap holds on the card first (CPU complements
   like `pocket_tts` are spared) and frees ComfyUI's memory after, so a local
   brain gets the card back. It also curates the comfy-mcp toolset and injects
   a one-time briefing into local-brain sessions.

| Provider | Kind | Registered as | Notes |
|---|---|---|---|
| `PocketTTS` | TTS | `pocket_tts` | CPU, packaged voices, zero VRAM pressure, streams PCM |
| `Qwen3TTS` | TTS | `qwen3_tts` | GPU ICL voice cloning; offline mode, so no streaming |
| `Qwen3ASR` | STT | `qwen3_asr` | File transcription, OpenAI-shaped endpoint |

## Files

| File | Contents |
|---|---|
| `plugin.yaml` | manifest v2, `config_schema`, `provides_hooks`, no `provides_tools` |
| `__init__.py` | `register(ctx)`: settings, providers, hooks, the apply surfaces |
| `models.py` | the audio registry: every TTS/STT model, its voices, defaults |
| `providers.py` | the ABC adapters: identity, voice/language lookup, envelopes |
| `apply.py` | settings → core config: the pure mapping (`desired`, `comfy_filter`) and the write |
| `swap.py` | the audio transport: speech, SSE streaming, transcription (file + PCM→WAV), voices, health |
| `comfy.py` | the guard: transport (probe/unload/free), `is_heavy`, `is_local`, `LOCAL_BRIEF`, the `Guard` hook handlers |

`swap.py` and `comfy.py` import no Hermes code — plain `urllib`, `json`,
`threading` — so both transports are testable on their own; `providers.py`
and `apply.py` adapt them.

## Data flow — audio

```
register(ctx)  → base_url + settings; all TTS models and the selected STT one
                 register, plus the apply surfaces (`hermes utils`, `/utils`)

tts.provider = pocket_tts
  → provider.synthesize(text, path)      swap.speech() → RIFF/WAVE bytes
       voice = explicit → voice_pocket_tts → tts.pocket_tts.voice
               → the model's default (eve / bella) → first voice swap lists
  → writes <path>.wav and returns it
  → provider.stream(text)                 swap.stream_pcm() → SSE deltas

stt.provider = qwen3_asr
  → provider.transcribe(file)            swap.transcribe() → multipart POST
       language = caller → stt.qwen3_asr.language
  → {"success", "transcript", "provider"} — never raises
  → provider.open_stream_session()       live dictation (needs stt.streaming):
       Hermes feeds 16 kHz mono PCM, the session buffers it and, at
       finalize, wraps it as WAV in memory → one swap.transcribe_pcm() POST
       → the same envelope. No partials: the backend recognizes whole files.

The two paths matter because the backend takes **WAV uploads only**. A
platform clip (Telegram `.ogg`, Desktop's MediaRecorder `.webm`) reaches
`transcribe()` unconverted and the server 400s; the live path never has a
container at all, so it always lands as WAV. Desktop dictation opens
`/api/audio/transcribe-stream` when the provider is streaming-capable and
`stt.streaming` is on, and falls back to its recorded blob otherwise —
which is the 400. WAV/m4a… files still transcribe fine on the file path.

hermes utils [--dry-run] · /utils [--dry-run]
  → models.py defaults + saved settings → tts.provider, stt.provider,
    stt.streaming, tts.<model>.voice → load_config + save_config
on_session_start (enforce_model, on) → the same apply, only when drifted
```

`tts_model` / `stt_model` are **intent**: `hermes utils` — or `/utils` inside a
session — writes them (and `tts.<model>.voice` when set) into Hermes' own
config, with the writer `hermes config set` uses. Nothing runs at load, and no
hook fires on a settings save (`VALID_HOOKS` has no config event), so the form
only records intent; `--dry-run` shows the diff and a rerun is a no-op.

**`enforce_model`** is how that intent acts without you: at every session start
the same apply runs and writes only if those keys drifted, so a switch in
Hermes' UI repairs itself. Off hands authority to Hermes' own config.

One voice key per model: a static `config_schema` cannot make one field's
choices follow another's. Empty defaults are deliberate — `get_config` returns
the caller's default, never the schema's — so the real ones live in `models.py`,
pinned to the manifest by a test.

## Data flow — the ComfyUI VRAM guard

The signal is **which models are RUNNING on the card**, never "is the brain
local": swap often serves CPU complements while the brain is cloud, and a
resident GPU model eats the card whoever owns it.

```
pre_tool_call (a render tool: run_workflow / generate_image / run_template,
               or terminal/execute_code launching run_workflow.py / run_batch.py)
  → probe swap /running → unload every non-spared model → poll until settled
  → remember the report on the call's key; rewrite wait=False → wait=True
    when something was actually unloaded (annotated in the result)

post_tool_call · transform_tool_result  (whichever reaches the entry first —
  live dispatch fires the transform BEFORE the executor's post, and the
  transform owns the entry, so the free settles idempotently from either)
  → POST /free {unload_models, free_memory} → the brain can reload

transform_tool_result (string results only)
  → append "[toolbox-utils: unloaded … before this job; … freed after the job]"

pre_llm_call (first turn of a session, brain provider local)
  → inject LOCAL_BRIEF: synchronous renders, VRAM managed for you,
    reload delays are normal

on_session_start → repair the comfy-mcp tool filter when it drifted
  (mcp_servers.<server>.tools.exclude, same apply as the audio intent)
```

Fail-open everywhere: swap down, ComfyUI down, garbage answers — the guard
stays inert and never breaks a tool call. The unload ceiling (25 s) stays
under Hermes' 30 s fail-closed `pre_tool_call` budget; a timed-out unload
proceeds anyway. A call that found nothing to unload (cloud brain, only CPU
complements up) owes no free and says nothing — ComfyUI keeps the card.

## Configuration

**Masters**

| Key | Default | Meaning |
|---|---|---|
| `audio_enabled` | `true` | the audio half's per-profile switch: off = no providers, no audio writes |
| `comfy_enabled` | `true` | the ComfyUI half's per-profile switch: off = no hooks, no filter writes |

Hermes installs whole plugins; these settings are the reversible "install
only this part" switch. A disabled component is stripped from every apply —
it never writes or re-writes intent its profile did not ask for, and it
un-writes nothing.

**Audio**

| Key | Default | Meaning |
|---|---|---|
| `base_url` | `""` | swap base; empty → `SWAP_BASE_URL`, then `SWAP_AUDIO_BASE_URL`, then loopback |
| `tts_model` | `pocket_tts` | TTS model to ask Hermes for |
| `voice_pocket_tts` | `""` | PocketTTS voice; empty → `tts.pocket_tts.voice`, then `eve` |
| `voice_qwen3_tts` | `""` | Qwen3 TTS voice; empty → `tts.qwen3_tts.voice`, then `bella` |
| `stt_model` | `qwen3_asr` | transcription model to ask Hermes for |
| `stt_streaming` | `true` | write `stt.streaming: true` alongside `stt.provider` — the live PCM session is what makes dictation work (see the WAV-only note above); off opts the plugin out of the key |
| `enforce_model` | `true` | re-assert those keys at session start when they drifted |

**ComfyUI guard**

| Key | Default | Meaning |
|---|---|---|
| `comfy_guard_enabled` | `true` | the unload/free hooks |
| `comfy_brief_enabled` | `true` | the local-brain briefing |
| `comfy_swap_base_url` | `""` | swap base for the guard (env names → loopback `:8080`) |
| `comfy_base_url` | `""` | ComfyUI base for the guard (env names → loopback `:8188`) |
| `comfy_heavy_tools` | `run_workflow, generate_image, run_template` | render tool names (matched on the bare name after the last `__` — live calls arrive as `mcp__<server>__<tool>`) |
| `comfy_script_patterns` | `run_workflow.py, run_batch.py` | script names that render when launched from a command tool |
| `comfy_cmd_tools` | `terminal, execute_code` | the only tools whose args are scanned for a render script |
| `comfy_spare_models` | `pocket_tts, qwen3_asr` | swap ids never unloaded (CPU models hold RAM, not VRAM) |
| `comfy_unload_timeout_s` | `25` | settle-poll ceiling before proceeding anyway (fail-open) |
| `comfy_keep_llm` | `false` | skip the pre-render unload only (the post-render free stays) |
| `comfy_free_after` | `true` | free ComfyUI after a guarded render |
| `comfy_local_providers` | `llama-swap` | Hermes provider names that mean "brain runs on this GPU" |
| `comfy_mcp_server` | `comfy-mcp` | the MCP server whose toolset is curated; empty disables curation |
| `comfy_mcp_exclude` | `partner_*, list_partner_models, emit_partner_workflow, auth_*, update_comfyui, switch_comfyui_version` | tool names/fnmatch hidden from the agent (paid hosted tools, account auth, install maintenance). `free_memory` stays visible: a cloud brain needs it; locally it is at worst a no-op |

## Testing

```
python3 tests/test_comfy.py
python3 tests/test_utils.py
```

`test_comfy.py` covers the base-URL precedence, the probe, the unload paths
(fail-open, timeout, swap dying mid-way), the free, `is_heavy` (bare AND
registry-prefixed names), `is_local`, and the full guard cycle in BOTH hook
orders (post-first and the live transform-before-post), including the dict
MCP result that must still free. `test_utils.py` covers the audio transport,
the settings → config mapping, the exclude filter, the manifest pins (both
component masters, every comfy default) and the `register_comfy` off-switch.
`providers.py` needs Hermes to import, so `validate` and a live run cover it.

## Install and verify

```bash
git add … && git commit            # the install clones from git HEAD
hermes plugins install "file:///mnt/AI/Projects/toolbox#toolbox/utils" --force --enable
hermes plugins validate <plugin dir>
hermes utils --dry-run
```

Deployment rules (learned live, Step 4 of the comfyui-vram investigation):

- **A plugin install/update reaches only agent processes born after it.**
  Long-running gateways and desktop apps keep the plugin set they started
  with; restart `hermes-gateway.service` (and any live app) after installing
  or updating, or the hooks silently do not exist for existing sessions.
- **One install, in the home that runs the services, covers every profile
  they serve** — no per-profile copies, no per-profile symlinks. The
  gateway and the desktop are processes of the default home (`~/.hermes`)
  and multiplex all profiles through it, so the providers, hooks and the
  session-start repair they registered reach every profile (verified
  live: the graphic profile's own copy was removed and nothing changed).
  Per-profile is only the config: each profile's own `config.yaml` keys
  (`stt.provider`, `stt.streaming`, `tts.*`, the MCP exclude filter),
  which the shared process repairs per profile through `enforce_model`.
  This is what separates this category from the tool plugins
  (audio/vision/web), which profile sessions must discover themselves —
  hence their per-profile symlinks (`docs/restore.md`). A profile-bound
  CLI session (`hermes -p <profile>`) discovers only that profile home's
  plugins — `hermes -p <profile> utils` does not even exist without a
  local copy — so a profile-local install matters only for that CLI. A
  genuinely separate home (its own `HERMES_HOME`) still needs its own
  copy and apply.
- The install's "gateway reloaded plugins" line does NOT mean running
  sessions got the hooks. Only fresh processes did.

## Deliberate choices

- **No tools, and that is the point.** `toolbox/audio` gives the agent
  `tts_read` / `tts_audiobook`; this replaces the machine's voice and ears.
  Keeping them separate lets a profile keep one and drop the other.
- **The signal is running models, not provider identity** (D4): a cloud
  brain with a GPU chat model resident still gets the unload — the render
  needs the card whoever is thinking.
- **The free settles from whichever hook runs first.** Hermes fires
  `transform_tool_result` before the executor's `post_tool_call` on the
  live tool paths, and the transform owns the state entry; a design that
  frees only in post never frees in production (v0.7.2's field bug).
- **Render tools match on the bare name after the last `__`.** Live calls
  arrive registry-prefixed (`mcp__comfy_mcp__run_workflow`); an exact
  match against the bare names is inert on every real MCP render
  (v0.7.1's field bug). `cmd_tools` stays exact — those are built-ins.
- **String results only get the annotation.** A dict MCP result cannot be
  replaced with a string (that would destroy the payload), so the guard
  stays silent there and the free settles without a report line.
- **`is_available()` probes `/health` with a 60 s cache.** The ABC asks for
  no network call, yet the picker paints often.
- **Output is always `.wav`.** The speech endpoint ignores `response_format`
  and answers RIFF/WAVE, so `synthesize` corrects the extension.
- **The write happens on a command or a session start, never at load.** A
  write in `register()` would fire in the validate probe and on every start.
- **The self-heal is on by default: the settings are the source of truth.**
  No hook fires on a settings save, so a session start is the only moment
  the plugin can repair the drift itself.
- **Every model-specific fact lives in `models.py`**; every guard default
  lives in `comfy.py` — a test pins the manifest to both.
