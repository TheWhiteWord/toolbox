# Voice registration (`clone_voice`)

How a WAV reference clip becomes a working qwen3_tts voice, and the exact
llama-swap/audio.cpp contracts `toolbox/audio/clone_voice.py` (pipeline) and
`voice_common.py` (shared primitives) depend on. Reader:
someone maintaining or extending the plugin.

## Pipeline

1. **Validate** the input: RIFF/WAVE PCM (stdlib `wave`), at most
   `MAX_REFERENCE_SECONDS` (300).
2. **Pre-check** the three swap model ids (`qwen3_asr`,
   `qwen3_forced_aligner`, `qwen3_tts`) with `GET /v1/models`. A missing id
   fails before any work, listing the available ids and the config fix.
3. **Transcribe** — `POST /v1/audio/transcriptions` (multipart: `model`,
   `language`, `file`) → `{"text": ..., "timing": ...}`. The swap entry may
   force a language (`qwen3_asr` runs with `--request-option
   language=English`); an explicit request language overrides it.
4. **Align** — `POST /upstream/qwen3_forced_aligner/v1/audio/alignments`
   (multipart: `model`, `text`, `language`, `file`) →
   `{"text", "language", "words": [{word, start, end, start_sample,
   end_sample, confidence}], "timing"}`. The aligner requires a language;
   when the caller omits it, the tool picks one from the transcript's script
   (`ja`/`ko`/`zh`/`ru`/`ar`/`el`, else `en`).
5. **Write** `<name>.wav` (the input bytes, unchanged) and `<name>.json`
   (name, source, language, audio format, transcript, word_count, words,
   timing) atomically.
6. **Upsert** `<name>|<flat transcript>` in `voices/prompt_text` — one line
   per voice, transcript flattened to one line. Atomic temp + replace;
   identical transcript means no rewrite.
7. **Insert** `<name>` into the `qwen3_tts` entry's `capabilities.voices` in
   the llama-swap config: timestamped backup, atomic replace, no-op when
   already listed. The edit is line-based and key-based (not a YAML
   round-trip), so comments and formatting are preserved.

## Why `/upstream/<model>/v1/audio/alignments`

llama-swap routes `/v1/audio/speech` and `/v1/audio/transcriptions` itself,
but not `/v1/audio/alignments`; through the public prefix that path 404s.
`/upstream/<model>/...` proxies to the named upstream, which is how the
aligner is reached. The aligner is a separate model entry (`--family
qwen3_forced_aligner --task align`); it is not part of `qwen3_asr`.

## Swap config

Add the aligner entry (paths are this machine's):

```yaml
  qwen3_forced_aligner:
    name: "qwen3_forced_aligner"
    cmd: "/mnt/AI/AI_Runtimes/audio.cpp/audiocpp_server --host 127.0.0.1 --port ${PORT} --backend cuda --model /mnt/AI/Models/GGUF/qwen3-forced-aligner-0.6b-f16.gguf --family qwen3_forced_aligner --task align --mode offline"
    env:
      - "LD_LIBRARY_PATH=/usr/local/cuda-12.9/lib64"
    metadata:
      kind: "align"
    capabilities:
      in: [audio, text]
      out: [text]
```

The GGUF on disk is F16 (`qwen3-forced-aligner-0.6b-f16.gguf`); the public
model doc shows a q8_0 package that is not installed here.

`capabilities.voices` is discovery: `GET /v1/audio/voices` and the plugin's
voice validation read it. The qwen3_tts server itself reads
`voices/prompt_text` + `voices/<name>.wav` per request, so synthesis with
the new voice works as soon as the files are written; a swap reload/restart
is needed before the name appears in `/v1/audio/voices`. The tool returns
`reload_required: true` and the backup path.

## Files and idempotency

- `<name>.wav` — the reference, byte-identical to the input (no resampling
  or normalization; the server handles the format).
- `<name>.json` — the alignment artifact. Word timings are in the input
  file's sample domain; `start`/`end` are seconds, `*_sample` are samples.
- `prompt_text` — `<name>|<transcript>`; the transcript is the ASR text,
  flattened to one line.

Re-running with the same clip bytes and name returns the existing
registration without re-running ASR/alignment. A different clip with the
same name refuses unless `overwrite: true` (replaces the wav/json/prompt
line). A missing or unusable swap config fails before any file is written.

## Limits and failures

- **WAV only** — swap's upload endpoint takes WAV and the repo is
  stdlib-only (no ffmpeg dependency). Convert before calling.
- **300 s cap** (`MAX_REFERENCE_SECONDS`); shorten the reference clip.
- **Empty transcript or empty word list** is an error, not a silent install.
- **Missing model id** — error lists the available ids and the config fix.
- **Missing swap config or missing `capabilities.voices`** — error before
  writes.
- **Partial failure** — if the capabilities edit fails after the files are
  written, the error says so; the voice files exist but are not listed.

## Design choices

- **Provisioning, not synthesis.** The tool never renders speech; use
  `tts_audiobook`/`tts_read` to hear the new voice.
- **No post-processing** of the reference: input bytes are the reference.
- **Line-based YAML edit** rather than a YAML round-trip: the repo is
  stdlib-only, and a round-trip would drop comments/formatting in a runtime
  config. If the structure is not found, it refuses instead of inventing it.
- **Language heuristic** is explicit about its limit: script detection, not
  full language ID. Pass `language` for ambiguous Latin-script languages.