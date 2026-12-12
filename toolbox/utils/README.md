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

Select them the normal Hermes way: `hermes tools` lists them and writes
`tts.provider` / `stt.provider`.

## Files

| File | Contents |
|---|---|
| `plugin.yaml` | manifest v2, `config_schema`, no `provides_tools` (there are none) |
| `__init__.py` | `register(ctx)`: resolve the base URL, register the three providers |
| `models.py` | the registry: every TTS/STT model, its voices, its default voice |
| `providers.py` | the ABC adapters: identity, voice/language lookup, envelopes |
| `swap.py` | the transport: speech, SSE streaming, transcription, voices, health |

`swap.py` imports no Hermes code — it is plain `urllib`, `json`, `threading` —
so the HTTP layer and its policy are testable on their own. `providers.py` is
thin on purpose: it adapts `swap` to `TTSProvider` / `TranscriptionProvider`.

## Data flow

```
register(ctx)
  → base_url: plugin setting → SWAP_BASE_URL → SWAP_AUDIO_BASE_URL → loopback
  → PocketTTS(base_url), Qwen3TTS(base_url), Qwen3ASR(base_url)

tts.provider = pocket_tts
  → provider.synthesize(text, path)      swap.speech() → RIFF/WAVE bytes
       voice = explicit → voice_pocket_tts → tts.pocket_tts.voice
               → the model's default (eve / bella) → first voice swap lists
  → writes <path>.wav and returns it
  → provider.stream(text)                 swap.stream_pcm() → SSE deltas,
                                          base64-decoded int16 PCM

stt.provider = qwen3_asr                  (stt_model decides which registers)
  → provider.transcribe(file)            swap.transcribe() → multipart POST
       language = caller → stt.qwen3_asr.language
  → {"success", "transcript", "provider"} — never raises
```

## Configuration

| Key | Default | Meaning |
|---|---|---|
| `base_url` | `""` | swap base; empty → `SWAP_BASE_URL`, then `SWAP_AUDIO_BASE_URL`, then `http://127.0.0.1:8080` |
| `voice_pocket_tts` | `""` | PocketTTS voice, picked from a list; empty → `tts.pocket_tts.voice`, then `eve` |
| `voice_qwen3_tts` | `""` | Qwen3 TTS voice, picked from a list; empty → `tts.qwen3_tts.voice`, then `bella` |
| `stt_model` | `qwen3_asr` | which transcription model registers, and nothing else |

One voice key per model: a static `config_schema` cannot make one field's
choices follow another field's value.

Which TTS model *runs* is not set here — `hermes tools` lists these providers
and writes `tts.provider`. It lists no plugin STT provider (its Speech-to-Text
rows are the built-ins), so `stt_model` is the only in-plugin control, and the
two must agree: deselecting the configured model warns at load rather than
going quiet. Empty defaults are deliberate — `get_config` returns a non-empty
default before the env var or core key is consulted — and `tts.<model>.voice`
or `stt.<model>.language` stay authoritative whenever the plugin key is empty.

## Testing

`python3 tests/test_utils.py`

Covers the base-URL precedence (including the legacy env name), the speech
payload, voice-list parsing and failure, the health probe and its cache, voice
precedence, the multipart body (model, language, filename, mime, audio), the
error path, both envelopes, SSE decoding up to `[DONE]`, the manifest (no
tools, no reserved key, empty defaults) and the manifest/registry mirror.
`providers.py` needs Hermes to import, so `validate` and a live run cover it.

## Install and verify

```bash
hermes plugins install "file:///mnt/AI/Projects/toolbox#toolbox/utils" --force --enable
hermes plugins validate toolbox/utils
diff -r --exclude=__pycache__ ~/.hermes/plugins/toolbox-utils toolbox/utils
```

The install clones from git HEAD, so **commit before installing**. This plugin
replaces the standalone `swap-audio` plugin: both register the same provider
names, so disable the old one — `hermes plugins disable swap-audio`.

## Deliberate choices

- **No tools, and that is the point.** `toolbox/audio` gives the agent
  `tts_read` / `tts_audiobook`; this replaces the machine's voice and ears.
  Keeping them separate lets a profile keep one and drop the other.
- **The base URL is injected, not global.** `register()` resolves it once and
  hands it to each provider, so a test or another app can build providers
  without touching the environment.
- **`is_available()` probes `/health` with a 60 s cache.** The provider ABC
  asks for no network call, but the picker paints often and `return True`
  would advertise a dead backend. A cached probe costs one request a minute
  and starts no model.
- **Output is always `.wav`.** The speech endpoint ignores `response_format`
  and answers RIFF/WAVE, so `synthesize` corrects the extension instead of
  delivering a WAV named `.mp3`.
- **The voice and STT pickers are here because Hermes has none.** `hermes
  tools` lists the TTS providers and writes `tts.provider`, but its rows carry
  no voice catalog (`tools_config_providers.py:75`) and its STT rows are the
  built-ins (`tools_config.py:183`). Voice keys default to empty so an
  existing `tts.<model>.voice` keeps winning instead of being overridden.
- **Every model-specific fact lives in `models.py`.** Adding a TTS or ASR model
  is one registry entry plus its id in the manifest; classes are built from it
  and a test fails if the two drift.
- **The private core import is gone.** The standalone plugin read
  `tools.tts_tool._load_tts_config`; this reads `load_config()` directly, which
  is the documented reader and keeps `validate` free of catalog-rule-9 warnings.
