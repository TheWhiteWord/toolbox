# Decisions — ComfyUI VRAM coordination

Date: 2026-12-09 (investigation session). Precedes implementation; each
decision names its trigger.

## D1 — The guard lives in Hermes plugin hooks (pre_tool_call / post_tool_call)

User direction: "lean towards hooks; choose by elegance and what creates the
least confusion and distraction to the agent."

Hooks win on both criteria:

- **One mechanism for both render paths.** The hook layer sees every tool call
  by name+args — the comfy-mcp tools (`run_workflow`, `generate_image`,
  `run_template`) and terminal/script launches (`execute_code` running
  `run_workflow.py` / `run_batch.py`, matched by pattern). The guard is one
  module with two match lists, not two guarded paths that can drift.
- **Invisible to the agent.** The agent needs zero new knowledge for VRAM to be
  handled; nothing about the guard enters its instructions. The script-side
  alternative (perch's decided design) would have produced two behaviors
  (script path guarded, MCP path not — its documented known ceiling) — exactly
  the confusion we are avoiding.
- **Fails safe.** `pre_tool_call` is the one hook that fails closed on timeout:
  a wedged guard blocks the tool call rather than letting an OOM through.
  Everything else fails open (swap unreachable → proceed; cloud agent →
  inert).

Guard window = the tool-call window: unload local models when a heavy ComfyUI
job is about to start; free ComfyUI VRAM when that call returns. This is also
the correct batch semantics (D4).

## D2 — The guard lives in `toolbox/utils` (expanded, modularized)

User decision: expand utils, no new category. Fits the category's charter
("capabilities that change Hermes itself, no agent tools") — the guard is
Hermes behavior, not an agent capability.

Modularity per user request ("modular and independent, not one big bulk"):

- `swap.py` stays audio transport; `comfy.py` is new: the guard logic — swap
  running-models probe + per-id unload + poll, ComfyUI `/free`, all plain
  stdlib, zero Hermes imports (repo convention, unit-testable outside Hermes).
- `__init__.py`'s `register()` becomes an orchestrator calling per-domain
  setup functions (audio / comfy); each domain owns its settings keys and
  hooks. Audio behavior unchanged.

## D3 — Render routing for the graphic agent (finalized 2026-12-09)

One route per job — decided jointly with the user, driven by two hard facts:
Hermes caps every comfy-mcp call at **120 s** (so a synchronous `wait=True`
render through MCP cannot exceed ~110 s, and `wait=False` is forbidden
locally by the guard), and MCP has no batch surface.

| Job | Route | Why |
|---|---|---|
| Single short render (images) | MCP `run_workflow` / `generate_image` / `run_template`, `wait=True` | one guarded call; fits the 120 s cap |
| Long render (video) | script `run_workflow.py --timeout …` via terminal | no MCP cap; same guard (script pattern) |
| N variations / sweeps | script `run_batch.py` via terminal | one guarded call frees once after all N; MCP has no batch |
| Live progress on jobs the agent didn't start (user's tab, perch) | script `ws_monitor.py` | MCP `job` covers status; this gives per-node WS progress |
| Everything else (surgery, templates, deps, models, uploads, outputs, lifecycle, diagnostics) | MCP tools | see D6's kept list |

**Deliberately unrouted scripts** (stay in the skill, not in the agent's
instructions): `extract_schema.py`, `check_deps.py`, `auto_fix_deps.py` —
covered by the MCP surgery/deps set; `hardware_check.py`,
`comfyui_setup.sh`, `health_check.py` — system-manager work, not executor
work.

**MCP timeout cap kept at 120 s on purpose** (user decision): it is the
safety net for every other tool; long renders take the script route instead
of raising it.

Hard rules for the instruction layer (local brain only):
- **`wait=True` always** (the guard enforces it anyway, transparently).
- **Chained pipelines (txt2img → upscale) belong in ONE workflow** when
  possible; sequential tool calls work but each pays a model reload between
  steps.
- **Update/version-switch requests go to the user** (user decision):
  `update_comfyui` / `switch_comfyui_version` are hidden — the agent asks,
  never does. Install discipline is the user's.
- Lifecycle: `launch_comfyui` when the server is down; `stop_comfyui` per
  the plane's "whoever needs it owns it" rule.

## D4 — Cleanup policy: VRAM-holding models are the signal, not swap reachability

User correction (2026-12-09): swap is often up **while the brain is in the
cloud**, serving CPU complements (embedding, pocket_tts, qwen3_asr) that never
fight for VRAM. "Swap reachable ⇒ local plane" is wrong; "swap down ⇒ cloud"
is wrong too. The corrected logic — one signal, no Hermes config reading:

