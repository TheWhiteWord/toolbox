#!/usr/bin/env python3
"""Generic data-driven stage runner for gated, stage-isolated agent skills.

Reads stage definitions, harness conventions, progressive section locks, and
optional human pause gates from `skill.json` (or `skill.yaml` when PyYAML is
available). Zero external dependencies required for JSON manifests.

Usage:
  python3 scripts/stage.py start <run-name> [brief-file | "brief text"] [--runs-root DIR]
  python3 scripts/stage.py <stage> <run-name> [--runs-root DIR]
  python3 scripts/stage.py check <stage> <run-name> [--runs-root DIR]
  python3 scripts/stage.py approve <stage> <run-name> [--note TEXT] [--runs-root DIR]
  python3 scripts/stage.py status <run-name> [--runs-root DIR]

Runs root resolution order:
  1. --runs-root DIR CLI argument
  2. Environment variable named in manifest `harness.runs_root_env`
  3. Manifest `harness.default_runs_root` (resolved relative to cwd)

Exit codes:
  0  ok (including [GATE] and [PAUSE] prompts that require agent/human action)
  1  hard isolation or verification failure (missing input, unticked check, etc.)
  2  invalid usage or malformed manifest
"""
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent


def load_manifest(skill_root: Path = SKILL_ROOT) -> Dict[str, Any]:
    """Load `skill.yaml` (if present and PyYAML installed) or `skill.json`."""
    yaml_path = skill_root / "skill.yaml"
    json_path = skill_root / "skill.json"

    if yaml_path.exists():
        try:
            import yaml  # type: ignore
            data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except ImportError:
            if not json_path.exists():
                raise RuntimeError(
                    "Found skill.yaml but PyYAML is not installed. "
                    "Provide skill.json for zero-dependency execution."
                )

    if not json_path.exists():
        raise FileNotFoundError(
            f"No manifest found at {json_path} (or {yaml_path})."
        )
    data = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Manifest root must be a JSON object.")
    return data


def _extract_flag(args: List[str], flag: str) -> Tuple[Optional[str], List[str]]:
    """Pop `--flag value` from argv list."""
    out: List[str] = []
    value: Optional[str] = None
    i = 0
    while i < len(args):
        if args[i] == flag:
            if i + 1 >= len(args):
                raise ValueError(f"Flag {flag} requires a value.")
            value = args[i + 1]
            i += 2
        elif args[i].startswith(flag + "="):
            value = args[i].split("=", 1)[1]
            i += 1
        else:
            out.append(args[i])
            i += 1
    return value, out


def resolve_runs_root(manifest: Dict[str, Any], cli_override: Optional[str]) -> Path:
    """Resolve runs root from CLI flag, env var, or manifest default."""
    if cli_override:
        return Path(cli_override).expanduser().resolve()
    harness = manifest.get("harness", {})
    env_name = harness.get("runs_root_env", "")
    if env_name and os.environ.get(env_name):
        return Path(os.environ[env_name]).expanduser().resolve()
    default_root = harness.get("default_runs_root", "./DESK")
    return Path(default_root).expanduser().resolve()


def resolve_run_dir(manifest: Dict[str, Any], run_name: str, cli_override: Optional[str]) -> Path:
    if not run_name or "/" in run_name or "\\" in run_name or run_name in (".", ".."):
        raise ValueError(f"Invalid run name {run_name!r}. Use a single slug without slashes.")
    return (resolve_runs_root(manifest, cli_override) / run_name).resolve()


