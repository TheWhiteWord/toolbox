# toolbox-utils

Hermes capabilities that expose **no agent tools** — they change what Hermes
itself is, not what the agent can call. Today that is audio: three providers
served by **llama-swap**, so the machine speaks and hears through swap instead
of a cloud API. No API key; swap must be running.

| Provider | Kind | Registered as | Notes |
|---|---|---|---|
| `PocketTTS` | TTS | `pocket_tts` | CPU, packaged voices, zero VRAM pressure, streams PCM |
| `Qwen3TTS` | TTS | `qwen3_tts` | GPU ICL voice cloning; offline mode, so no streaming |
| `Qwen3ASR` | STT | `qwen3_asr` | File transcription, OpenAI-shaped endpoint |

## Files

| File | Contents |
|---|---|
| `plugin.yaml` | manifest v2, `config_schema`, no `provides_tools` (there are none) |
| `__init__.py` | `register(ctx)`: reads settings, registers providers and `hermes utils` |
| `models.py` | the registry: every TTS/STT model, its voices, defaults, runtime constants |
| `providers.py` | the ABC adapters: identity, voice/language lookup, envelopes |
| `apply.py` | settings → core config: the pure mapping and the write |
| `swap.py` | the transport: speech, SSE streaming, transcription, voices, health |

`swap.py` imports no Hermes code — plain `urllib`, `json`, `threading` — so the
transport and its policy are testable on their own. `providers.py` and
`apply.py` are thin: they adapt to Hermes.

## Data flow

```
register(ctx)  → base_url + settings; all TTS models and the selected STT one
                 register, plus the `hermes utils` command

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

hermes utils [--dry-run] · /utils [--dry-run]
  → models.py defaults + saved settings → tts.provider, stt.provider,
    tts.<model>.voice → load_config + save_config
enforce_model = true → on_session_start → the same apply, only when drifted
```

## Configuration

| Key | Default | Meaning |
|---|---|---|
| `base_url` | `""` | swap base; empty → `SWAP_BASE_URL`, then `SWAP_AUDIO_BASE_URL`, then loopback |
| `tts_model` | `pocket_tts` | TTS model to ask Hermes for |
| `voice_pocket_tts` | `""` | PocketTTS voice; empty → `tts.pocket_tts.voice`, then `eve` |
| `voice_qwen3_tts` | `""` | Qwen3 TTS voice; empty → `tts.qwen3_tts.voice`, then `bella` |
| `stt_model` | `qwen3_asr` | transcription model to ask Hermes for |
| `enforce_model` | `false` | re-assert the two providers at session start when they drifted |

`tts_model` / `stt_model` are **intent**: `hermes utils` — or `/utils` inside a
session — writes them (and `tts.<model>.voice` when set) into Hermes' own
config, with the writer `hermes config set` uses. Nothing runs at load, and no
hook fires on a settings save (`VALID_HOOKS` has no config event), so saving the
form only records intent; `--dry-run` shows the diff and a rerun is a no-op.

Set **`enforce_model`** to have the plugin own those keys: at every session
start it re-asserts them if something else changed them, so switching away in
Hermes' UI repairs itself. Off by default, because on would silently overrule a
deliberate choice in the native config.

One voice key per model: a static `config_schema` cannot make one field's
choices follow another's. Empty defaults are deliberate — `get_config` returns
the caller's default, never the schema's — so the real ones live in `models.py`
(`DEFAULT_*`), pinned to the manifest by a test.

## Testing

`python3 tests/test_utils.py`

Covers base-URL precedence (legacy env name included), the speech payload,
voice lists, the health cache, voice precedence, the multipart body, the error
path, both envelopes, SSE decoding, the settings → config mapping (defaults,
unknown values, no-op), `enforce_model` parsing and the manifest checks.
`providers.py` needs Hermes to import, so `validate` and a live run cover it.

## Install and verify

```bash
hermes plugins install "file:///mnt/AI/Projects/toolbox#toolbox/utils" --force --enable
hermes plugins validate toolbox/utils
hermes utils --dry-run   # or /utils --dry-run in a session
diff -r --exclude=__pycache__ ~/.hermes/plugins/toolbox-utils toolbox/utils
```

The install clones from git HEAD, so **commit before installing**. Disable the
standalone `swap-audio`: it registers the same provider names.

## Deliberate choices

- **No tools, and that is the point.** `toolbox/audio` gives the agent
  `tts_read` / `tts_audiobook`; this replaces the machine's voice and ears.
  Keeping them separate lets a profile keep one and drop the other.
- **`is_available()` probes `/health` with a 60 s cache.** The ABC asks for no
  network call, yet the picker paints often.
- **Output is always `.wav`.** The speech endpoint ignores `response_format`
  and answers RIFF/WAVE, so `synthesize` corrects the extension.
- **The write happens on a command or a session start, never at load.** A write
  in `register()` would fire in the validate probe and on every start.
- **The self-heal is opt-in.** `enforce_model` off keeps Hermes authoritative;
  on means the plugin's settings win, which is a choice the user makes.
- **The voice and STT pickers are here because Hermes has none.** Its TTS rows
  carry no voice catalog (`tools_config_providers.py:75`) and its STT rows are
  the built-ins (`tools_config.py:183`).
- **Every model-specific fact lives in `models.py`.** Adding a model is one
  registry entry plus its id in the manifest; classes are built from it and a
  test fails if the two drift.
