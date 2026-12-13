# Implementation plan — ComfyUI VRAM guard in toolbox/utils

Sequenced, each step verifiable on its own. Skill scripts are NOT modified:
the original comfyui skill stays untouched (user requirement — our
implementation detached); the guard intercepts at the Hermes tool-call layer.

## Step 1 — Guard transport module: `toolbox/utils/comfy.py`

Plain stdlib (`urllib`, `json`, `time`), zero Hermes imports:

- `probe(swap_base) -> list[str] | None` — running model ids; `None` = swap
  unreachable (⇒ inert, cloud/localless).
- `unload(swap_base, ids, timeout_s) -> dict` — `POST /api/models/unload/{id}`
  per id, poll until gone or timeout; **fail-open** (returns anyway); skips the
  persistent `embedding` entry cost is known ~1 s — unload-all acceptable, but
  per-id keeps it minimal.
- `free(comfy_base) -> bool` — `POST /free {"unload_models": true,
  "free_memory": true}`.
- `is_heavy(tool_name, args, settings) -> bool` — name in `comfy_heavy_tools`,
  or (terminal-ish tools) a `comfy_script_patterns` substring in the
  serialized args/command.

Unit tests alongside the existing `tests/test_utils.py` style: fake swap/comfy
via a stubbed opener; cover probe-failure → inert, unload fail-open, free
payload, heavy matching for both routes.

## Step 2 — Plugin wiring: `toolbox/utils/__init__.py` (modularize)

- Split `register(ctx)` into `register_audio(ctx)` + `register_comfy(ctx)`;
  `register` orchestrates. Audio path byte-identical in behavior.
- `register_comfy` registers four hooks:
  - **pre_tool_call**: if `comfy_guard_enabled` and `is_heavy(...)`:
    - if not `comfy_keep_llm`: probe `GET /running`; unload every running
      model not on `comfy_spare_models` (≤ `comfy_unload_timeout_s`,
      fail-open); remember what was unloaded, keyed by tool_call_id.
    - local mode + `wait=False` in args: rewrite to `wait=True` (D7 layer 3;
      settles `comfy_force_wait` — rewrite + transparent annotation, never a
      silent change). Never blocks on success; a timeout of the hook itself
      fails closed (Hermes guarantee) — acceptable: worst case a blocked
      call, never an OOM.
  - **post_tool_call**: if heavy and the pre-step unloaded ≥ 1 VRAM model and
    `comfy_free_after`: `free(comfy_base)`. Observer; failures logged, never
    raised. Swap-up-with-only-CPU-models (cloud-brain + swap complements,
    D4) → nothing was unloaded → no free → ComfyUI stays hot.
  - **transform_tool_result**: on heavy tools, append the guard's one-line
    report (what was unloaded, freed after, any `wait` rewrite) — D7 layer 2.
  - **pre_llm_call**: once per session, if `comfy_brief_enabled`: read the
    profile's `model.provider`; local → inject the mode briefing; cloud →
    one-liner or nothing (D7 layer 1).
- `register_comfy` also joins the existing `on_session_start` (shared with
  `enforce_model`): enforce the `comfy_mcp_exclude` tool filter (D6) — if the
  profile's `mcp_servers.comfy-mcp.tools.exclude` drifted from the setting,
  rewrite it; empty setting → never touch the filter.
- `plugin.yaml`: add `pre_tool_call`, `post_tool_call`, `transform_tool_result`,
  `pre_llm_call` to `provides_hooks`; add
  the D5 keys to `config_schema`; bump version; description updated (audio +
  ComfyUI VRAM coordination).

## Step 3 — Instruction layer for the graphic agent (DEFERRED by user)

Not built in this pass. The user wants it only once the toolset and its
operation are fully understood. When picked up, its input is D3 + D6 (the
curated tool list means instructions only ever describe visible tools):

- Routing table (D3): single render → MCP `run_workflow`/`generate_image`/
  `run_template` `wait=True`; N variations → `run_batch.py` in one terminal
  call; inspections any time; lifecycle via `launch_comfyui`/`stop_comfyui`.
- VRAM protocol as one line of truth: "VRAM is managed for you automatically;
  never call `free_memory` manually, never unload models yourself, always
  wait synchronously locally."
- Error recovery: `job(action="error")` → `get_logs`; OOM-looking failure →
  retry once after the guard's free (plane settles) before escalating.
- Outputs: use the existing `toolbox_images.workflow_run_output_dir` path
  convention (settings-driven, no hardcoding).
- Old graphic comfyui skills: ignore/retire per user (do not delete in this
  task; flag for the user to remove).

## Step 4 — Install + verify (live)

1. Commit toolbox; `hermes plugins install "file:///mnt/AI/Projects/toolbox#toolbox/utils" --force --enable` in the graphic profile (and any other local-brain profiles).
2. `hermes plugins validate toolbox/utils` (provides_hooks audit).
3. `hermes hooks test pre_tool_call --for-tool run_workflow` (dry fire).
4. Live: start swap, load a chat model (one request), then via the graphic
   agent run `generate_image`; observe in swap logs: unload fired before,
   `/free` after. Then the user's actual cloud scenario: swap up serving only
   `pocket_tts` (one TTS request), brain provider on cloud → render → confirm
   NO unload fired (spared) and NO `/free` after (ComfyUI stays hot).
   Swap stopped entirely → same inert result.
