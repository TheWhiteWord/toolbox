---
name: project-image-generation
description: "Build a brand/style playbook for an image series or covers."
version: 1.2.0
author: graphic
license: MIT
category: graphic
metadata:
  hermes:
    tags: [prompt, engineering, CLIP]
    related_skills: ["comfyui-core", "comfyui-image-generation", "comfyui-workflow-learning"]
---

# Project-driven image generation (brand / series playbook)

## When to use
The user wants images for a *body of work* with continuity — story covers, a
visual series, a brand identity — not one-off generations. The goal is to
**establish the pattern** so future runs (often via an inter-agent pipeline)
are repeatable without re-deciding style every time.

## Two-phase model (load-bearing)
**Phase 1 — Design (now):** explore, generate test pieces, lock style/brand
identity, model + settings, prompting approach, and the inter-agent contract.
The output is a *playbook note* (see below) that becomes the spec for automation.
**Phase 2 — Automation (later):** a trigger (e.g. a new story) launches an
inter-agent pipeline; a request lands on the generation agent; it executes
against the playbook + the generation skill and delivers.

## Knowledge routing — three tiers (load-bearing)

Every piece of project knowledge goes to exactly ONE tier. Test each fact before
writing it down:

| Tier | Home | Holds | Test: "would this…" |
|------|------|-------|---------------------|
| 1. Capability | `comfyui-image-generation` references (`krea2-generation.md`, `prompting.md`) | Model/workflow behavior reusable by any project on this rig | …any project reuse? |
| 2. Style recipe | The workflow's **MarkdownNote** node (read via `list_workflow_notes`) | Self-contained "make more like this": visual style, prompt scaffold, model reflexes, general principles (symbol-from-theme, color rule, seed-first). MUST work alone, no vault reference | …an operator reproduce the style from this note without opening the playbook? |
| 3. Intent / application | Vault `<slug>-playbook.md` (this skill's artifact) | Project-specific why/constraints/decisions: per-piece symbol map, design log, code-added-title constraint, delivery contract | …change if the project's owner/brand/context changed? |

The playbook points AT the workflow note for the recipe; the note never points
back into the vault. Full spec + registry coupling (pipeline-registry wikilink
mandate): `references/project-design-playbook.md` (now local to this skill).

## Design method
- **Start from the content, not a style.** The source is the story / corpus /
  body of work — and the artist's own identity. Never pick a look and apply it;
  let the content dictate the decisions.
- **Extract the INVARIANT, not the motifs.** Read the whole corpus first; find
  the *voice / feeling / emotional register* that transfers across pieces
  independent of plot. This invariant is the brand anchor. (Method:
  `references/voice-brief-method.md`.)
- **The voice emerges in the decisions.** Log each attempt as a decision; the
  brand shows itself in the accumulated choices. The playbook is a *log of
  decisions*, not a pre-written style sheet.
- **Do NOT generate until the voice brief is approved.** Reading + synthesis
  comes before pixels. Generating from one story locks a brand from a single
  data point.
- **Evoke the soul, don't illustrate the plot.** Covers/symbols should carry
  the work's emotional core, not depict a scene/character.

## Vault playbook pattern
- Scaffold a project folder with `obsidian_scaffold` (propose → confirm →
  execute). Typical: `work/graphic/project/<project>/<artifact>/`.
- ONE playbook note holds ONLY tier-3 content: hard constraints, the locked
  invariant/voice brief, per-piece decisions, design log (append, never
  rewrite), delivery contract. Anything that passes the tier-1/tier-2 tests
  above does NOT go here.
- The *method* lives in this skill; the *generator mechanics* live in
  `comfyui-image-generation`.

## Hard constraints to lock early
- Aspect ratio + dimensions (e.g. 1200×1800 / 2:3 for ebook covers).
- No text in image if the title is added in code.
- Delivery target (images usually leave the vault to a specific folder — define
  in the Phase-2 contract).
- Model + settings (fixed; restraint comes from concept, not settings).

## Handoff to generation
For the actual render, load `comfyui-image-generation`. The workflow is located
on the ComfyUI disk (`PIPELINE/<project>/…`, indexed in `references/pipeline-registry.md`
with its vault-playbook pointer); the MarkdownNote carries the style recipe;
the playbook tells the generator agent exactly what to produce for THIS project.

## Pitfalls
- Generating before the voice brief is approved → you lock a brand from one
  data point.
- Illustrating the plot instead of evoking the feeling → reads as generic.
- Fighting model settings to get "raw" output → usually fails; change the
  *medium/concept* instead (ink/calligraphic regimes defeat the "pleasing AI"
  look better than tweaking samplers).
- Mis-routing knowledge: style recipe duplicated into the playbook (it rots
  apart from the workflow), or project constraints leaked into skill references
  → run every fact through the three-tier table before writing it.
- Editing a workflow's MarkdownNote via `set_workflow_slot` → refused
  (`workflow_slot_invalid: unknown node type 'MarkdownNote'`); slots cover widget
  params only. Edit note text in the frontend JSON (`widgets_values[0]` of the note
  node), then verify with `list_workflow_notes`. BASE edits still need user confirm.
- Writing verbose, pedagogical reference docs → user wants execution-oriented
  notes (actionable rules + examples, no "why" justification prose).
