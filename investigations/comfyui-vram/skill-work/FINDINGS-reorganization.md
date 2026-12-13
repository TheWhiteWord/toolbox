# Skill reorganization — pass 6 (structure, agreed with the user)

User decisions: project files move to the project skill; slim SKILL.md with
all moves EXCEPT the vault boundary (stays in SKILL.md as a visible safety
line); create `references/models/` now.

## What moved where

**→ project-image-generation (v1.2.0)** — the project method's own home:
- `references/project-design-playbook.md` (from comfyui-image-generation) —
  its restated three-tier table replaced by a pointer at that skill's
  SKILL.md (the single home), keeping the unique rationale + naming/registry
  mandates.
- `references/pipeline-registry.md` (from comfyui-image-generation).
- Its SKILL.md cross-skill pointer fixed to the now-local reference.

**→ comfyui-image-generation (v3.3.0)**:
- `references/models/krea2-generation.md` — the per-model folder created
  ahead of the H3/Wan references the topology already implies.
- `references/skill-maintenance.md` — NEW: the documentation-discipline
  constitution (no-duplication rules, lesson-routing table, pitfall
  placement, add-a-model recipe), moved out of SKILL.md; SKILL.md keeps a
  one-line pointer under "Self-improvement".
- Authoring & promotion protocol merged into `workflow-management.md` §7
  (MarkdownNote recipe requirement, per-workflow-facts rule, promotion +
  registry coupling). SKILL.md keeps a routing line only.
- Loop step 9 compressed to the two rules + pointer (procedure home:
  workflow-management.md §6).
- SKILL.md sections now: Environment, operator loop, topology, Guardrails,
  Vault boundary (kept per user), Self-improvement pointer, references map,
  when-to-read — all of it true for every comfyui session.

## Pointer sweep (all cross-references updated)

conventions.md (models/ path, registry location), prompting.md (model
reference path), workflow-management.md §7 (registry + playbook now in the
project skill), project-image-generation SKILL.md (local references path),
project-design-playbook.md (local registry path).

## Boundaries after this pass

comfyui-image-generation = the operator plane (loop, tools, guardrails,
conventions, craft, model knowledge, its own upkeep). Project method = the
project-image-generation skill (self-contained: SKILL.md routing table +
playbook spec + registry). Mark/letterform and workflow-learning skills
unaffected — they point at the operator plane, which kept its name, SKILL.md
and reference filenames (only krea2-generation.md gained the models/ path —
their bare-name mentions still resolve via the reference map).

## Not done here (vault sync, later)

- The vault originals (VAULT/system/skills/…) still hold the pre-pass layout;
  syncing the reorganized skills back to vault + profile copies (and INDEX
  regeneration) is the user's vault-side step.
- INDEX.md files (vault-only) untouched by design.
