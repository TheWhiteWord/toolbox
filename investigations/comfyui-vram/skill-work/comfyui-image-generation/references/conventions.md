# Image-generation conventions + pitfalls (cross-pipeline)

Applies to **every** image-gen pipeline on this machine, independent of model.
Model-specific behavior lives in per-model reference files (e.g.
`references/models/krea2-generation.md`). Read before you save, organize, or display anything.

> Pitfalls live here, next to the rule/convention they qualify, plus one general
> section at the end. A pitfall specific to ONE workflow belongs in that
> workflow's MarkdownNote (`list_workflow_notes`), not here. Generic ComfyUI
> mechanics (REST/WS API, API-format JSON): the preinstalled `comfyui` skill —
> load it; do not duplicate here.

## Output location

- **Single authoritative copy:** `/mnt/MEDIA/AI-media/output` (space-free).
- ComfyUI's own `output/` dir is NOT a destination; never mix generations with
  unrelated output there.
- **PITFALL:** markdown `MEDIA:`/`![]()` links tokenize on whitespace — a path
  with spaces silently breaks inline delivery and the user sees nothing. The
  output dir is space-free so files link directly from it; no staging copy. If a
  future output dir reintroduces a space, copy to a space-free location first.

## Inline delivery

Standing rule (user correction 2026-08-17): after producing an image, embed it:

```
MEDIA:/absolute/path/to/file.png
```

Prefer this over prose description — for creative work the inline view is the
real sign-off gate. `vision_analyze_task` is your own QA, not a substitute for
showing the user.

## SaveImage server-duplicate (standing rule)

Keep a `SaveImage` node as graph terminator (API rejects graphs with no terminal
node → `prompt_no_outputs` HTTP 400). After `fetch_outputs`: delete the
server-side duplicate in `ComfyUI/output/`, then PIL non-blank verify. The full
mandatory procedure is in `references/workflow-management.md` §6 — do NOT
re-derive it here.
**PITFALL:** `fetch_outputs` does neither dedup nor verification; skipping the
post-fetch step is the #1 way blank images and disk cruft reach the user.

## Workflow storage tiers

Workflows live on disk under `.../ComfyUI/user/default/workflows/`:

1. **PIXAROMA/ — READ-ONLY reference.** Original PIXAROMA graphs. Never agent-edited.
2. **BASE/ — project-agnostic, system-tuned, VERIFIED.** Sorted by type→model:
   `BASE/IMAGE/<MODEL>/`, `BASE/VIDEO/<MODEL>/`. Preferred source for standing
   tasks. Treat as read-mostly: any BASE edit requires explicit user confirm.
3. **PIPELINE/ — project-specific, FLAT per project** (image+video+sound mix
   freely), e.g. `PIPELINE/<project>/<name>.json`. Indexed in the `project-image-generation` skill's
   `references/pipeline-registry.md`.
4. **WORKSPACE/ — sandbox.** Build from templates, big edits, new pipelines.
   Promote to BASE/PIPELINE once verified/happy. Never edit BASE/PIPELINE in place.

The agent's source of truth is the **frontend-format file on disk** (not an
API-format copy) — comfy-mcp converts UI→API internally on run.
**PITFALL:** `list_workflow_slots` / `vary_workflow` REJECT API-format;
`run_workflow` accepts both. Keep workflows in frontend format.
Operational reminders for one workflow live in THAT workflow's MarkdownNote
nodes — not here.

## Workspace lifecycle (DESK vs VAULT)

- **DESK** (`/media/theww/AI/TWW/DESK/`) = scratch: run logs, prompt experiments,
  drafts. No frontmatter. Files here are NOT finished.
- **VAULT** (`/media/theww/AI/TWW/VAULT`) = canonical store. Stabilized documents
  MOVE to the vault (with frontmatter); desk holds nothing finished.
- Workflows are an exception: they stay on the ComfyUI disk (tiers above) and are
  managed/distributed from there alone — never copied into the vault or skills.

## Vault authoring (reminder)

Any vault write in this profile's domain → load the `obsidian-vault` skill first
and use ONLY the `obsidian_*` tools (`obsidian_context` + `obsidian_conventions`
before writing). Raw `write_file`/`mv`/`rm` on vault paths bypass registration,
INDEX regeneration, and audit — silent drift. Lessons learned operating the
vault in this domain:

- Verify through the obsidian layer, not the filesystem: `obsidian_graph(dangling=true)`
  after writes; confirm registration via `obsidian_context`/`obsidian_audit`. A file
  may be physically present yet de-registered (or vice versa) — don't trust `find`.
- Wikilinks resolve from the note's own folder; deep nesting needs matching `../`
  depth (e.g. `image/krea2/` → root `system/` = 4 ups).
- Deleting notes is per-note (`obsidian_delete`, no folder-delete); residual
  non-note files need `rm` WITH explicit user approval, after cross-checking any
  backup for knowledge loss.

## General pitfalls (any workflow)

- **Confirm-gated actions — always ask first:** `install_node`, `download_model`,
  setting `confirm_spend` on an `api:true` credit template, any BASE edit. Never
  silent-install or spend credits. (Partner tools are curated out of the toolset;
  a credit spend is only reachable through a template's `confirm_spend`.)
- **Model/encoder names are exact** (incl. extension) and resolve under
  `/media/theww/AI/Models/Diffusion/` via `extra_model_paths.yaml`.
- **Custom nodes run Python** — only run workflows you've inspected.
- **`seed=-1` is rejected on this rig** (comfy-cli catalog min 0) at validation AND
  run time — `-1` is NOT a working "random seed" despite ComfyUI convention. Bake a
  concrete default (e.g. `0`); vary the seed per run via `set_workflow_slot`. Note:
  `list_workflow_slots` applies `-1` without erroring (warning only) — misleading.
  Validation/run is the real verdict; never trust the slot-set "applied" echo.
- **Third-party graphs: linked inputs silently override widget slots.** Helper
  nodes (e.g. `PixaromaResolution`/`PixaromaSeed`) feed width/height/seed via LINKS
  that beat whatever `set_workflow_slot` writes — the slot-set is dead at execution.
  Before relying on widget slots on any Pixaroma/third-party graph, check whether
  such helper links exist and disconnect them first. (Concrete instances of this fix
  belong in that workflow's MarkdownNote.)
