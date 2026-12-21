# Bella TTS options — evaluation notes (2026-12-15)

Findings from the qwen3_tts audio.cpp docs, benchmarked and verified live where
noted. Written for future evaluation of Bella's voice/TTS direction. Companion
to the vendor docs in this folder (`qwen3_tts (1).md`).

## Current setup (baseline)

- **Model**: qwen3_tts **Base** (voice-clone path), BF16, `--mode streaming`
- **Voices**: bella + clara, ICL clones from reference WAVs in the voices dir
- **Measured** (streaming, live): ~4.0 GiB VRAM (declared 4500 in the swap),
  SSE TTFT 31-38 ms warm, first chunk 80 ms; whole-file requests still work
  (audiobook-safe, verified)
- **One-time cost**: first synthesis after server start is ~14 s (voice-ref
  encoding + CUDA kernel warmup) — absorbed by Bella's startup warmup

## Style/delivery control — what each variant supports

| Path | bella/clara identity | Per-turn delivery instructions |
|---|---|---|
| Base clone (current) | yes | **no** — style is baked in the reference audio (ICL) |
| CustomVoice | no — 9 packaged speakers | yes (`--instruct`) |
| VoiceDesign | no — voice designed from text | yes (`--instruct`, per request) |

The clone path's only levers, in order of power:

1. **Mood-variant references** — additional WAVs of the same speaker with
   different deliveries (`bella_playful`, `bella_soft`, `bella_dry`). Drop WAV
   in the voices dir, add a line to `prompt_text`, list in the swap config's
   `voices:`. Per-request selection already works (`{"voice": "<name>"}`);
   raise `voice_prompt_cache_slots` (default 1) to keep several cached.
   Static per-voice moods, not per-turn instructions.
2. **Sampling** (`temperature` / `top-k` / `repetition-penalty`, per request):
   steadies or varies delivery energy. Useless for "say this teasingly".
3. **Text phrasing** (punctuation, ellipses): weak prosody nudge. The old
   Chatterbox tag normalization exploited this.

## Verified live, 2026-12-15

### VoiceDesign + per-request instruct — WORKS
The HTTP `/v1/audio/speech` accepts an `"instruct"` field per request and
streams normally (10 deltas, SSE). Enabling delivery control requires
switching off the bella/clara clones (or an opt-in second model entry —
the two TTS variants cannot usefully co-reside).

- Model: `Qwen3-TTS-12Hz-1.7B-VoiceDesign-GGUF` (already downloaded)
- Sample generated: `/tmp/bella_designed_voice.wav` (regenerable; instruct
  was "A witty, confident woman with a playful, sassy edge; conversational
  and warm.")
- App-side prior art for wiring delivery tags: `response_cleaner.py` strips
  tags before TTS; an `[amused]`-style tag → instruct mapping is natural.

### `perf_mode=cuda_perf` — benchmarked, REJECTED
~4.0 → ~6.0 GiB VRAM (stateful decoder graph caches) for ~15 ms first-byte
gain. VRAM is the scarce resource on this card; not worth it.

### Not worth pursuing
- `x_vector_only_mode`: would cut the 14 s first-synthesis (skips ICL
  reference encoding) but degrades clone fidelity; warmup already absorbs it.
- `stream_frames_per_event` / `stream_chunk_policy`: default `grow`
  (1, 2, 4, 8, 12 frames...) is already latency-optimal for realtime.

### For the audiobook pipeline (not Bella)
`stitch_decode=true` voices all text chunks in one decoder pass — the doc's
measured long-form numbers: 7 vocoder runs / 159.9 s → 1 run / 57.5 s (per-
chunk voicing re-voices the clone reference and zeroes the vocoder cache at
every chunk boundary). Big win for batch synthesis; irrelevant for Bella's
sentence-by-sentence streaming.

## Trained custom voice (LoRA) — the long-term path

- **Runtime support**: `qwen3_tts.lora` session option loads a PEFT
  Talker/Subtalker adapter at session creation; `lora_scale` blends strength;
  a trained voice may ship `speaker_embedding` + `tts_config.json` sidecars,
  selected via `voice_id`.
- **Local tooling** (in `audio.cpp/tools/lora/`, not mentioned in the vendor
  doc): `prepare_fish_audio_adapter.py` (converts Fish Speech Lightning LoRA
  finetunes to runtime safetensors) and `merge_lora.py` (binds a LoRA to the
  base GGUF — a trained voice can be baked into a standalone GGUF).
- **Training itself is NOT in audio.cpp** — needs an upstream finetune run
  (Fish Audio Lightning or any PEFT trainer producing the right adapter
  format) on a dataset of the target speaker (clean recordings + transcripts,
  minutes to an hour of audio).

Expected benefits over the ICL clone: more consistent voice, faster (no
reference prompting — the 14 s first-synthesis likely disappears), persona/
delivery baked into the weights. Serving side is already ready for the result.

## Options ranked by effort

| Option | Effort | Gains | Keeps bella/clara? |
|---|---|---|---|
| Mood-variant reference WAVs | hours, no training | static delivery variety | yes |
| Switch to VoiceDesign | config + voice design by ear | per-turn `instruct` delivery control | no |
| VoiceDesign as opt-in second entry | swap config + `.env` switch | both worlds, chosen per session | yes (Base stays default) |
| Trained custom voice (LoRA/merged GGUF) | external finetune run + dataset | consistency, speed, baked persona | supersedes clones |

## Open questions

- Ear verdict on the designed voice (sample above) vs the bella clone.
- Whether per-turn delivery control is worth losing the clones — or whether
  the mood-library approach covers enough of the need.
- Where the finetune for a trained voice would run (upstream ecosystem,
  not audio.cpp).
