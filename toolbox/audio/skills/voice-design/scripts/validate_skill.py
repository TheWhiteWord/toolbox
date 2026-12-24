#!/usr/bin/env python3
"""Mechanical validator for gated, stage-isolated agent skills.

Checks:
  1. Manifest presence and structural schema compliance (skill.json / skill.yaml)
  2. SKILL.md YAML frontmatter presence and skill-name alignment
  3. Stage DAG invariants (contiguous IDs from 1, non-empty IO, stage 1 brief match)
  4. Referenced files exist (refs, checklist, templates)
  5. Locked-stage checklist compatibility (### 1., ## VERIFY, ## COMPLETE)
  6. Portability scan (no hardcoded user/machine absolute paths in scripts or manifest)
  7. Python syntax check (py_compile in memory via ast.parse)
  8. Index presence warning when generate_index is enabled

Usage:
  python3 scripts/validate_skill.py [skill-dir] [--json]
"""
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

HARDCODED_PATH_PATTERNS = [
    re.compile(r"/media/[A-Za-z0-9_.-]+/"),
    re.compile(r"/Users/[A-Za-z0-9_.-]+/"),
    re.compile(r"/home/[A-Za-z0-9_.-]+/"),
    re.compile(r"[A-Za-z]:\\\\Users\\\\"),
]


def _load_manifest(skill_dir: Path) -> tuple[Dict[str, Any], str]:
    json_path = skill_dir / "skill.json"
    yaml_path = skill_dir / "skill.yaml"
    if json_path.exists():
        return json.loads(json_path.read_text(encoding="utf-8")), "skill.json"
    if yaml_path.exists():
        try:
            import yaml  # type: ignore
            return yaml.safe_load(yaml_path.read_text(encoding="utf-8")), "skill.yaml"
        except ImportError:
            raise RuntimeError("skill.yaml exists but PyYAML is not installed")
    raise FileNotFoundError(f"Neither skill.json nor skill.yaml found in {skill_dir}")


