# toolbox

Local-inference tool library + Hermes plugin skins. One repo, one category
per directory; every category is a **self-contained Hermes plugin** (own
`plugin.yaml`) and a **plain importable package** for other applications —
the same files serve both.

```
hermes plugins install TheWhiteWord/toolbox#toolbox/audio
pip install git+https://github.com/TheWhiteWord/toolbox.git   # apps: from toolbox.audio import …
```

## What it is not

- **Not an API server.** No process of ours is ever started. The inference
  plane is llama-swap's OpenAI HTTP surface (`:8080`); pipeline logic here
  just calls it. Toolbox_API's supervisor shape is retired for good.
- **Not MCP.** Agents on this machine are Hermes profiles; they get tools
  in-process via plugins. MCP would add a shim process and a protocol hop
  for a consumer that doesn't exist. Rejected 2026-12, premise: "a second
  agent client needs discovery" — revive only if that app appears.
- **Not a tool hub.** Each tool gets its own toolset string (e.g.
  `audiobook`); Hermes toggles per profile × platform. A category never
  imports another category — a subdir install must stay self-contained.

## Categories

`utils` is the category for what does not expose tools — it complements
Hermes itself (voice, ears) instead of extending the agent.

| Category | Tools | Status |
|---|---|---|
| `toolbox/audio` | `tts_audiobook` (GPU clone, long narration), `tts_read` (CPU pocket_tts, read-to-file), `clone_voice` (install a clone voice from a WAV), `voice_design` (compose/verify a description/identity/script), `voice_design_deliver` (VoiceDesign audio + JSON card); skill: `voice-design` (agent-side four-step flow) | active |
| `toolbox/vision` | `vision_analyze_task` — curated task prompts (character sheet, setting doc, style block, OCR, continuity) over swap's vision models; the model is a user setting picked from the manifest's list | active |
| `toolbox/web` | search: `searxng_search` (scoped keyword search), `searxng_entity` (Wikipedia/Wikidata facts), `searxng_suggest`, `searxng_catalog`; extraction: `firecrawl_scrape` (one page with focus/toc/section/must_contain views, screenshot to file), `firecrawl_map` (sitemap URL discovery), `firecrawl_crawl` (bounded site walk), `firecrawl_batch_scrape` (parallel pages); output: `web_save` (verbatim write of the agent's own content to a caller-chosen path); skill: `web-research` (routing + deep-research workflow) | active |
| `toolbox/utils` | **no tools** — capabilities that change Hermes itself: TTS providers `pocket_tts` (CPU) and `qwen3_tts` (GPU clone), STT provider `qwen3_asr` on swap; plus the ComfyUI VRAM guard (unload local models before a render, free ComfyUI after), the comfy-mcp toolset curation, and a local-brain session briefing. Per-profile masters: `audio_enabled` / `comfy_enabled` | active |

## Beyond Hermes

`vs-code/mistral-voice/` is not a category/plugin: it is a protocol bridge
that runs Vibe (the VS Code extension) dictation and narration on llama-swap
— `qwen3_asr` + `pocket_tts`, English pinned, no Mistral billing. See
[vs-code/mistral-voice/README.md](vs-code/mistral-voice/README.md).


## Conventions

- **Tool descriptions are for the agent as consumer, not the developer.**
  State what the tool does and when to pick it over its siblings — nothing
  else. No engines, endpoints, config keys, or pipeline mechanics (the
  agent sees params and the returned payload, nothing else). Nothing the
  schema or a param description already says. Param descriptions: one line,
  only what the agent must know to fill the value correctly.
- Logic modules carry **zero Hermes imports** (plain HTTP/filesystem) —
  unit-testable outside Hermes, importable by any app. The plugin layer is
  schemas + thin handlers only. The one exception is a provider adapter
  (`toolbox/utils/providers.py`): it must subclass Hermes's ABC, so it stays
  a thin shim over a Hermes-free transport module.
- Stdlib only. `wave`/`io` for WAV merge, `urllib` for HTTP.
- **Every category has a `README.md`** that explains its architecture —
  what it is, the file map, the data flow, its config keys, how to test
  and install it, and what it deliberately does not do. `docs/` holds
  only documentation that describes the system as it is now: external
  API surfaces, protocols, operational procedures. No plans, phase
  tables or job specs — `git log` is the history. See
  [docs/hermes-plugin-conventions.md](docs/hermes-plugin-conventions.md).
- Ported pieces keep their provenance: `audiobook.py` logic descends from
  `Toolbox_API/app/tools/audiobook.py` + `services/tts_qwen.py` (numpy/soundfile
  merge replaced by a stdlib `wave` implementation).

## Restore (disaster recovery)

One file per machine listing every Hermes plugin and its install command
lives at [`docs/restore.md`](docs/restore.md) — on GitHub, so a reset is a
20-minute re-install, not archaeology.
