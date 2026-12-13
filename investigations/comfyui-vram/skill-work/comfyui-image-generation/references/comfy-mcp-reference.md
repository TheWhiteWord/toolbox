# comfy-mcp tool map (this rig, verified 2026-12-09 against comfy-mcp 0.10.0)

comfy-mcp is the **operator control plane** for this profile. Hermes exposes its tools
under the `comfy-mcp` toolset by plain name (`run_workflow`, `launch_comfyui`, …). The
install is a thin wrapper over `comfy-cli` (v1.16.0) talking to the existing ComfyUI on
`127.0.0.1:8188` (Pixaroma Easy-Install portable). It does NOT spawn a second ComfyUI.
The visible toolset is curated by the toolbox-utils plugin (SKILL.md Environment):
partner/credit, account-auth and version-maintenance tools are not exposed.

## Proven behaviors (empirical — do not re-derive blindly)

- **Server lifecycle** (`launch_comfyui` / `stop_comfyui` / `restart_comfyui`): inline-safe
  launch, `extra_args` flag passing, `--fast-disk` auto-inject, `port_in_use` guard, and
  comfy-cli ownership of stop/restart — full detail in SKILL.md operator loop step 1 +
  Guardrails. (Empirically verified; don't re-derive.)
- **`fetch_outputs` does NOT dedup** the server-side `SaveImage` duplicate, and does NO
  non-blank verification. The operator's post-fetch step (del dup + PIL check) is
  mandatory — see SKILL.md loop step 9 + `workflow-management.md` §6.
- **`list_workflow_slots` / `set_workflow_slot` / `vary_workflow`** require **frontend
  format** (`nodes[]`/`links[]`). They fail on the runnable **API-format** graph. For
  variations use `vary_workflow` (frontend) or the batch script route (SKILL.md loop
  step 7) — do not hand-edit the API JSON.
- **`run_workflow(wait=True)`** blocks until done (default 110s). Longer renders do NOT
  go async (`wait=False` is rewritten to `wait=True` by the VRAM guard on a local brain —
  the result annotation says so) — they take the script route (SKILL.md loop step 7).
  A run whose own `timeout_seconds` expires keeps executing server-side: poll
  `job(action="wait")`.
- **Partner/credit templates** (`api:true` in `search_templates`) spend Comfy Cloud
  credits; `run_workflow` fails closed without `confirm_spend=true`.

## Diagnostic: prove a server SURVIVES vs. a call that merely times out

A timed-out call is NOT a verdict on the server: a detached ComfyUI keeps running while
the blocking agent call expires. When a long call "fails" by timeout, prove liveness
independently of that call:

1. Probe `http://127.0.0.1:8188/system_stats` directly (a second terminal, or a
   background loop logging `UP`/`DOWN` + timestamps to a file — never stdout you'd have
   to wait on). Continuous `UP` after the call proves the server persists.
2. `pgrep` the `main.py` PID + `system_stats.argv` confirms which flags applied.
3. Re-probe later (e.g. +20s, +3min) — a one-shot probe right after the call can miss a
   delayed death.

(The launch path itself no longer triggers this: the comfy-shim makes `launch_comfyui`
inline-safe. This diagnostic is for long render/poll calls that hit the 120 s MCP cap.)

## Mandatory post-fetch dedup

`fetch_outputs` leaves the `SaveImage` duplicate in `ComfyUI/output/`. Full
procedure (snapshot-before-run recipe + PIL verify): `workflow-management.md` §6
— the single home for this procedure; not repeated here.

## Tool map (operator-relevant)

**Server / lifecycle**
- `server_info` — confirm ComfyUI up; call FIRST. Returns running/url/hardware/versions/packs.
- `system_stats` — live VRAM per device, RAM, and `argv` (proves which flags applied).
- `free_memory` — unload models / free GPU memory (policy: SKILL.md Guardrails — cloud
  brain's tool; locally the guard already frees).
- `launch_comfyui` / `stop_comfyui` / `restart_comfyui` — lifecycle tools (behavior: see SKILL.md).
- `get_logs` — pull server-side traceback/status messages (error recovery: pair with
  `job(action="error")`).
- NOT EXPOSED (curated out — ask the user): `update_comfyui`, `switch_comfyui_version`.

**Generation / execution**
- `validate_workflow(path)` — check graph vs live server (`valid`, `error_count`,
  `spends_credits`). Run BEFORE `run_workflow`.
- `run_workflow(path, wait=True/False, timeout_seconds=110, confirm_spend=False)` →
  `prompt_id` (+ outputs if wait). Accepts API or UI-export format.
- `job(action="status"|"error"|"wait"|"watch"|"cancel"|"queue")` — inspect/wait on a submitted job.
- `fetch_outputs(prompt_id, out_dir)` — download a job's outputs to `out_dir`.
- `upload_file` — stage inputs (img2img/inpaint) into the server's `input/`.

**Deps / models**
- `install_node` — install a custom node pack (confirm with user first).
- `download_model` — download a model file into the install (confirm with user first);
  returns a `download_id`.
- `download(action, download_id)` — TRACK a transfer started by `download_model`
  (status / wait / cancel). It does NOT fetch job outputs — that is `fetch_outputs`.
- `search_models` — list/search model files available to the local install.
- `nodes` / `node_dependencies` / `workflow_deps` — live node introspection, a pack's
  Python deps, and a workflow's node-class → pack mapping.
- `discover` — comfy-cli's self-describing command surface (runtime contract).

**Templates**
- `search_templates` — gallery templates (local + partner). `api:true` = credit spend.
- `get_template` / `fetch_template` / `run_template` — pull / write / run a template.

**Workflow authoring (frontend-format only)**
- `list_workflow_slots` / `list_workflow_notes` — parameters / markdown notes exposed.
- `set_workflow_slot` / `vary_workflow` — change a slot / fan one workflow into variants.
- **QUIRKS (verified 2026-08-23):**
  - `set_workflow_slot` CANNOT edit Note/MarkdownNote text (`workflow_slot_invalid:
    unknown node type 'MarkdownNote'`) — slots cover widget params only. To edit note
    text, edit the frontend JSON directly (update the node's `widgets_values[0]`), then
    verify via `list_workflow_notes`.
  - Pass ABSOLUTE workflow paths; bare `PIPELINE/<project>/<file>.json` fails
    `workflow_not_found`.
  - `cql_no_graph` from any tool = the ComfyUI server is NOT up (or died); a
    `object_info_stale` warning on slot tools = answers came from cache because the
    server dropped. Either way: do NOT misread as a workflow/path error — go back to
    operator loop step 1 (`launch_comfyui`). The loop assumes the server up.
  - If the MCP wrapper itself is unreachable, the same comfy-cli verbs run directly:
    `~/.local/share/comfy-mcp/bin/comfy workflow <slots|notes|set-slot|…>` (v1.16.0 venv).

**NOT EXPOSED (curated out — ask the user)**
- Partner/cloud (`partner_generate`, `list_partner_models`, `partner_model_schema`,
  `emit_partner_workflow`) and account auth (`auth_login`, `auth_status`): paid hosted
  infra and credentials are outside the agent's toolset. Credit-spending TEMPLATES remain
  reachable and follow the `confirm_spend` consent rule (SKILL.md Guardrails).

## Canonical run sequence (operator)

```
server_info                          # confirm up (launch_comfyui if down)
list_workflow_slots(<frontend.json>) # introspect typed slots + ADDRs
validate_workflow(<frontend.json>)   # valid:true, spends_credits:false
set_workflow_slot(...)               # prompt / seed / size
run_workflow(<frontend.json>, wait=True)   # -> prompt_id   (longer renders / N variations:
                                           #  script route per SKILL.md loop step 7)
fetch_outputs(prompt_id, out_dir=MEDIA/output)
  -> dedup + verify per workflow-management.md §6 (mandatory)
MEDIA:/mnt/MEDIA/AI-media/output/<file>.png
```

## Cross-reference

Durable install/wiring record: vault `system/handbook/comfyui/02-comfy-mcp-integration`.
This file is the operator's working map; the vault record is the install authority.
