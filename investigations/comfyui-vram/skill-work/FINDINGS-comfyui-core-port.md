# comfyui-core port — pass 7

Source: `artokun/comfyui-mcp` `plugin/skills/comfyui-core` (MIT), fetched from
GitHub at the pinned SHA `f1ed048`. User decisions: own skill in the graphic
family; self-contained (its own format section — overlap with the hermes
`comfyui` skill's workflow-format.md accepted, so the executor never needs the
system-manager skill for graph knowledge).

## Ported (near-verbatim; pure ComfyUI facts)

- Workflow JSON format: node IDs as strings, class_type, inputs
  (literals vs connections), connection examples, _meta.
- API vs frontend format — reframed from their save/get-tool lessons to the
  generic principle (a layout-less save is not canvas-editable) + this rig's
  frontend-format-source-of-truth rule (pointing at the operator skill's
  topology, not restating it).
- Data types table (MODEL/CLIP/VAE/CONDITIONING/LATENT/IMAGE/MASK/
  UPSCALE_MODEL + common sources).
- Standard pipeline patterns: txt2img, img2img, upscale, inpaint.
- `references/common-nodes.md` — the full core-node catalog (28 nodes),
  verbatim + provenance header + one fix (see below).
- KSampler defaults (steps/cfg/samplers/scheduler/denoise by task and model
  family).
- Common mistakes (adapted): string connection IDs, format confusion, missing
  VAE, wrong output index → our `nodes` tool; added the note-not-a-slot
  mistake pointing at workflow-management §7.

## Excluded (their MCP, their processes — documented in the skill itself)

- Their whole tool guide: create_workflow / enqueue_workflow / get_workflow /
  save_workflow / get_image / queue / restart-with-actions / clear_vram /
  list_local_models / search_custom_nodes / list_packs / mermaid tools.
- **Their async execution pattern** (enqueue + background monitor script +
  "never poll") — categorically out: it contradicts this rig's synchronous,
  guard-managed render model. The new skill says so explicitly so the port's
  history can't leak back as practice.
- Their "never ask the user, download models yourself" stance — replaced by
  the rig's confirm-gate: search, propose, ask. HF/CivitAI REST recipes kept
  (token-gated), with our tool mapping (search_models / download_model /
  download(action="wait")).
- Seed auto-randomization (their enqueue behavior) — replaced in both files
  by this rig's rule: concrete seed required, `-1` rejected.

## Adaptations for this rig

- KSampler seed row + common-nodes.md KSampler note: concrete int required.
- Model sourcing confirm-gated; tool names mapped to the curated toolset.
- Krea 2 Turbo's cfg 1.0 cross-referenced to its model reference.
- Frontmatter provenance: author credits the source (MIT).

## Wiring into the family

- Operator skill SKILL.md: routing line (graph knowledge = `comfyui-core`,
  load when building/reading graphs) + a "when to read which" row for
  reading/hand-editing graph JSON.
- skill-maintenance.md: new lesson home — generic graph/format lessons go to
  `comfyui-core`, kept tool-free.

## Vault sync (later, user-side)

`skill-work/comfyui-core/` needs a vault home + profile sync like its
siblings; INDEX.md generation is the vault process's business.
