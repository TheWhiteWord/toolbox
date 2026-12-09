# Design intent — toolbox

What this repo is, what it refuses to be, and the one row nobody owned.
Written before the first build session; revised only by decision.

## What it is

A library of **pipeline logic over llama-swap's HTTP surface**, exposed to
Hermes agents as plugins and to other applications as a plain Python package.
The same category directory serves both: `plugin.yaml` + `register(ctx)` make
it a Hermes plugin (installable per-subdirectory), and the Hermes-free logic
modules make it importable anywhere.

Why it exists: the old Toolbox_API welded an API proxy, policy layer, TTS
wrapper and VRAM arbiter into one supervisor process — every change forced a
change in the others, and nothing could use its capabilities without it
running. perch retired the supervisor. What survived was the pipeline logic
(audiobook chunk/merge) that swap will never own: swap is a request router,
not a pipeline engine. That logic needs a home that neither requires a server
nor locks it to Hermes.

## The division of jobs

| Job | Owner | Settled |
|---|---|---|
| Model lifecycle, VRAM, routing, HTTP surface | llama-swap | yes |
| TTS/STT **providers** (spoken replies, transcription) | `swap-audio` plugin | yes |
| ComfyUI (image gen, workflows) | comfy-mcp + comfyui skill | yes (leave last) |
| Vision describe | `toolbox/vision` — curated task prompts (the per-task directives live in `tasks.py`, the single source of truth); generic image Q&A stays with built-in `vision_analyze` | yes (this repo) |
| **Pipeline composition over swap** (audiobook chunk+merge, later voice design/clone) | **this repo** | **this project** |

The rule that keeps it apart: **toolbox never becomes the only way to do
something.** Every single-shot capability stays a plain swap HTTP call any
client can make; toolbox owns only the composition an app shouldn't have to
reimplement.

## What it refuses to be

- **Not a server.** No process of ours is started, by perch or anything
  else. If a category needs swap, it calls swap; if swap is down, the tool
  reports that. The "who starts it" question is answered: nobody starts us.
- **Not MCP.** Agents here are Hermes profiles; they get tools in-process.
  MCP rejected 2026-12 (premise: a second agent client needing tool
  discovery; none exists). Plain-app consumers import the package; they know
  what they want and don't need discovery. Revisit only when an MCP-capable
  agent app actually appears.
- **Not a hub.** One toolset string per tool; the category is packaging.
  Categories never import each other — a `plugins install owner/repo#subdir`
  install must stay self-contained.

## Inherited decisions

- Split/merge logic proven in Toolbox_API (`app/tools/audiobook.py`,
  `services/tts_qwen.py`): layered sentence-aligned split, ~333-char chunks
  (Toolbox `.env` tuning, not the 200 code default), 150 ms silence gap,
  qwen3_tts clone voice with the transcript injected server-side — voice
  consistency comes from one shared clone prompt per chunk.
- The numpy/soundfile WAV merge became a stdlib `wave` implementation (same
  behaviour, zero dependencies).
- Old toolbox tools dropped intentionally: the STT wrapper (replaced by
  `swap-audio` providers), comfy tools (comfy-mcp owns it). The vision tool
  was **redesigned, not dropped**: the old `mode`/`thinking` knobs made the
  agent do sampling engineering per call — the new surface exposes only the
  *use case* (`task` enum generated from the registry); per-task sampling
  defaults are curated in `tasks.py` and never reach the agent. Seed tasks
  ported from the vault `vision-understanding` templates (proven in live
  work) + one new task (`continuity_check`, the multi-image case the user
  named). Apps import the same registry. `tts_synthesize` was
  **reinstated as `tts_read`**: the reply-TTS provider wiring does not serve
  "read this document aloud and give me the file" — that is a cheap CPU
  artifact job (pocket_tts, one swap call, server-side chunking), distinct
  from both reply-TTS (no artifact) and the audiobook (GPU, evicts the LLM).
- Old `toolbox` plugin (`~/.hermes/plugins/toolbox`, repo `tts-toolbox-stream`)
  stays on disk, disabled, as reference. The name `toolbox` in the live
  registry is held by it — the new audio plugin ships as `toolbox-audio`.

## Success

- `tts_audiobook` produces a merged WAV from a long text through swap, in
  the configured clone voice, saved under the configured output dir.
- A plain Python app can `pip install` this repo and render an audiobook
  with no Hermes on the machine.
- A new category lands without touching any existing category.