def _parse_frontmatter(skill_md: Path) -> Dict[str, str]:
    text = skill_md.read_text(encoding="utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    out: Dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith((" ", "\t", "-")):
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def validate_skill(skill_dir: Path) -> Dict[str, Any]:
    skill_dir = skill_dir.resolve()
    checks: List[Dict[str, str]] = []

    def add(status: str, code: str, message: str) -> None:
        checks.append({"status": status, "code": code, "message": message})

    # 1. Manifest load
    try:
        manifest, manifest_name = _load_manifest(skill_dir)
        add("PASS", "manifest.load", f"Loaded {manifest_name}")
    except Exception as exc:
        add("FAIL", "manifest.load", str(exc))
        return _summarize(skill_dir, checks)

    # 2. Required top-level keys
    required_top = ["schema_version", "skill", "harness", "conventions", "stages"]
    missing_top = [k for k in required_top if k not in manifest]
    if missing_top:
        add("FAIL", "manifest.keys", f"Missing required keys: {missing_top}")
        return _summarize(skill_dir, checks)
    add("PASS", "manifest.keys", "All required top-level manifest keys present")

    # 3. Skill metadata & name slug
    skill_meta = manifest["skill"]
    skill_name = skill_meta.get("name", "")
    if not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", skill_name):
        add("FAIL", "skill.name", f"Skill name {skill_name!r} must be lowercase kebab-case")
    else:
        add("PASS", "skill.name", f"Skill slug valid: {skill_name}")

    # 4. SKILL.md frontmatter alignment
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        add("FAIL", "skill_md.exists", "SKILL.md not found at skill root")
    else:
        fm = _parse_frontmatter(skill_md)
        if not fm.get("name") or not fm.get("description"):
            add("FAIL", "skill_md.frontmatter", "SKILL.md missing YAML frontmatter name or description")
        elif fm["name"] != skill_name:
            add("FAIL", "skill_md.match", f"SKILL.md name {fm['name']!r} != manifest {skill_name!r}")
        else:
            add("PASS", "skill_md.frontmatter", f"SKILL.md frontmatter aligned with {skill_name}")

    # 5. Harness portability fields
    harness = manifest["harness"]
    req_harness = ["primary", "skill_name", "ref_loader_tool", "runs_root_env", "default_runs_root"]
    missing_h = [k for k in req_harness if not harness.get(k)]
    if missing_h:
        add("FAIL", "harness.config", f"Missing harness keys: {missing_h}")
    else:
        add("PASS", "harness.config", f"Configurable harness set ({harness['primary']} / {harness['ref_loader_tool']})")

    # 6. Stage DAG invariants
    stages = manifest.get("stages", [])
    if not isinstance(stages, list) or not stages:
        add("FAIL", "stages.nonempty", "Manifest must define at least one stage")
        return _summarize(skill_dir, checks)

    ids = [int(s.get("id", -1)) for s in stages]
    expected_ids = list(range(1, len(stages) + 1))
    if ids != expected_ids:
        add("FAIL", "stages.contiguous", f"Stage IDs must be contiguous {expected_ids}, got {ids}")
    else:
        add("PASS", "stages.contiguous", f"{len(stages)} stages with contiguous IDs 1..{len(stages)}")

    brief_file = manifest["conventions"].get("brief_file", "00-brief.md")
    if stages[0].get("input") != brief_file:
        add("WARN", "stages.first_input", f"Stage 1 input ({stages[0].get('input')!r}) differs from brief_file ({brief_file!r})")
    else:
        add("PASS", "stages.first_input", f"Stage 1 reads verbatim brief ({brief_file})")

    # 7. Referenced files + locked checklist structure
    missing_files: List[str] = []
    lock_issues: List[str] = []
    for s in stages:
        sid = s.get("id")
        for ref in s.get("refs", []):
            if not (skill_dir / ref).exists():
                missing_files.append(f"stage {sid} ref: {ref}")
        for tpl in s.get("templates", []):
            if not (skill_dir / tpl).exists():
                missing_files.append(f"stage {sid} template: {tpl}")
        chk = s.get("checklist", "")
        chk_path = skill_dir / chk
        if not chk or not chk_path.exists():
            missing_files.append(f"stage {sid} checklist: {chk}")
        elif s.get("lock"):
            txt = chk_path.read_text(encoding="utf-8")
            if not re.search(r"^###\s+1\.", txt, re.M):
                lock_issues.append(f"stage {sid} checklist missing `### 1.` section")
            if "## VERIFY" not in txt:
                lock_issues.append(f"stage {sid} checklist missing `## VERIFY`")
            if "## COMPLETE" not in txt:
                lock_issues.append(f"stage {sid} checklist missing `## COMPLETE`")

    if missing_files:
        add("FAIL", "stages.files", "Missing referenced files: " + "; ".join(missing_files))
    else:
        add("PASS", "stages.files", "All stage references, checklists, and templates exist")

    if lock_issues:
        add("FAIL", "stages.locks", "Locked checklist issues: " + "; ".join(lock_issues))
    else:
        locked_ids = [s["id"] for s in stages if s.get("lock")]
        add("PASS", "stages.locks", f"Progressive lock structure valid (locked stages: {locked_ids or 'none'})")

    # 8. Hardcoded path portability scan
    path_hits: List[str] = []
    scan_targets = [skill_dir / manifest_name]
    scripts_dir = skill_dir / "scripts"
    if scripts_dir.is_dir():
        scan_targets.extend(sorted(scripts_dir.glob("*.py")))
    for target in scan_targets:
        if target.name == "validate_skill.py":
            continue
        text = target.read_text(encoding="utf-8")
        for pat in HARDCODED_PATH_PATTERNS:
            if pat.search(text):
                path_hits.append(f"{target.relative_to(skill_dir)} matches {pat.pattern}")
    if path_hits:
        add("FAIL", "portability.paths", "Hardcoded paths detected: " + "; ".join(path_hits))
    else:
        add("PASS", "portability.paths", "Zero hardcoded user or machine paths in manifest/scripts")

    # 9. Python syntax check
    syntax_errors: List[str] = []
    if scripts_dir.is_dir():
        for py_file in sorted(scripts_dir.glob("*.py")):
            try:
                ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            except SyntaxError as exc:
                syntax_errors.append(f"{py_file.name}: line {exc.lineno} {exc.msg}")
    if syntax_errors:
        add("FAIL", "scripts.syntax", "; ".join(syntax_errors))
    else:
        py_count = len(list(scripts_dir.glob("*.py"))) if scripts_dir.is_dir() else 0
        add("PASS", "scripts.syntax", f"All {py_count} Python scripts parsed cleanly")

    # 10. Optional index check
    if manifest["conventions"].get("generate_index"):
        idx_name = manifest["conventions"].get("index_filename", "INDEX.md")
        if (skill_dir / idx_name).exists():
            add("PASS", "index.present", f"Root index {idx_name} present")
        else:
            add("WARN", "index.present", f"Root index {idx_name} missing (run scripts/generate_index.py)")

    return _summarize(skill_dir, checks)


def _summarize(skill_dir: Path, checks: List[Dict[str, str]]) -> Dict[str, Any]:
    passed = sum(1 for c in checks if c["status"] == "PASS")
    warned = sum(1 for c in checks if c["status"] == "WARN")
    failed = sum(1 for c in checks if c["status"] == "FAIL")
    return {
        "skill_dir": str(skill_dir),
        "valid": failed == 0,
        "summary": {"passed": passed, "warned": warned, "failed": failed},
        "checks": checks,
    }


def main(argv: List[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    target = Path(args[0]) if args else Path(__file__).resolve().parent.parent

    result = validate_skill(target)
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        print(f"== validate_skill: {target} ==")
        for c in result["checks"]:
            print(f"  {c['status']:4s}  {c['code']:22s}  {c['message']}")
        s = result["summary"]
        print(f"\n== {s['passed']} passed, {s['warned']} warnings, {s['failed']} failed ==")
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