- **Pre (before a heavy job):** probe `GET /running`. Models on the spare
  list (default: the CPU audio ids) are never touched — they hold RAM, not
  VRAM. Everything else running **is VRAM-holding by definition** → unload
  per-id, fail-open. Nothing running, or swap down → nothing to do.
- **Post (after the job):** free ComfyUI (`POST :8188/free`) **iff the pre-step
  actually unloaded at least one VRAM model.** Otherwise inert.

Why "unloaded something" is the right detector, case by case:

| Case at probe time | Pre | Post | Outcome |
|---|---|---|---|
| Local brain (any profile using swap GPUs) | its model is resident — the agent just used it to make this tool call — unload it | free | brain reloads next turn; correct |
| Cloud brain + swap serving CPU complements (user's scenario) | spare-list models only → nothing unloaded | no free | renders proceed, ComfyUI stays hot, back-to-back renders fast |
| Cloud brain + another local consumer holds VRAM (perch chat, another session) | unload it | free | that consumer gets the card back on its next request |
| Swap down / unreachable | nothing | nothing | fully inert |

Unloading whatever VRAM swap holds before a render is never wrong: the render
needs the memory regardless of whose model sits in it. The post-free then
returns it to whoever resumes.

- **Spare list (`comfy_spare_models`, default `pocket_tts,qwen3_asr`):** CPU
  models are spared because unloading them buys ComfyUI nothing and costs a
  voice/embedding reload. The persistent `embedding` model is NOT spared by
  default (perch's decision: reloads in ~1 s, acceptable) — which means a
  cloud-brain render with only embedding up does trigger a post-free; add
  `embedding` to the spare list if follow-up-render speed ever matters more
  than that ~1 s reload. It is a setting, not a hardcode.
- **Batch/queue:** the free lands at the end of the guarding tool call, so a
  `run_batch.py` batch (N renders in one call) frees once, after all N
  complete. Bonus safety verified from ComfyUI source: `/free` flags are
  consumed by the worker's *idle* branch — a free posted while another job
  still runs takes effect only when the queue drains. Queue semantics are
  inherently "clean when all complete".
- Cost accepted (inherent to one 16 GiB card): back-to-back single renders
  under a local brain each pay one brain reload + one ComfyUI model reload.
  The fix is batching, which D3 makes the designated route for multiples.

## D5 — Settings, not hardcoding (user requirement)

All knobs live in `toolbox/utils` `config_schema` (flat, `comfy_`-prefixed),
mirroring the audio keys' pattern: defaults in code pinned by tests, empty
string → env var → loopback fallback:

| Key (draft) | Default | Meaning |
|---|---|---|
| `comfy_guard_enabled` | `true` | master switch |
| `comfy_swap_base_url` | `""` | swap base; empty → `SWAP_BASE_URL`, then loopback `:8080` |
| `comfy_base_url` | `""` | ComfyUI base; empty → loopback `:8188` |
| `comfy_heavy_tools` | `run_workflow,generate_image,run_template` | MCP tool names that trigger the guard |
| `comfy_script_patterns` | `run_workflow.py,run_batch.py` | substrings that flag a terminal command as a render |
| `comfy_unload_timeout_s` | `25` | max seconds to wait for models to unload (fail-open after); kept under Hermes' 30 s hook budget so a wedged model trips the guard's own fail-open first, not the fail-closed hook timeout |
| `comfy_keep_llm` | `false` | opt-out: guard frees after, but never unloads the brain |
| `comfy_free_after` | `true` | opt-out for the post-render free |
| `comfy_spare_models` | `pocket_tts,qwen3_asr` | swap ids never unloaded (CPU models hold RAM, not VRAM) |
| `comfy_mcp_exclude` | `partner_*` | glob/name list the plugin writes into `mcp_servers.comfy-mcp.tools.exclude` (D6); empty → plugin never touches the filter |

Open (settle during implementation): whether to add `comfy_force_wait`
(pre-hook rewrites `wait=False` → `true` on heavy tools).

## D6 — The plugin curates the comfy-mcp toolset (no "don't use X" instructions)

User decision: hide unwanted MCP tools so instructions never conflict with
what the agent can see.

Verified mechanism: each profile's `mcp_servers.comfy-mcp.tools.include` /
`tools.exclude` list in config.yaml filters what the agent is offered — exact
names or fnmatch globs (`hermes tools disable comfy-mcp:<tool>` writes it).
Defaults today: no filter → all 39 tools enabled.

**The curated list (finalized with the user, 2026-12-09)** —
`partner_*, list_partner_models, emit_partner_workflow, auth_*,
update_comfyui, switch_comfyui_version` — hides 8 of the 39:

- `partner_generate`, `partner_model_schema` (via `partner_*`), plus
  `list_partner_models` and `emit_partner_workflow` named explicitly — the
  glob misses both (neither starts with `partner_`); paid hosted infra;
  credits are never spent without asking.
- `auth_status`, `auth_login` (`auth_*`) — account management.
- `update_comfyui`, `switch_comfyui_version` — install maintenance; the
  agent asks the user instead (user decision).

**`free_memory` stays visible (user decision, revised same day):** a cloud
brain has no guard freeing for it, so an explicit free is its only way to
hand the card back voluntarily; locally the guard already freed (or is
about to), so a manual call is at worst a no-op. The local briefing says
exactly that instead of forbidding the call.

Kept visible (31): the render trio, `job`, `get_logs`, `fetch_outputs`,
`system_stats`, `server_info`, the lifecycle trio, the workflow-surgery
quintet (`validate_workflow`, `list_workflow_slots`, `set_workflow_slot`,
`list_workflow_notes`, `vary_workflow`), the template trio, the deps/models
septet (`workflow_deps`, `nodes`, `node_dependencies`, `install_node`,
`search_models`, `download_model`, `download`), `upload_file`,
`free_memory`, and the comfy-cli meta-tools `discover`, `which`, `project`
(user decision: kept as read-only diagnostics).

Design: the plugin owns the curated list as a **settings key**
(`comfy_mcp_exclude`, default e.g. `partner_*` — paid credit tools never
visible without explicit consent), enforced with the existing self-heal
pattern (`on_session_start`, same as `enforce_model`): if the profile's filter
drifted from the setting, rewrite it. Off/empty → hands the toolset back to
whoever edited the config.

The instruction layer then only ever describes tools that exist for the agent.

## D7 — Agent experience: briefed before, informed after, corrected at the moment

User concern (2026-12-09): a local agent may get confused — not understand why
it can't do certain things during inference, plan parallel work around a
running job, or misread the delays the guard causes. Question: tell it
beforehand, afterhand, or via a session-start script it must run?

Answer: all three moments, all automatic — no script for the agent to run or
forget (its own `on_session_start`/`pre_llm_call` hooks do the check; a
script would depend on agent cooperation). Verified mechanisms in the Hermes
source: `pre_llm_call` may return `{"context": …}` to **inject** into the LLM
call; `transform_tool_result` may **rewrite** any tool's result; `pre_tool_call`
may **block with a message** the agent reads as the tool result.

1. **Beforehand — mode briefing (first LLM call of a session).** The plugin
   reads the profile's `model.provider` (same config access `apply.py` already
   uses) and, if local (`llama-swap`), injects a short briefing:
   - you are running on a local 16 GB GPU shared with ComfyUI;
   - renders run **synchronously** — there is no "while it renders": your turn
     waits inside the tool call and you get progress + outputs in the result;
   - VRAM is managed **for you** (models unload before a render, memory is
     freed after) — never call `free_memory` or unload models yourself;
   - expect a short delay around renders (model reloads) — that is normal, not
     an error;
   - monitoring/inspection tools are always free to use (they use no VRAM).
   Cloud → a one-liner or nothing (setting-toggled). The briefing is generated
   from live facts (mode + loaded models), not a hardcoded essay.
2. **Afterhand — result annotation (`transform_tool_result` on heavy tools).**
   One appended line in the render's result: what the guard unloaded, that it
   freed after, and that the next reply may pay a short reload. Explains the
   delays the agent would otherwise misread as tool slowness.
3. **At the moment — transparent correction instead of silent rewriting.**
   `wait=False` on a heavy tool in local mode: the pre-hook rewrites it to
   `wait=True` (settles the earlier `comfy_force_wait` open item — chosen over
   blocking: no wasted turn) **and the result annotation says so**. If a
   rewrite is impossible, block with the reason as the tool result — the agent
   learns and self-corrects within the session.

Premise corrected (user's monitoring worry): `ws_monitor.py`, `job` status,
`get_logs` etc. consume **zero VRAM** — they are observation only and always
available to a local agent. The real constraint is simpler: during a
synchronous render the agent's turn is *blocked inside the tool call*, so
there is no "during" to plan around — the briefing teaches that model of
reality instead of banning tools.

New setting: `comfy_brief_enabled` (default `true`) — turns layer 1 off for
profiles that want zero injected text.

## Status of the instruction layer (skill)

Deferred by the user until the toolset and its operation are settled — this
folder's D3/D6/D7 output is its future input, not the deliverable yet.
