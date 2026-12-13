# Project-driven generative design (playbook method)

Use when a project needs repeated, branded generative output (e.g. TWW short-story
covers). Two phases; the vault playbook note is the artifact of the design phase and
the spec for automation.

## Phase 1 — DESIGN (do this before any generation at scale)
1. Scaffold the project folder via `obsidian_scaffold` (propose → confirm → execute).
   e.g. `work/graphic/project/<name>/<sub>/`.
2. Create ONE playbook note, named `<slug>-playbook.md` (e.g.
   `short-story-cover-playbook.md`), under the project folder
   `work/graphic/project/<name>/<sub>/`. Frontmatter per the folder schema
   (type: playbook, plus kind/status/tags/created). It is the living log —
   append attempts, never rewrite. This note is the **intent / project-application
   tier** (see three-tier split below): project-specific brand/constraints/decisions,
   per-story map, design log, delivery — NOT the reusable style recipe. The
   self-contained style recipe lives on the workflow's MarkdownNote (see step 2 of the
   authoring protocol).
3. Lock HARD CONSTRAINTS first: aspect ratio, text-or-not, output/delivery target,
   model. Record them in the note.
4. READ ALL source material BEFORE generating. Extract the INVARIANT — the voice /
   feeling / themes independent of content. Do NOT illustrate plots.
5. Propose a voice/feeling brief; get human approval; log it as the locked anchor.
6. Each generation attempt: story → concept → prompt (via `prompting.md` 7-dim) →
   params → verdict vs brand → decision. Log it. Iterate until the voice shows.

## Phase 2 — AUTOMATION
- Define the inter-agent contract: what upstream delivers, what you deliver, where it
  lands (delivery target). Record in the note.
- On a request, execute against the note + `comfyui-image-generation` skill.

## Principles (TWW cover case confirmed these)
- Voice emerges in the decisions; start from the story; evoke the soul, not the plot.
- Restraint through CONCEPT + composition, not by fighting model settings.
- Keep model-agnostic craft (`prompting.md`) separate from model-specific config
  (`krea2-generation.md`); keep the playbook's brand rules project-specific.

## Playbook standard — three-tier split

Every generative project separates knowledge into three tiers so it stays
findable and doesn't rot in the wrong place. The tier definitions, homes and
tests are the load-bearing table in this skill's SKILL.md ("Knowledge
routing — three tiers") — the single home; not restated here.

Rationale: a style can be reused outside the project (e.g. ink images not for a
cover); the project note should not be the only home for the style. The
workflow MarkdownNote is the portable recipe; this playbook is the
project-specific application + the full context chain (note -> playbook ->
skill) for coherent project output.

**Naming mandate:** the intent-tier note is always `<slug>-playbook.md` in the
project folder. **Registry coupling:** every entry in
`references/pipeline-registry.md` MUST include a wikilink to its
`<slug>-playbook.md` (e.g. `vault: [[short-story-cover-playbook]]`). The registry
is the findable index; the playbook is the spec.

## Hard-constraint template (TWW covers — adapt per project)
- 1200×1800 (2:3), Krea 2 Turbo, `--width 1200 --height 1800`.
- NO text in covers (title added in code).
- Delivery target TBD (images leave the vault to a handoff folder).
- Working path for "raw/unsettling not pleasing": small true subject in vast negative
  space; the concept's quiet/mortality denies Krea-2's "pleasing" default room to inflate.
