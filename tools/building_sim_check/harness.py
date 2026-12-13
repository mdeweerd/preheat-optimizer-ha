#!/usr/bin/env python3
"""Structural harness for building-thermal-sim.

Checks the committed structure without any platform:

  manifest  MANIFEST.md lists every file of the repository as a
            table (always runs)
  project   required files exist, JSON fixtures parse, every
            Python file compiles (skipped cleanly while the
            building_sim package does not exist, e.g. in the
            selftest fixture)

What it deliberately does NOT validate: simulation semantics and
unit behavior stay with the unittest suite; lint rules stay with
ruff (CI lint job). A tree change without its MANIFEST.md edit
fails. Usage:

  python3 tools/building_sim_check/harness.py [--root DIR] [--selftest]
"""

from __future__ import annotations

import argparse
import json
import py_compile
import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", ".venv", ".ruff_cache",
             ".pytest_cache", "build", "dist", ".eggs"}
SKIP_SUFFIXES = (".csv", ".pyc", ".coverage")

REQUIRED_FILES = (
    ".gitignore",
    ".gitlab-ci.yml",
    ".pre-commit-config.yaml",
    ".agents/skills/building-thermal-sim/SKILL.md",
    ".ci/lint.yml",
    ".ci/test.yml",
    ".github/workflows/lint.yml",
    ".github/workflows/test.yml",
    "LICENSE",
    "MANIFEST.md",
    "PLAN.md",
    "README.md",
    "TODO.md",
    "build.sh",
    "docs/ALGORITHM.md",
    "docs/SPECIFICATION.md",
    "docs/preheat_learning_results.html",
    "pyproject.toml",
    "scenarios/two_rooms.json",
    "scripts/run-tests.sh",
    "tools/building_sim_check/harness.py",
    "building_sim/__init__.py",
    "building_sim/audit_import.py",
    "building_sim/model.py",
    "building_sim/physics.py",
    "building_sim/preheat_learning.py",
    "building_sim/preheat_matrix.py",
    "building_sim/report_html.py",
    "building_sim/run.py",
    "building_sim/scenarios.py",
    "building_sim/simulate.py",
    "custom_components/preheat_optimizer/__init__.py",
    "custom_components/preheat_optimizer/config_flow.py",
    "custom_components/preheat_optimizer/const.py",
    "custom_components/preheat_optimizer/core.py",
    "custom_components/preheat_optimizer/manifest.json",
    "custom_components/preheat_optimizer/sensor.py",
    "custom_components/preheat_optimizer/switch.py",
    "tests/test_import.py",
    "tests/test_physics.py",
    "tests/test_preheat_activation.py",
    "tests/test_preheat_calibration.py",
    "tests/test_preheat_core.py",
    "tests/test_preheat_learning.py",
    "tests/test_preheat_matrix.py",
    "tests/test_preheat_validation.py",
    "tests/test_scenarios.py",
    "tests/test_simulate.py",
)

MANIFEST_ROW_RE = re.compile(r"^\|\s*`([^`]+)`")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def walk_files(root: Path) -> list:
    """Every file under root, excluding build and cache artifacts."""
    out = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if rel.suffix in SKIP_SUFFIXES:
            continue
        out.append(path)
    return out


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def check_manifest(root: Path) -> tuple:
    info: list = []
    problems: list = []
    manifest = root / "MANIFEST.md"
    if not manifest.is_file():
        problems.append(
            "manifest: no MANIFEST.md at the root "
            "(one table row per file: backticked path, "
            "short description)"
        )
        return info, problems
    listed = []
    for line in read_text(manifest).splitlines():
        match = MANIFEST_ROW_RE.match(line.strip())
        if match:
            listed.append(match.group(1))
    actual = [p.relative_to(root).as_posix() for p in walk_files(root)]
    missing = [a for a in actual if a not in listed]
    ghosts = [entry for entry in listed if entry not in actual]
    for a in missing:
        problems.append(f"manifest: {a} not listed in MANIFEST.md")
    for g in ghosts:
        problems.append(
            f"manifest: MANIFEST.md lists {g}, which does not exist")
    info.append(
        f"manifest: {len(actual) - len(missing)}/{len(actual)}"
        f" file(s) listed, {len(ghosts)} ghost entry(ies)"
    )
    return info, problems


def check_project(root: Path) -> tuple:
    info: list = []
    problems: list = []
    if not (root / "building_sim").is_dir():
        info.append("no building_sim/: project checks skipped")
        return info, problems

    for required in REQUIRED_FILES:
        if not (root / required).is_file():
            problems.append(f"project: required file missing: {required}")

    for path in walk_files(root):
        rel = path.relative_to(root)
        if rel.suffix == ".json":
            try:
                json.loads(read_text(path))
            except ValueError as exc:
                problems.append(f"project: {rel}: invalid JSON: {exc}")
        elif rel.suffix == ".py":
            try:
                py_compile.compile(str(path), doraise=True,
                                  quiet=2 if sys.version_info >= (3, 8)
                                  else 0)
            except py_compile.PyCompileError as exc:
                problems.append(f"project: {rel}: does not compile: {exc}")

    info.append(f"project: {len(REQUIRED_FILES)} required files,"
                " JSON fixtures and Python sources checked")
    return info, problems


def run_checks(root: Path) -> tuple:
    info, problems = check_manifest(root)
    info2, problems2 = check_project(root)
    return info + info2, problems + problems2


def selftest() -> None:
    import shutil
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "src/a.txt").write_text("a", encoding="utf-8")
        (root / "MANIFEST.md").write_text(
            "# MANIFEST\n\n"
            "| File | Role |\n"
            "| ---- | ---- |\n"
            "| `MANIFEST.md` | manifest. |\n"
            "| `src/a.txt` | file a. |\n", encoding="utf-8")
        _, problems = run_checks(root)
        assert not problems, f"clean fixture must pass, got {problems}"

        # a new file without its manifest row fails
        (root / "src/b.txt").write_text("b", encoding="utf-8")
        _, problems = run_checks(root)
        assert any("b.txt not listed" in p for p in problems), problems

        # a manifest row without its file fails
        (root / "src/b.txt").unlink()
        manifest = root / "MANIFEST.md"
        manifest.write_text(
            manifest.read_text(encoding="utf-8")
            + "| `gone.txt` | ghost |\n", encoding="utf-8")
        _, problems = run_checks(root)
        assert any("gone.txt" in p for p in problems), problems

        # a broken required file fails the project checks
        (root / "building_sim").mkdir()
        (root / "building_sim/model.py").write_text(
            "def broken(:\\n", encoding="utf-8")
        _, problems = run_checks(root)
        assert any("model.py" in p for p in problems), problems
        shutil.rmtree(root / "building_sim")

    print("harness.py: selftest OK")


def main(argv: list) -> int:
    parser = argparse.ArgumentParser(
        description="Structural checks (manifest coverage first).")
    parser.add_argument("--root", default=str(repo_root()),
                        help="repository root (default: auto-detected)")
    parser.add_argument("--selftest", action="store_true",
                        help="run the built-in asserts and exit")
    args = parser.parse_args(argv)
    if args.selftest:
        selftest()
        return 0
    info, problems = run_checks(Path(args.root).resolve())
    for line in info:
        print(f"harness: {line}")
    for problem in problems:
        print(f"harness: ERROR: {problem}", file=sys.stderr)
    if problems:
        print(f"harness: {len(problems)} problem(s)", file=sys.stderr)
        return 1
    print("harness: checks OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
