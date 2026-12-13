# comfy-mcp-reference.md verification — pass 2

Scope: `references/comfy-mcp-reference.md` against comfy-mcp 0.10.0 source,
the toolbox-utils v0.6.0 curation/guard, and SKILL.md v3.2.0.

## Verified TRUE (kept)

- Lifecycle summary points to SKILL.md (discipline held — no duplication).
- `fetch_outputs` no-dedup + no-verify; post-fetch procedure lives in
  `workflow-management.md` §6.
- Frontend-format requirement for slots/set/vary; `run_workflow` accepts
  both formats; `run_workflow` default timeout 110 s.
- Credit templates: `api:true` spends; `confirm_spend` fails closed.
- Authoring quirks (verified 2026-08-23, unchanged since): note text not a
  slot; absolute paths required; `cql_no_graph` = server down, don't
  misread as path error; direct comfy-cli fallback path still valid.
- Canonical run sequence shape.

## Fixed

1. **Naming**: `mcp__comfy_mcp__*` prefix removed — Hermes plain names
   (same fix as SKILL.md).
2. **Long-run recipe was wrong under the new guard**: "long runs:
   `wait=False` → prompt_id → `job(wait)`" — `wait=False` is now rewritten
   to `wait=True` by the guard on a local brain (transparently, per the
   annotation). Long renders take the script route (SKILL.md loop step 7);
   `job(wait)` polling remains the recovery for a tool-timeout on a
   short-ish render (the job keeps running server-side).
3. **Variation advice was an old workaround**: "inject prompt/seed into
   the API JSON directly" replaced by the real surfaces — `vary_workflow`
   (frontend) and the batch script route.
4. **`download` misdescribed**: it is a transfer TRACKER for
   `download_model` (status/wait/cancel), not "fetch by prompt_id" — that
   is `fetch_outputs`. Corrected; also removed the stale "also works for a
   configured remote" claim.
5. **Tool map now mirrors the curated toolset**: `update_comfyui` /
   `switch_comfyui_version` and the whole partner/cloud + auth group moved
   to explicit "NOT EXPOSED — ask the user" entries instead of being
   documented as usable; `emit_partner_workflow` removed from Templates.
6. **Missing entries added**: `get_logs` (error recovery, pairs with
   `job(action="error")` — added the "error" action to the job entry too),
   `install_node`, `download_model` (with confirm-first pointers — they were
   in SKILL.md guardrails but absent from the map).
7. **Diagnostic section de-historicized**: the launch-blocking narrative
   was pre-shim history (the shim makes `launch_comfyui` inline-safe);
   the independent-poller technique survives, generalized to long render/
   poll calls hitting the 120 s MCP cap.
8. Dropped the stale "588 templates" count (rots); the `api:true` semantics
   stay.

## Deliberately NOT touched

- The vault cross-reference (install authority) — out of scope this pass.
- Dedup procedure pointer — its home is `workflow-management.md` (next).