def stage_map(manifest: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
    return {int(s["id"]): s for s in manifest.get("stages", [])}


def _conventions(manifest: Dict[str, Any]) -> Dict[str, Any]:
    return manifest.get("conventions", {})


def checklist_instance_path(manifest: Dict[str, Any], run_dir: Path, stage_id: int) -> Path:
    pattern = _conventions(manifest).get("checklist_pattern", "gate-checklist-{stage}.md")
    return run_dir / pattern.format(stage=stage_id)


def approval_marker_path(manifest: Dict[str, Any], run_dir: Path, stage_id: int) -> Path:
    pattern = _conventions(manifest).get("approval_file_pattern", "approval-stage-{stage}.md")
    return run_dir / pattern.format(stage=stage_id)


def present(title: str, path: Path) -> None:
    print(f"\n{'=' * 70}\n## {title}\n{path.name}\n{'=' * 70}")
    try:
        print(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"[MISSING] {path} does not exist.")


def format_loader_call(manifest: Dict[str, Any], ref: str) -> str:
    harness = manifest.get("harness", {})
    skill_name = harness.get("skill_name") or manifest.get("skill", {}).get("name", "skill")
    syntax = harness.get("ref_loader_syntax")
    tool = harness.get("ref_loader_tool", "skill_view")
    if syntax:
        return syntax.format(skill_name=skill_name, ref=ref, tool=tool)
    return f"{tool}(name='{skill_name}', file_path='{ref}')"


def present_ref_list(manifest: Dict[str, Any], refs: List[str], skill_root: Path) -> None:
    """List references WITHOUT dumping inline content to preserve the information diet."""
    harness = manifest.get("harness", {})
    tool = harness.get("ref_loader_tool", "skill_view")
    allow_cli = bool(harness.get("allow_cli_fallback", True))

    print(f"\n{'=' * 70}\n## REFERENCES TO LOAD — via {tool}\n{'=' * 70}")
    for ref in refs:
        p = skill_root / ref
        if p.exists():
            heading = next(
                (line.lstrip("# ").strip() for line in p.read_text(encoding="utf-8").splitlines() if line.startswith("# ")),
                "no heading",
            )
            print(f"- `{ref}` — {heading}")
            print(f"  Load with: {format_loader_call(manifest, ref)}")
            if allow_cli:
                print(f"  CLI fallback: read `{p}` directly only if `{tool}` is unavailable")
        else:
            print(f"- `{ref}` — [MISSING FILE]")
    print(
        "\nDo not work this stage from the titles above. Load each reference when its move "
        "needs it. A checklist item that says 'Deps read' may only be ticked after the "
        "reference file has actually been read."
    )


def generate_task_list(manifest: Dict[str, Any], run_name: str) -> str:
    """Generate task-list.md from a template (with placeholder substitution) or manifest."""
    tpl_path = SKILL_ROOT / "templates" / "task-list.md"
    stages = sorted(manifest.get("stages", []), key=lambda s: int(s["id"]))
    if tpl_path.exists():
        content = tpl_path.read_text(encoding="utf-8")
        return content.replace("{{run_name}}", run_name).replace(
            "{{skill_name}}", manifest.get("skill", {}).get("name", "skill")
        )
    lines = [
        f"# Task List — {run_name}",
        "",
        f"Skill: `{manifest.get('skill', {}).get('name', 'skill')}`",
        "Control file for the run. Work the first unchecked step in order.",
        "",
    ]
    for s in stages:
        flags = []
        if s.get("lock"):
            flags.append("section-locked")
        if s.get("pause_for_approval"):
            flags.append("pause-gate")
        suffix = f" ({', '.join(flags)})" if flags else ""
        lines.append(
            f"- [ ] Stage {s['id']}: {s['name']}{suffix} — output: `{s['output']}`"
        )
    lines.append("")
    return "\n".join(lines)


def _checklist_blocks(path: Path) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
    """Split a checklist template into `### N.` sections plus VERIFY and COMPLETE."""
    lines = path.read_text(encoding="utf-8").splitlines()
    sections: List[Dict[str, Any]] = []
    verify: List[str] = []
    complete: List[str] = []
    current: Optional[Dict[str, Any]] = None
    in_verify = False
    in_complete = False

    for line in lines:
        m = re.match(r"^###\s+(\d+)\.\s+(.*)$", line)
        if m:
            current = {"num": int(m.group(1)), "title": m.group(2), "items": []}
            sections.append(current)
            in_verify = False
            in_complete = False
            continue
        if line.startswith("## VERIFY"):
            current = None
            in_verify = True
            in_complete = False
            verify.append(line)
            continue
        if line.startswith("## COMPLETE"):
            current = None
            in_verify = False
            in_complete = True
            complete.append(line)
            continue
        if current is not None:
            current["items"].append(line)
        elif in_verify:
            verify.append(line)
        elif in_complete:
            complete.append(line)
    return sections, verify, complete


def _checkbox_states(block: str) -> List[str]:
    return re.findall(r"^- \[(?: |x|X)\]", block, re.M)


def _section_ticked(inst_path: Path, num: int) -> bool:
    txt = inst_path.read_text(encoding="utf-8")
    m = re.search(rf"^###\s+{num}\.\s.*?(?=^###\s+\d+\.|^## VERIFY|^## COMPLETE|\Z)", txt, re.M | re.S)
    if not m:
        return False
    items = _checkbox_states(m.group(0))
    return bool(items) and all(x.lower() == "- [x]" for x in items)


def _all_items_ticked(inst_path: Path) -> Tuple[int, int]:
    if not inst_path.exists():
        return 0, 0
    txt = inst_path.read_text(encoding="utf-8")
    items = _checkbox_states(txt)
    ticked = sum(1 for x in items if x.lower() == "- [x]")
    return ticked, len(items)


def _section_heading_present(out_path: Path, num: int, pattern: Optional[str] = None) -> bool:
    if not out_path.exists():
        return False
    regex = (pattern or r"^##\s+{num}\.").format(num=num)
    return re.search(regex, out_path.read_text(encoding="utf-8"), re.M) is not None


def _count_completed_sections(out_path: Path, total: int, pattern: Optional[str] = None) -> int:
    n = 0
    for i in range(1, total + 1):
        if _section_heading_present(out_path, i, pattern):
            n = i
        else:
            break
    return n


def cmd_start(manifest: Dict[str, Any], run_name: str, brief_arg: str, runs_root_cli: Optional[str]) -> int:
    run_dir = resolve_run_dir(manifest, run_name, runs_root_cli)
    run_dir.mkdir(parents=True, exist_ok=True)

    conv = _conventions(manifest)
    for extra in conv.get("extra_dirs", []):
        (run_dir / extra).mkdir(parents=True, exist_ok=True)

    tl_name = conv.get("task_list_file", "task-list.md")
    tl_out = run_dir / tl_name
    if not tl_out.exists():
        tl_out.write_text(generate_task_list(manifest, run_name), encoding="utf-8")
        print(f"[OK] {tl_name} generated at {tl_out}")
    else:
        print(f"[OK] {tl_name} already present at {tl_out} (not overwritten)")

    brief_name = conv.get("brief_file", "00-brief.md")
    brief_out = run_dir / brief_name
    if not brief_out.exists():
        if brief_arg and Path(brief_arg).is_file():
            brief_out.write_bytes(Path(brief_arg).read_bytes())
            print(f"[OK] {brief_name} filed verbatim (copied from {brief_arg})")
        elif brief_arg:
            brief_out.write_text(brief_arg, encoding="utf-8")
            print(f"[OK] {brief_name} filed verbatim (from text)")
        else:
            brief = sys.stdin.read()
            if not brief.strip():
                print("[FAIL] No brief provided. Pass a file path, literal text, or stdin.")
                return 2
            brief_out.write_text(brief, encoding="utf-8")
            print(f"[OK] {brief_name} filed verbatim (from stdin)")
    else:
        print(f"[OK] {brief_name} already present at {brief_out} (not overwritten)")

    print(
        f"\nRun ready: {run_dir}\n"
        f"Enter the control loop: read `{tl_name}`, move to stage 1, "
        f"run `python3 scripts/stage.py 1 {run_name}`."
    )
    return 0


def cmd_locked_stage(
    manifest: Dict[str, Any], spec: Dict[str, Any], run_dir: Path, stage_id: int
) -> int:
    """Progressive section-by-section lock: reveal one section per call and gate write-ahead."""
    out = run_dir / spec["output"]
    chk_tpl = SKILL_ROOT / spec["checklist"]
    inst = checklist_instance_path(manifest, run_dir, stage_id)
    heading_pattern = spec.get("lock_heading_pattern")

    sections, verify, complete = _checklist_blocks(chk_tpl)
    if not sections:
        print(f"[FAIL] Locked stage {stage_id} checklist `{spec['checklist']}` has no `### N.` sections.")
        return 1
    total = len(sections)

    # First call: display templates and initialize progressive checklist with section 1 only.
    if not inst.exists():
        for tpl_rel in spec.get("templates", []):
            present("OUTPUT TEMPLATE", SKILL_ROOT / tpl_rel)
        header_lines: List[str] = []
        for line in chk_tpl.read_text(encoding="utf-8").splitlines():
            if re.match(r"^###\s+\d+\.", line):
                break
            header_lines.append(line)
        body = "\n".join(header_lines).rstrip()
        sec1 = f"### 1. {sections[0]['title']}\n" + "\n".join(sections[0]["items"])
        inst.write_text(body + "\n\n" + sec1 + "\n", encoding="utf-8")
        print(
            f"\n[OK] Progressive gate checklist recorded at {inst} — section 1 revealed; "
            f"each subsequent section unlocks only after the current one is written and ticked."
        )

    done = _count_completed_sections(out, total, heading_pattern)
    inst_txt = inst.read_text(encoding="utf-8")
    revealed = 0
    for i in range(1, total + 1):
        if f"### {i}." in inst_txt:
            revealed = i
        else:
            break

    # 1. Anti-write-ahead gate.
    for i in range(revealed + 1, total + 1):
        if _section_heading_present(out, i, heading_pattern):
            print(
                f"\n[GATE] Section {i} exists in `{spec['output']}` before its turn. "
                f"Remove future sections and work section {revealed} first: write it, tick its "
                f"items in `{inst.name}`, then re-run `stage.py {stage_id} {run_dir.name}`."
            )
            return 0

    # 2. All sections written and ticked -> append VERIFY + COMPLETE.
    if done >= total:
        unticked = [i for i in range(1, total + 1) if not _section_ticked(inst, i)]
        if unticked:
            print(
                f"\n[GATE] All {total} sections exist in `{spec['output']}` but section(s) "
                f"{unticked} are NOT fully ticked in `{inst.name}`. Tick them as you verify, "
                f"then re-run `stage.py {stage_id} {run_dir.name}`."
            )
            return 0
        updated = inst_txt
        if verify and "## VERIFY" not in updated:
            updated = updated.rstrip() + "\n\n" + "\n".join(verify) + "\n"
        if complete and "## COMPLETE" not in updated:
            updated = updated.rstrip() + "\n\n" + "\n".join(complete) + "\n"
        if updated != inst_txt:
            inst.write_text(updated, encoding="utf-8")
        print(
            f"\n[OK] All {total} sections present and ticked — VERIFY + COMPLETE appended to `{inst.name}`."
        )
        print(
            f"Complete the VERIFY checks in `{inst.name}`, then run "
            f"`python3 scripts/stage.py check {stage_id} {run_dir.name}`."
        )
        if spec.get("pause_for_approval"):
            _print_pause_notice(manifest, run_dir, stage_id, spec)
        return 0

    # 3. Require current section ticked before revealing next.
    if done >= 1 and not _section_ticked(inst, done):
        print(
            f"\n[GATE] Section {done} exists in `{spec['output']}` but its items are NOT ticked "
            f"in `{inst.name}`. Tick section {done}'s items after completing it, then re-run "
            f"`stage.py {stage_id} {run_dir.name}`."
        )
        return 0

    # 4. Reveal next section.
    nxt = done + 1
    sec = sections[nxt - 1]
    block = f"### {nxt}. {sec['title']}\n" + "\n".join(sec["items"])
    if f"### {nxt}." not in inst_txt:
        inst.write_text(inst_txt.rstrip() + "\n\n" + block + "\n", encoding="utf-8")

    print(f"\n{'=' * 70}\n## WORK ORDER — SECTION {nxt} of {total}\n{'=' * 70}")
    print(f"### {nxt}. {sec['title']}")
    for item in sec["items"]:
        print(item)
    print(
        f"\nProduce section {nxt} in `{spec['output']}` (must include heading `## {nxt}.`), "
        f"tick its items in `{inst.name}`, then re-run `stage.py {stage_id} {run_dir.name}` "
        f"for section {nxt + 1}."
    )
    if done == 0:
        print("Follow the output template for this section only; do not write future sections.")
    return 0


def _print_pause_notice(manifest: Dict[str, Any], run_dir: Path, stage_id: int, spec: Dict[str, Any]) -> None:
    marker = approval_marker_path(manifest, run_dir, stage_id)
    if marker.exists():
        print(f"\n[OK] Human approval already recorded for stage {stage_id} ({marker.name}).")
        return
    print(
        f"\n[PAUSE] Stage {stage_id} ({spec['name']}) is configured with `pause_for_approval: true`.\n"
        f"After completing and ticking `{checklist_instance_path(manifest, run_dir, stage_id).name}`, "
        f"STOP and present the output for human review. Once approved, record it with:\n"
        f"  python3 scripts/stage.py approve {stage_id} {run_dir.name}"
    )


def _check_prior_pause_gates(manifest: Dict[str, Any], run_dir: Path, target_stage: int) -> Optional[int]:
    """Block entering target_stage if any earlier stage requires approval and lacks marker."""
    for s in sorted(manifest.get("stages", []), key=lambda x: int(x["id"])):
        sid = int(s["id"])
        if sid >= target_stage:
            break
        if s.get("pause_for_approval"):
            marker = approval_marker_path(manifest, run_dir, sid)
            if not marker.exists():
                return sid
    return None


def cmd_stage(manifest: Dict[str, Any], stage_id: int, run_name: str, runs_root_cli: Optional[str]) -> int:
    stages = stage_map(manifest)
    if stage_id not in stages:
        valid = ", ".join(str(k) for k in sorted(stages))
        print(f"Unknown stage: {stage_id}. Valid stages: {valid}.")
        return 2
    spec = stages[stage_id]
    run_dir = resolve_run_dir(manifest, run_name, runs_root_cli)

    print(f"# STAGE {stage_id} — {spec['name']}")
    print(f"Skill: {manifest.get('skill', {}).get('name', 'unknown')}")
    print(f"Run dir: {run_dir}")

    # Enforce prior pause gate if configured.
    blocked_by = _check_prior_pause_gates(manifest, run_dir, stage_id)
    if blocked_by is not None:
        print(
            f"\n[FAIL] Stage {stage_id} is blocked: earlier stage {blocked_by} requires human "
            f"approval before advancing.\nApprove it with:\n"
            f"  python3 scripts/stage.py approve {blocked_by} {run_name}"
        )
        return 1

    # Stage isolation check: input artifact must exist.
    inp_rel = spec.get("input", "")
    if inp_rel:
        inp = run_dir / inp_rel
        if not inp.exists():
            print(
                f"\n[FAIL] Stage {stage_id} requires `{inp_rel}` in the run dir, "
                f"but it does not exist at:\n  {inp}\n"
                f"Do not run this stage yet — complete the previous stage first."
            )
            return 1
        print(f"\n[OK] Input present: {inp_rel}")

    if spec.get("reads_forbidden"):
        print("\n## INFORMATION DIET — DO NOT READ")
        for f in spec["reads_forbidden"]:
            print(f"- {f}")

    if spec.get("refs"):
        present_ref_list(manifest, spec["refs"], SKILL_ROOT)

    if spec.get("lock"):
        return cmd_locked_stage(manifest, spec, run_dir, stage_id)

    chk_rel = spec.get("checklist", "")
    if chk_rel:
        present("GATE CHECKLIST", SKILL_ROOT / chk_rel)
        inst = checklist_instance_path(manifest, run_dir, stage_id)
        if not inst.exists():
            inst.write_text((SKILL_ROOT / chk_rel).read_text(encoding="utf-8"), encoding="utf-8")
            print(f"\n[OK] Gate checklist recorded at {inst}")
        else:
            print(f"\n[OK] Existing gate checklist preserved at {inst}")

    for tpl_rel in spec.get("templates", []):
        present("OUTPUT TEMPLATE", SKILL_ROOT / tpl_rel)

    if spec.get("pause_for_approval"):
        _print_pause_notice(manifest, run_dir, stage_id, spec)

    return 0


def cmd_check(manifest: Dict[str, Any], stage_id: int, run_name: str, runs_root_cli: Optional[str]) -> int:
    stages = stage_map(manifest)
    if stage_id not in stages:
        print(f"Unknown stage: {stage_id}.")
        return 2
    spec = stages[stage_id]
    run_dir = resolve_run_dir(manifest, run_name, runs_root_cli)
    errors: List[str] = []

    inp_rel = spec.get("input", "")
    if inp_rel and not (run_dir / inp_rel).exists():
        errors.append(f"Missing input artifact: {inp_rel}")

    out_rel = spec.get("output", "")
    if out_rel and not (run_dir / out_rel).exists():
        errors.append(f"Missing output artifact: {out_rel}")

    inst = checklist_instance_path(manifest, run_dir, stage_id)
    if not inst.exists():
        errors.append(f"Missing recorded checklist: {inst.name}")
    else:
        ticked, total = _all_items_ticked(inst)
        if total == 0:
            errors.append(f"Checklist {inst.name} has no checkable items")
        elif ticked < total:
            errors.append(f"Checklist {inst.name} incomplete ({ticked}/{total} ticked)")
        if spec.get("lock"):
            chk_tpl = SKILL_ROOT / spec["checklist"]
            sections, _, _ = _checklist_blocks(chk_tpl)
            done = _count_completed_sections(run_dir / out_rel, len(sections), spec.get("lock_heading_pattern"))
            if done < len(sections):
                errors.append(f"Locked output incomplete ({done}/{len(sections)} sections present)")
            if "## VERIFY" not in inst.read_text(encoding="utf-8"):
                errors.append(f"Locked checklist missing VERIFY block (re-run stage.py {stage_id} {run_name})")

    if spec.get("pause_for_approval"):
        marker = approval_marker_path(manifest, run_dir, stage_id)
        if not marker.exists():
            errors.append(f"Pause gate requires human approval (`stage.py approve {stage_id} {run_name}`)")

    if errors:
        print(f"[FAIL] Stage {stage_id} ({spec['name']}) gate check failed:")
        for e in errors:
            print(f"  - {e}")
        return 1

    print(f"[OK] Stage {stage_id} ({spec['name']}) passed all gate checks.")
    return 0


def cmd_approve(
    manifest: Dict[str, Any], stage_id: int, run_name: str, note: Optional[str], runs_root_cli: Optional[str]
) -> int:
    stages = stage_map(manifest)
    if stage_id not in stages:
        print(f"Unknown stage: {stage_id}.")
        return 2
    spec = stages[stage_id]
    run_dir = resolve_run_dir(manifest, run_name, runs_root_cli)
    if not run_dir.exists():
        print(f"[FAIL] Run dir does not exist: {run_dir}")
        return 1
    marker = approval_marker_path(manifest, run_dir, stage_id)
    ts = datetime.now(timezone.utc).isoformat()
    body = [
        f"# Approval — Stage {stage_id}: {spec['name']}",
        "",
        f"Approved-At: {ts}",
        f"Note: {note or 'Approved by human reviewer.'}",
        "",
    ]
    marker.write_text("\n".join(body), encoding="utf-8")
    print(f"[OK] Approval recorded at {marker}")
    return 0


def cmd_status(manifest: Dict[str, Any], run_name: str, runs_root_cli: Optional[str]) -> int:
    run_dir = resolve_run_dir(manifest, run_name, runs_root_cli)
    if not run_dir.exists():
        print(f"[FAIL] Run dir does not exist: {run_dir}")
        return 1
    print(f"# Run Status — {run_name}")
    print(f"Skill: {manifest.get('skill', {}).get('name', 'unknown')}")
    print(f"Path:  {run_dir}")
    print("")
    for s in sorted(manifest.get("stages", []), key=lambda x: int(x["id"])):
        sid = int(s["id"])
        out_exists = (run_dir / s["output"]).exists() if s.get("output") else False
        inst = checklist_instance_path(manifest, run_dir, sid)
        ticked, total = _all_items_ticked(inst)
        flags = []
        if s.get("lock"):
            flags.append("lock")
        if s.get("pause_for_approval"):
            approved = approval_marker_path(manifest, run_dir, sid).exists()
            flags.append("approved" if approved else "pause-pending")
        flag_str = f" [{', '.join(flags)}]" if flags else ""
        chk_str = f"{ticked}/{total}" if inst.exists() else "not started"
        out_str = "present" if out_exists else "missing"
        print(f"  Stage {sid}: {s['name']} | output: {out_str} | checklist: {chk_str}{flag_str}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    try:
        runs_root_cli, raw_args = _extract_flag(raw_args, "--runs-root")
        note_cli, raw_args = _extract_flag(raw_args, "--note")
        manifest = load_manifest(SKILL_ROOT)
    except Exception as exc:
        print(f"[FAIL] {exc}")
        return 2

    if len(raw_args) < 2:
        print(__doc__)
        return 2

    cmd = raw_args[0]
    try:
        if cmd == "start":
            brief_arg = raw_args[2] if len(raw_args) >= 3 else ""
            return cmd_start(manifest, raw_args[1], brief_arg, runs_root_cli)
        if cmd == "status":
            return cmd_status(manifest, raw_args[1], runs_root_cli)
        if cmd == "check":
            if len(raw_args) < 3:
                print("Usage: stage.py check <stage> <run-name>")
                return 2
            return cmd_check(manifest, int(raw_args[1]), raw_args[2], runs_root_cli)
        if cmd == "approve":
            if len(raw_args) < 3:
                print("Usage: stage.py approve <stage> <run-name> [--note TEXT]")
                return 2
            return cmd_approve(manifest, int(raw_args[1]), raw_args[2], note_cli, runs_root_cli)
        stage_id = int(cmd)
        return cmd_stage(manifest, stage_id, raw_args[1], runs_root_cli)
    except ValueError as exc:
        print(f"Unknown command or invalid argument: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
