# mistral-voice — local dictation & narration for the Mistral Vibe VS Code extension

Mistral Vibe's voice input (dictation) and narrator speak a fixed Mistral
wire protocol — a realtime WebSocket for transcription, a JSON speech endpoint
for TTS — against whatever voice provider `~/.vibe/config.toml` names. On a
plan without the voice models the server refuses the connection with
`HTTP 402` (payment required).

This folder makes both features run locally on llama-swap, the same inference
plane the Hermes plugin in `toolbox/utils` uses:

```
VS Code extension (vibe-acp, mic + speaker)
  dictation  ws://127.0.0.1:8766/v1/audio/transcriptions/realtime ─┐
  narration  http://127.0.0.1:8766/v1/audio/speech                 │  voice bridge
                                                                   └─→ llama-swap :8080
                                                                         qwen3_asr (STT, CPU)
                                                                         pocket_tts (TTS, CPU, voice "eve")
```

The bridge is a **protocol translator**, not a new inference engine: it
implements the Mistral realtime protocol (`session.created` → `input_audio.append`
→ `transcription.done`) and the speech JSON (`{"audio_data": base64 WAV}`) on
top of llama-swap's OpenAI-style endpoints. Since the qwen3_asr backend
recognizes whole utterances only, the live PCM the extension streams is
buffered and wrapped as WAV in memory before the single transcription POST —
the same trick as `swap.transcribe_pcm` in `toolbox/utils`.

## Why a process, when the repo rule says "no process of ours"

`README.md` at the repo root says no process of ours is ever started. That
rule is about Hermes plugins: agents call llama-swap's HTTP surface directly.
Here the consumer is Mistral Vibe, which cannot be pointed at OpenAI-style
endpoints — it only speaks its own realtime protocol at the provider's
`api_base`. A translator process is the minimal bridge, so this folder is
the one deliberate exception: it serves Vibe, never Hermes, and it is
opt-in per machine via `install.sh`.

## Requirements

- Mistral Vibe VS Code extension
- [uv](https://docs.astral.sh/uv/) (the only runtime dependency, `aiohttp`, is
  fetched by it on start)
- llama-swap serving `qwen3_asr` and `pocket_tts` (the toolbox audio stack)
- Voice mode and narrator enabled in the extension's settings
  (`mistral-vibe-code.voice.enabled`, `mistral-vibe-code.narrator.enabled`)

## Install

```sh
cd vs-code/mistral-voice
./install.sh
```

Then reload the VS Code window so Vibe re-reads `config.toml`, and use the
mic button / narrator as usual. Nothing is sent to Mistral anymore; no API
key is involved.

The installer is idempotent — re-running refreshes the files, never
duplicates config entries, and restarts a running bridge. It touches:

| File | Change |
|---|---|
| `~/.vibe/voice-bridge/` | the bridge, `start.sh`, `autostart.sh`, log |
| `~/.vibe/.env` | one dummy line: `VOICE_BRIDGE_API_KEY=local` (see below) |
| `~/.vibe/config.toml` | `voice-bridge` transcribe/TTS providers + models, `active_transcribe_model = "qwen3_asr"`, `active_tts_model = "pocket_tts"` (backup at `config.toml.bak`) |
| `~/.vibe/hooks.toml` | a `session_start` hook that starts the bridge whenever a Vibe session opens and it is not running |

### The dummy API key

Vibe's voice clients demand a resolved credential before they connect, even
when the provider is local: with no API key env var and no Mistral OIDC
sign-in they abort with `No Mistral credential: set an API key or sign in`.
The installer adds `VOICE_BRIDGE_API_KEY=local` to `~/.vibe/.env` and points
both providers' `api_key_env_var` at it. That satisfies the check without any
Mistral involvement — the API-key path is a plain env read (no online
validation) and the bridge ignores the `Authorization` header — so voice
works whatever the Mistral account state is.

## Settings

The bridge reads its environment at start (set in `~/.vibe/voice-bridge/start.sh`
if a default needs changing):

| Variable | Default | Meaning |
|---|---|---|
| `VOICE_BRIDGE_HOST` / `PORT` | `127.0.0.1:8766` | listen address; must match the `api_base` in `config.toml` |
| `SWAP_BASE_URL`, `SWAP_AUDIO_BASE_URL` | `http://127.0.0.1:8080` | llama-swap base, same names and order as toolbox |
| `VOICE_BRIDGE_STT_MODEL` | `qwen3_asr` | swap model behind the dictation WebSocket |
| `VOICE_BRIDGE_STT_LANGUAGE` | `en` | **English is pinned.** `""` lets qwen3_asr auto-detect the spoken language, `"client"` follows the extension's `voice.language` setting |
| `VOICE_BRIDGE_STT_CHUNK_SECONDS` | `5` | live-caption window: every N seconds of audio becomes its own small transcription POST whose text is emitted as a `transcription.text.delta` fragment, so text builds while you dictate. `0` disables partials (one whole-utterance POST at the end) |
| `VOICE_BRIDGE_TTS_MODEL` | `pocket_tts` | swap model behind narration |
| `VOICE_BRIDGE_TTS_VOICE` | `eve` | voice used when a requested one is unknown to swap |

If the extension requests a voice swap does not serve (its narrator default
`gb_jane_neutral` is a Mistral name), the bridge falls back: requested voice →
requested model without a voice → `pocket_tts`/`eve`. Narration works before
anyone touches settings.

## Streaming dictation

Vibe appends `transcription.text.delta` fragments live and cancels a stopped
recording's transcription task after a 10 s drain. The bridge uses both facts:
while you speak, every `VOICE_BRIDGE_STT_CHUNK_SECONDS` of audio is POSTed to
qwen3_asr as its own WAV and its text arrives as a delta fragment — the input
box fills as you dictate — and at stop only the untranscribed tail is POSTed,
so the final step finishes well inside the drain even for long dictations.
The committed text is the fragments joined together.

The trade-off: each window is transcribed on its own, so the cut position
matters. The bridge only cuts at a real pause — a run of consecutive
near-silent 20 ms frames within ±1.5 s of the target boundary — and leaves
the position alone when speech is continuous; a pause that does not exist is
never invented. Words spanning a cut can still come out slightly off, more
so with bigger windows (fewer cuts, slower live text). Cancelled recordings
are simply dropped: nobody would read the answer, so no transcription is
spent on them.

## Troubleshooting

- **Not transcribed / narration silent** — check the bridge is up:
  `curl http://127.0.0.1:8766/health`, else `~/.vibe/voice-bridge/start.sh`;
  the session_start hook fixes this on the next session anyway.
- **First dictation is slow** — llama-swap loads `qwen3_asr` on first use;
  subsequent calls are fast.
- **`config.toml.bak`** — the pre-install config; restore it to roll back.
- Logs: `~/.vibe/voice-bridge/bridge.log`.

## Uninstall

```sh
rm -rf ~/.vibe/voice-bridge
cp ~/.vibe/config.toml.bak ~/.vibe/config.toml   # or remove the voice entries by hand
```

remove the `VOICE_BRIDGE_API_KEY` line from `~/.vibe/.env`, and the
`voice-bridge-autostart` hook from `~/.vibe/hooks.toml`.
