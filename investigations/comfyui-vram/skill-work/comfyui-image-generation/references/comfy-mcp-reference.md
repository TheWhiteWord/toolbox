# comfy-mcp tool map (this rig, verified 2026-08-21)

comfy-mcp is the **operator control plane** for this profile. All tools are prefixed
`mcp__comfy_mcp__`. The install is a thin wrapper over `comfy-cli` (v1.16.0) talking
to the existing ComfyUI on `127.0.0.1:8188` (Pixaroma Easy-Install portable). It does
NOT spawn a second ComfyUI.

## Proven behaviors (empirical — do not re-derive blindly)

- **Server lifecycle** (`launch_comfyui` / `stop_comfyui` / `restart_comfyui`): inline-safe
  launch, `extra_args` flag passing, `--fast-disk` auto-inject, `port_in_use` guard, and
  comfy-cli ownership of stop/restart — full detail in SKILL.md operator loop step 1 +
  Guardrails. (Empirically verified; don't re-derive.)
- **`fetch_outputs` does NOT dedup** the server-side `SaveImage` duplicate, and does NO
  non-blank verification. The operator's post-fetch step (del dup + PIL check) is
  mandatory — see SKILL.md loop step 9 + `workflow-management.md` §6.
- **`list_workflow_slots` / `set_workflow_slot` / `vary_workflow`** require **frontend
  format** (`nodes[]`/`links[]`). They fail on the runnable **API-format** graph. Agent
  variation = inject prompt/seed into the API JSON directly.
- **`run_workflow(wait=True)`** blocks until done (default 110s). Long runs:
  `wait=False` → `prompt_id` → `job(action="wait")`.
- **Partner/credit templates** (`api:true` in `search_templates`) spend Comfy Cloud
  credits; `run_workflow` fails closed without `confirm_spend=true`.

## Diagnostic: prove a launched server SURVIVES vs. a call that merely times out

When a launch/long-call appears to "fail" only because it hit the 120s MCP timeout, do
NOT conclude the server is dead. A blocking agent turn can time out while the detached
server keeps running. Use an INDEPENDENT background poller so the verdict doesn't depend
on the call returning:

1. Start a background terminal (`background=true`) running a loop that probes
   `http://127.0.0.1:8188/system_stats` every ~5s and logs `UP`/`DOWN` + timestamp to a
   file (NOT stdout you'd have to wait on).
2. Fire the suspect call. Let it time out — ignore the timeout as a verdict.
3. Read the poller log: a continuous run of `UP` samples after the call proves the server
   persists independently. `pgrep` the `main.py` PID + `system_stats.argv` confirms the
   flags applied.
4. Re-probe later (e.g. +20s, +3min) to catch a delayed death — a one-shot `curl` right
   after the call can miss a server that dies a minute later.

This method distinguished "mcp `launch_comfyui` blocks the turn WHEN CALLED INLINE"
(verdict: must be background-fired) from "the server is actually up and stable" — the
latter is what an independent poller revealed, correcting an earlier false-negative read.

## Mandatory post-fetch dedup

`fetch_outputs` leaves the `SaveImage` duplicate in `ComfyUI/output/`. Full
procedure (snapshot-before-run recipe + PIL verify): `workflow-management.md` §6
— the single home for this procedure; not repeated here.

## Tool map (operator-relevant)

**Server / lifecycle**
- `server_info` — confirm ComfyUI up; call FIRST. Returns running/url/hardware/versions/packs.
- `system_stats` — live VRAM per device, RAM, and `argv` (proves which flags applied).
- `free_memory` — unload models / free GPU memory.
- `launch_comfyui` / `stop_comfyui` / `restart_comfyui` — lifecycle tools (behavior: see SKILL.md).
- `update_comfyui` — on-demand update (core/nodes/cli). Easy-Install scripts stay primary.
  Never `switch_comfyui_version` (outside Easy-Install control).

**Generation / execution**
- `validate_workflow(path)` — check graph vs live server (`valid`, `error_count`,
  `spends_credits`). Run BEFORE `run_workflow`.
- `run_workflow(path, wait=True/False, timeout_seconds=110, confirm_spend=False)` →
  `prompt_id` (+ outputs if wait). Accepts API or UI-export format.
- `job(action="status"|"wait"|"watch"|"cancel"|"queue")` — inspect/wait on a submitted job.
- `fetch_outputs(prompt_id, out_dir)` — download outputs to `out_dir`.
- `upload_file` — stage inputs (img2img/inpaint) into the server's `input/`.
- `download` — fetch by prompt_id (also works for a configured remote).

**Introspection (live install, custom nodes included)**
- `nodes` — live `object_info` for a node class (search/filter/graph-walk).
- `node_dependencies` — a pack's Python deps vs installed venv (read-only).
- `workflow_deps` — map a workflow's node classes to the packs that provide them.
- `search_models` — list/search model files available to the local install.
- `discover` — comfy-cli's self-describing command surface (runtime contract).

**Templates**
- `search_templates` — 588 templates (local + partner). `api:true` = credit spend.
- `get_template` / `fetch_template` / `run_template` — pull / write / run a template.
- `emit_partner_workflow` — write a LOCAL workflow driving a partner node (no spend);
  chain → `run_workflow` → `fetch_outputs`.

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

**Partner / cloud (credit spend — opt-in only)**
- `list_partner_models` / `partner_model_schema` / `partner_generate` — hosted models;
  spend credits. `auth_login` / `auth_status` — Comfy Cloud credentials (read-only).

## Canonical run sequence (operator)

```
server_info                          # confirm up (launch_comfyui if down)
list_workflow_slots(<frontend.json>) # introspect typed slots + ADDRs
validate_workflow(<frontend.json>)   # valid:true, spends_credits:false
set_workflow_slot(...)               # prompt / seed / size
run_workflow(<frontend.json>, wait=True)   # -> prompt_id
fetch_outputs(prompt_id, out_dir=MEDIA/output)
  -> dedup + verify per workflow-management.md §6 (mandatory)
MEDIA:/mnt/MEDIA/AI-media/output/<file>.png
```

## Cross-reference

Durable install/wiring record: vault `system/handbook/comfyui/02-comfy-mcp-integration`.
This file is the operator's working map; the vault record is the install authority.
