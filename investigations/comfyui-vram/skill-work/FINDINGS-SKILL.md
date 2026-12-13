# SKILL.md verification — pass 1 (v3.1.0 → v3.2.0)

Scope: SKILL.md only, against the new implementation (toolbox-utils v0.6.0
guard + curation, Hermes wiring, comfy-mcp 0.10.0, hermes comfyui skill
scripts). Reference files untouched this pass.

## Verified TRUE against the installed stack (kept as-is)

- `launch_comfyui` inline-safe ~8 s, pid recorded, `port_in_use` refusal —
  the durable `comfy-shim` (in the comfy-mcp venv, survives pip upgrades)
  fixes comfy-cli's broken launch handshake on this host.
- `--fast-disk` injected by the shim (and the manual launcher); `extra_args`
  pass through to `main.py` — "don't pass it" is correct.
- Network-exposing flags (`--listen` non-loopback, `--enable-cors-header`)
  raise an MCP elicitation — confirm-first is correct.
- `list_workflow_slots` / `vary_workflow` require frontend format;
  `run_workflow` accepts both; `validate_workflow` converts UI exports.
- `stop_comfyui`/`restart_comfyui` track only the server comfy-cli launched.
- `job(action="wait")` semantics; output path `/mnt/MEDIA/AI-media/output`
  matches Hermes' `toolbox_images.workflow_run_output_dir`.
- The dedup + non-blank verify step (loop step 9): a storage/verification
  convention, not an implementation artifact — kept (its home is
  `workflow-management.md`, verified on the next pass).

## Fixed (implementation drift)

1. **Tool naming**: `mcp__comfy_mcp__*` is Claude-Code spelling. Hermes
   exposes the `comfy-mcp` toolset with plain names.
2. **Install path**: documented `/media/theww/AI/...` → canonical
   `/mnt/AI/ComfyUI-Easy-Install` (same tree; Hermes' VIRTUAL_ENV uses it).
3. **Missing: the VRAM guard.** Step 2's "confirm VRAM headroom before a
   heavy run" gate is obsolete — the guard makes room before every render.
   Headroom is now a diagnostic, not a gate. Added the guard protocol to the
   Environment (briefing + result annotation + "never plan work while it
   renders").
4. **Missing: the render routing (120 s MCP cap).** Step 7 RUN now routes:
   fits ~110 s → `run_workflow wait=True` (+ `job(wait)` polling after a
   tool-timeout, the job keeps running server-side); longer/video → the
   hermes skill's `run_workflow.py --timeout` via terminal; N variations →
   `run_batch.py` in one call (guard wraps the whole batch).
5. **Guardrails — hidden tools**: "Never switch_comfyui_version" and the
   partner/credit confirm clause referenced tools that are no longer in the
   toolset. Restated: version maintenance → ask the user; credit runs → the
   `confirm_spend` consent rule (templates only; partner tools are gone).
6. **`free_memory` policy added** (D6 revision): cloud brain → your tool;
   local brain → guard already freed, harmless but never needed.
7. Environment now states the curated toolset (toolbox-utils) so the agent
   knows paid/auth/maintenance tools simply don't exist — no need to
   warn about them.

## Deliberately NOT touched this pass

- Workflow topology, authoring/promotion protocol, vault boundary,
  documentation discipline — knowledge organization, per user instruction.
- `references/*` and `INDEX.md` — next passes.
