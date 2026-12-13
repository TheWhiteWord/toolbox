# conventions.md verification — pass 4

Scope: `references/conventions.md` against the current toolbox plugins,
obsidian-vault tools, paths, and comfy-mcp 0.10.0.

## Verified TRUE (kept)

- Output dir `/mnt/MEDIA/AI-media/output` (matches Hermes'
  `toolbox_images.workflow_run_output_dir`) + the space-free-path pitfall.
- Inline delivery standing rule; dedup rule points at workflow-management.md
  §6 (no duplication); storage tiers; DESK/VAULT lifecycle.
- All vault tools named exist in the installed `obsidian-vault` plugin:
  `obsidian_conventions`, `obsidian_graph`, `obsidian_audit`,
  `obsidian_delete`.
- `/media/theww/AI/...` paths resolve to `/mnt/AI/...` (alias confirmed by
  readlink) — and the Models/Diffusion path in the file matches
  `extra_model_paths.yaml`'s own literal `base_path`, so it stays as the
  config authority spells it.
- Frontend-format pitfall (slots/vary reject API, run accepts both) ✓.
- `seed=-1` rig fact, Pixaroma link-override pitfall, custom-nodes-run-Python
  — all kept (verified process, not implementation drift).
- The header's routing of generic ComfyUI mechanics to the preinstalled
  `comfyui` skill is exactly right — that skill also provides the render
  scripts the routing (SKILL.md step 7) depends on.

## Fixed

1. **`vision_analyze` → `vision_analyze_task`** — the stale name of the
  toolbox-vision tool (current plugin registers `vision_analyze_task`;
  enabled in the graphic profile).
2. **Confirm-gated pitfall**: partner-run clause narrowed to the reachable
  path (`confirm_spend` on an `api:true` template), matching the curation.

## Deliberately NOT touched

- DESK/VAULT path spelling (alias works; the VAULT root as referenced by
  other vault processes stays consistent).
- Vault authoring lessons — knowledge, not implementation.