5. Measure `/free` release latency when idle — closes perch's outstanding
   verification (`docs/open/inference/oom-guard.md`); record the number here
   and, if the user wants, hand it to perch's docs.

## Step 4 results (2026-08-24, toolbox-utils v0.7.0, verified live)

Install: `hermes -p graphic plugins install "file:///…#toolbox/utils"
--force --enable` → v0.7.0 in `profiles/graphic/plugins/`, validate clean
(all 14 checks; declared hooks = registered hooks). Curation applied via
`hermes -p graphic utils`: `mcp_servers.comfy-mcp.tools.exclude` written;
the agent session confirmed partner/auth tools absent from its toolset.
`swap-audio` needed no disabling — the enabled entry in graphic's
`config.yaml` is stale (the plugin is not installed anywhere); nothing
loads it. The default home (~/.hermes) still runs toolbox-utils v0.5.1.

Scenario A — GPU model resident (qwen-35B-A3B up, ComfyUI down → launched
by the agent via comfy-mcp): end-to-end through a real `hermes -p graphic
-z` oneshot session. Observed at 2 s resolution: `launch_comfyui` fired no
unload (not heavy — correct); `run_workflow` → qwen-35B unloaded (swap
list empty, 0.34→14.9 GB free), Krea loaded into the freed VRAM, 512²
render delivered (`503a4cbc_000.png`, ~60k unique colors, server dup
deduped by the agent per skill), ComfyUI freed after (~15.9 GB free).
Finding: the release landed up to ~60 s after render end while other
activity was in flight (queue-drain/idle-branch path); direct idle
measurement below shows the mechanism itself is fast.

Scenario B — swap serving only `pocket_tts` (one TTS request, 207 KB WAV):
fired the installed Guard directly with a heavy `run_workflow` call —
fully inert: no unload (spared), no state entry, no free owed, no
annotation, pocket_tts untouched. Scenario C — swap unreachable (dead
port): same inert result, no exceptions.

`/free` latency when idle (models loaded by a fresh render, queue empty):
POST round-trip **1 ms**; actual VRAM release **≈ 1 s**
(vram_free 0.75 → 14.88 GB). Answer for perch's oom-guard note: the
mechanism is effectively instant when the queue is idle; under in-flight
activity (guard posts right after a job while the worker is busy) the
release can lag up to ~1 min — the flags land when the queue drains.

Open finding (not a defect): `transform_tool_result` annotates only
string results (unit-pinned); the comfy-mcp inline result reaches the
hook as a non-string, so the agent did not see a `[toolbox-utils: …]`
line on the MCP render path. Script/terminal routes do get the
annotation. Whether to extend the transform to dict results (e.g. add a
key instead of replacing the payload) is a design decision pending user
input.

## Step 4 field bugs (found live by the graphic agent, fixed same night)

Two bugs the unit suite could not see — both surfaced only when a real
gateway session rendered while a local brain held the card:

1. **v0.7.1 — `is_heavy` exact-matched tool names.** Live sessions call
   the render tools registry-prefixed (`mcp__comfy_mcp__run_workflow`);
   the exact match never classified them as heavy, so the guard was inert
   on every real MCP render. Earlier "successes" went through the
   terminal/script route (pattern-matched in the args) and hid the bug.
   Fix: the heavy match also runs on the bare name after the last `__`.
2. **v0.7.2 — the post-render free never fired in live dispatch.**
   Hermes fires `transform_tool_result` BEFORE the executor's
   `post_tool_call` on the registry/terminal paths, and the transform
   owns (pops) the guard's per-call entry — so post found nothing and
   `/free` was never posted. Symptom: render succeeds, ComfyUI keeps the
   card, the brain dies on every reload ("upstream command exited
   prematurely"). Fix: the free settles idempotently from whichever hook
   reaches the entry first; a dict MCP result still settles the free
   even though it returns no annotation; blocked calls are marked
   owed=False.

Final verified cycle (2026-12-14 00:13, graphic desktop session, local
brain qwen-35B resident): unload inside the render call (14.77 GB free) →
models load, render runs → ComfyUI freed seconds after completion → brain
reloads → session continues (vision QA alongside the reloaded brain). No
provider errors.

Deployment rules learned (also for the plugin README, Step 5):
- A plugin install/update reaches only agent processes BORN after it —
  long-running gateways/desktop apps keep the plugin set they started
  with; restart `hermes-gateway.service` (and any live app) after an
  install/update.
- Every Hermes home that runs the plugin needs its own copy and its own
  `hermes utils` apply (default home AND graphic profile both verified);
  the MCP exclude filter is per-profile config.
- The stale `swap-audio` entry in graphic's `plugins.enabled` is inert
  (no such plugin installed anywhere); harmless to leave, cleaner to
  remove.

## Step 5 — Closeout

- Update `toolbox/utils/README.md` (new files, keys, data flow, testing) and
  the root `README.md` category row.
- Move the essential facts from `investigations/comfyui-vram/` into the
  plugin README; keep the investigation folder as history or delete per user.
- Tell perch: the oom-guard design is superseded on the Hermes side by this
  hook guard (perch's `/free` button unaffected); its outstanding `/free`
  latency question gets answered by our step 4.5.

## Open items to settle with the user during work

- The concrete `comfy_mcp_exclude` default beyond `partner_*` (D6 gives the
  mechanism; the curated list itself is chosen when the toolset is walked).
- Whether other profiles (dev, researcher, …) also get the plugin or graphic
  only.
- Instruction surface (skill vs SOUL) — deferred with Step 3.
