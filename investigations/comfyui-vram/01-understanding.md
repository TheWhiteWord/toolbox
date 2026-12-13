# ComfyUI VRAM coordination — investigation notes

Temporary task space for planning the VRAM guard between Hermes agents (running
locally via llama-swap) and ComfyUI. Not a shipped part of toolbox; the final
design lands in a plugin category + agent instructions.

---

## 1. The problem

When the `graphic` agent runs **locally**, its brain is a llama-swap model
occupying up to ~14-15 GiB of the 16 GiB card. Any ComfyUI job that loads models
(SD/SDXL/Flux/Wan checkpoints, VAEs, upscalers) then fights with it and OOMs.

When the agent runs **from a cloud provider**, there is no local brain in VRAM
and no fight — the guard must stay inert in that case.

Not all ComfyUI work is heavy: workflow inspection, template browsing, node
listing, dep checks, uploads, output downloads touch no VRAM and can run in
parallel with a loaded LLM. Only jobs that *load models and run inference* need
coordination.

## 2. The inference plane (verified facts, from perch `docs/inference-plane.md`)

- **llama-swap** owns every LLM/TTS/ASR model server, `127.0.0.1:8080`.
  Models load on request and stay loaded. Unload endpoints (verified):
  `POST /api/models/unload` (all) and `POST /api/models/unload/{id}`
  (per-id, non-blocking ~50 ms). The `embedding` model is persistent-group
  (reload cost ~1 s, acceptable).
- **ComfyUI 0.34.2** at `/mnt/AI/ComfyUI-Easy-Install/ComfyUI`, `:8188`,
  started on demand (launcher, perch buttons, or comfy-mcp lifecycle tools).
  Never behind swap. `POST /free {"unload_models": true, "free_memory": true}`
  releases VRAM (consumed by the worker's idle branch, `main.py:421-424`).
- **comfy-cli venv** at `/home/davide/.local/share/comfy-mcp/` — the uniform
  stop/launch mechanism (`comfy stop --port 8188`).
- **Already-decided design** (perch `docs/open/inference/oom-guard.md`,
  2026-12-06, never implemented): guard lives in the *generation scripts* —
  before submitting: `GET :8080/running`, unload per id, poll ≤ 30 s, proceed
  **regardless** (fail-open), `--keep-llm` opts out; after, in a `finally`:
  `POST :8188/free`. Swap daemon itself is never touched (models reload on the
  next request — the local agent pays one cold brain-reload per render task).
  Known ceiling of that design: **the comfy-mcp `run_workflow` tool bypasses
  the guard** — scripts can't intercept MCP tool calls. That ceiling is exactly
  what a Hermes-hook approach fixes.
- One verification still outstanding there: `/free` release latency when idle.

## 3. comfy-mcp 0.10.0 (what Hermes sees)

Configured in `~/.hermes/config.yaml` as MCP server `comfy-mcp`
(`command: ~/.local/share/comfy-mcp/bin/comfy-mcp`, env `COMFY_BIN=…comfy-shim`,
`VIRTUAL_ENV=…python_embeded`, timeout 120 s). Targets this machine's `:8188`
unless `COMFYUI_URL`/`COMFYUI_HOST` say otherwise.

Tool inventory (39 tools, from the installed package), categorized by VRAM impact:

**Heavy — loads models / runs inference on the local GPU:**
- `run_workflow` (wraps `comfy run`; `wait=True` default, or `wait=False` +
  poll via `job`)
- `generate_image` (local SD1.5 default template via `comfy run-template`;
  override via `COMFY_T2I_TEMPLATE`)
- `run_template` (fetch gallery template, fill slots, execute — same run path)

**Not heavy (common misconception, verified):**
- `partner_generate` — runs on the *partner's* hosted infrastructure; the
  local ComfyUI executes nothing. Costs credits, not VRAM.
- `job` (status/wait/watch/cancel/queue), `fetch_outputs`, `get_logs`,
  `system_stats`, `server_info`, `free_memory`

**Lifecycle (manage the server process itself):**
- `launch_comfyui`, `stop_comfyui`, `restart_comfyui`, `update_comfyui`,
  `switch_comfyui_version`

**Pure inspection / filesystem / network — no VRAM:**
- `validate_workflow`, `list_workflow_slots`, `list_workflow_notes`,
  `set_workflow_slot`, `vary_workflow`, `search_templates`, `get_template`,
  `fetch_template`, `search_models`, `download_model`, `download`,
  `upload_file`, `workflow_deps`, `nodes`, `node_dependencies`,
  `list_partner_models`, `partner_model_schema`, `emit_partner_workflow`,
  `auth_status`, `auth_login`, `discover`, `which`, `project`

Note: `free_memory` exists as an explicit tool — an agent *could* be told to call
it, but instruction-following is unreliable; a deterministic hook is better.

## 4. Hermes side (verified in the installed hermes-agent source)

- **Plugin hooks**: `VALID_HOOKS` includes `pre_tool_call` and `post_tool_call`.
  - `pre_tool_call` fires for every tool call with the tool **name** and
    **args**; a callback can **block** the call (returns a block message) or
    **modify the args**. It runs under a timeout and **fails closed** on
    timeout (the only such hook) — a wedged guard blocks the tool call, which
    is the safe direction.
  - `post_tool_call` fires after execution (observer).
  - Plugin hooks are in-process Python (a toolbox plugin category), matching
    the repo convention: logic modules with zero Hermes imports + a thin
    register/adapter layer, settings via `config_schema` (no hardcoding).
- **MCP tool naming**: MCP tools register under toolset `mcp-<server-name>`
  (here `mcp-comfy-mcp`) with their **raw names** (`run_workflow`,
  `generate_image`, …). Hook payloads carry the tool name, so the guard matches
  on names — distinctive enough in practice. Individual MCP tools can be
  enabled/disabled per profile (Hermes toolset config) — the user already uses
  this.
- **Profiles**: each profile scans only its own `plugins/` dir; a central
  toolbox plugin is installed per profile (`hermes plugins install
  file:///mnt/AI/Projects/toolbox#toolbox/<cat>`).
- **Existing precedent**: `toolbox/utils` already registers
  `on_session_start` and writes Hermes config keys from plugin settings
  (`apply.py`), and `provides_hooks` is audited by the plugin validator.

## 5. Candidate designs

**A. Hermes plugin hooks (guard inside the toolbox plugin)**
`pre_tool_call` on the heavy tools → unload swap models (fail-open, poll,
timeout). `post_tool_call` on the heavy tools → `POST :8188/free`. Covers every
path that goes through a tool call with a matching name, including the MCP
tools — fixing the known ceiling of the scripts-only design. Settings-driven:
swap/comfy base URLs, heavy-tool list, timeouts, enable flag, keep-llm opt-out.

**B. Augmented skill scripts (perch's decided design)**
Wrap/extend `run_workflow.py` / `run_batch.py` (detached copies, originals
untouched). Only covers the script path — the MCP tools bypass it.

**C. Both** — hooks for MCP tools, scripts for batch/terminal work.

Whichever wins, an **instruction layer** for the graphic agent is still needed:
which tools to use, `wait=True` locally (async submit + poll brings the brain
back mid-render → fight), batch multiple renders into one call, where outputs
go, and that the guard is automatic.
