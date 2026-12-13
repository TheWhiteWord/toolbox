# workflow-management.md verification — pass 3

Scope: `references/workflow-management.md` against comfy-mcp 0.10.0, the
toolbox-utils guard, and SKILL.md v3.2.0.

## Verified TRUE (kept)

- §1 locate: disk tree authoritative, `search_models`/`nodes`/`search_templates`
  usage (gallery includes partner templates; running an `api:true` one is
  what costs credits — the listing itself is free).
- §2 introspect contracts: slot/notes shapes, frontend-format rejections,
  note trust boundary (matches SKILL.md Trust rule, no duplication).
- §3: `seed=-1` rejected on this rig (rig-specific empirical fact — kept;
  contradicts upstream "seed -1 = random" convention, worth knowing the
  hermes skill's `run_workflow.py`/`run_batch.py` inject concrete seeds
  themselves, which is why the script route does not hit this).
- §4: Pixaroma link-override quirk (their verified pitfall, correctly
  pointing at conventions.md).
- §6 dedup + verify: the single home of the procedure — untouched.
- §7 authoring incl. the note-edit workaround (verified quirk, consistent
  with the tool map).

## Fixed

1. **Naming**: `mcp__comfy_mcp__*` prefix removed (third occurrence of the
   Claude-Code spelling).
2. **§5 Run**: "If `wait=False`, follow with `job(...)`" — removed: the
   guard rewrites `wait=False` → `wait=True` on a local brain; the routing
   (short vs script vs batch) now points to SKILL.md loop step 7 as the
   single home instead of restating it; `job(action="wait")` kept as the
   tool-timeout recovery, with the action/prompt_id/timeout arg names made
   explicit (the old text had `job(prompt_id, wait=True)` — not the real
   signature: it's `job(action="wait", prompt_id, timeout_seconds)`).
3. **§8 confirm-gated**: "any partner run" clause replaced — partner tools
   are curated out; a credit spend is only reachable through setting
   `confirm_spend` on an `api:true` template.

## Deliberately NOT touched

- The dedup procedure, trust boundary wording, Pixaroma quirk, note-edit
  workaround — verified process/knowledge, not implementation drift.
- Topology/promotion details — knowledge organization, later passes.
