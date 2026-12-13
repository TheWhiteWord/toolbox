# Skill maintenance — how this skill edits itself

The self-improvement constitution of `comfyui-image-generation`. Read before
editing SKILL.md or any reference, and whenever a session hits a failure or
correction that produced a lesson.

## No duplication across SKILL.md ↔ references/

- **SKILL.md is the single source of truth** for shared operator behavior (lifecycle,
  topology, guardrails, the operator loop). When the launch shim or a behavior changes,
  ONE edit to SKILL.md must be enough — references must NOT restate it.
- Reference files either **point** to SKILL.md (e.g. "see operator loop step 1 + Guardrails")
  or carry **reference-unique** detail (empirical transcripts, per-tool schema quirks).
  A fact duplicated in both drifts on the next change — keep each fact in exactly one place.
- Don't dress a normalized behavior as a "pitfall" in a reference file; if it's normal
  operating procedure, it belongs in the loop/guardrails, not the pitfalls list.

## Where a lesson goes (exactly one home)

- **General pitfalls** → `conventions.md`, next to the rule they qualify
  (+ its General pitfalls section).
- **Workflow-specific quirks** → THAT workflow's MarkdownNote node (read via
  `list_workflow_notes`) — never in this skill. Only GENERALIZE a workflow-specific
  pitfall upward if it would recur on other graphs.
- **Model-behavior pitfalls** → the model's reference under `references/models/`.
- **Tool schema quirks / empirical behaviors** → `comfy-mcp-reference.md`.
- **Project-method lessons** → the `project-image-generation` skill (its own
  maintenance rules apply there).
- **Generic graph/format knowledge lessons** → the `comfyui-core` skill (node
  catalog, pipeline patterns, KSampler defaults) — keep them tool-free.

Write the lesson in its home immediately, and remove any stale statement it
invalidates — a lesson filed in two places rots in one of them.

## Don't document states the procedure makes unreachable

If the loop already guarantees a condition (e.g. server up before operating), do NOT
write per-tool maps of how each tool behaves when that condition fails — that
implicitly endorses working inside the broken state. Record at most a diagnostic
line: error signature → "condition lost, return to loop step N".

## Adding a new model reference

One file per model under `references/models/` (e.g. `krea2-generation.md`):
prerequisites with verified-present dates, load chain, working recipe, prompt
behavior, model-behavior pitfalls. Pointers to it: SKILL.md's Model knowledge
table. Prompt craft stays model-agnostic (`prompting.md`).
