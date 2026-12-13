# Pipeline registry (slim index)

Project-specific pipelines under `.../ComfyUI/user/default/workflows/PIPELINE/`.
Each entry: name → location + one-line description + wikilink to its
project-application `<slug>-playbook.md`. The self-contained style recipe lives on
the workflow's MarkdownNote (read via `list_workflow_notes`), NOT here. This file is
just a findable index coupling the workflow to its project playbook.

> Format: `**<pipeline-name>** — PIPELINE/<pipeline-name>/<file>.json — <what it does> — vault: [[<slug>-playbook]]`

---

**short-stories-covers** — PIPELINE/short-stories-covers/cover_v1.json — TWW short-story covers: single ink-symbol Krea 2 Turbo, 1200×1800, AI-only. — vault: [[short-story-cover-playbook]]

---

_No other pipelines promoted yet; add an entry when a new project pipeline is promoted to PIPELINE/.

---

## How to add

When you promote a WORKSPACE experiment to `PIPELINE/<name>/`, append:
`**<name>** — PIPELINE/<name>/<file>.json — <short description> — vault: [[<slug>-playbook]]`
Keep the description to one line; details belong in the workflow's notes and the linked playbook.
