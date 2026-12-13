---
name: building-thermal-sim
description: Working conventions for building-thermal-sim (stdlib-only
  multi-volume building thermal simulator). Load before
  any work on this repository: specification location, action log,
  TODO.md and PLAN.md discipline, git, issues, and sub-agent usage.
---

# Working conventions for building-thermal-sim

Load and follow this file before touching anything in this
repository.

## Locations

- Specification (single source of truth): docs/SPECIFICATION.md.
  Never build a feature that is not in it; when the scope changes,
  update it in the same commit as the code, with the FR number in
  the commit message.
- Plan and phasing: PLAN.md, with a short "Done" paragraph appended
  under each item as it is delivered.
- Steps in progress only: TODO.md. Update after each completed
  step, not at the end of the session; purge once done: completed
  work lives in the git history and in the action log. Anything
  not yet actionable goes to the issue tracker, not TODO.
- File manifest: MANIFEST.md at the root, a Markdown table with one
  row per file (backticked path, short description), updated in the
  same commit as any file addition, deletion or move, and excluded
  from mdformat (the harness parses the rows).
- Local tooling: tools/building_sim_check/harness.py (structural
  checks; its manifest coverage check enforces MANIFEST.md,
  `--selftest` tests the checker) and scripts/run-tests.sh (staged
  launcher; TIMEOUT_S bounds the unit-test stage, --py-only skips
  the optional host lint tools).
- CI: .gitlab-ci.yml with the jobs in .ci/lint.yml (harness
  selftest, harness, ruff, pre-commit) and .ci/test.yml (Python
  3.14 matrix); .github/workflows/ mirrors both for the GitHub
  copy.

## Pinned references

- Python 3.14+ standard library only, at runtime and in the tests
  (unittest, not pytest); aligned with the versions supported by
  Home Assistant 2026.12 (requires-python >= 3.14.2, Python 3.14
  the only declared classifier). Verified on 3.14 in CI.
- ruff 0.17.7 (rules E, F, W, I, UP, B, SIM) and pre-commit 4.7.0;
  pinned in .ci/lint.yml and .pre-commit-config.yaml.

## Commit discipline

- Factual commit messages. Work lands through the git connector (push_files, one commit per change); verify the pushed
  content byte for byte after every push: the blob id reported by
  get_file_contents must equal the locally computed
  `{ printf 'blob %s\0' "$(wc -c < file)"; cat file; } | sha1sum`.
  Binary or non-ASCII files are pushed base64-encoded with the same
  post-push equality check.
- Never leave completed work uncommitted "because it is only
  documentation": specification, plan, TODO and code all land in
  commits.
- Build and push in the same turn: run the checks and push the
  result in the same turn as the change itself; never end a turn
  with a verified deliverable left unpushed.

## Repo hygiene (.gitignore)

- Anything a local run or a demo generates is ignored: __pycache__,
  coverage artifacts, *.csv (the CLI --csv output). The check: the
  harness manifest coverage stays green after a full local run.

## Action log

- One entry per session (date, actor, goal, actions, files and
  objects touched, decisions, open questions, next step) on the
  project wiki page "Action-Log", outside this repository. Append
  only: never rewrite or delete a past entry. Update the page at
  the end of each session, and when a session spans phases, after
  each phase.

## Issues / work items

- Any problem or task not tracked in TODO.md or PLAN.md becomes an
  issue with a short factual title and labels (bug, feature, spec,
  infra, security, question). When picked up, mirror it in TODO.md
  and reference the issue number in commits. A security finding is
  an issue with the security label, never a code comment that
  silently documents a weakness.

## Sub-agents

- Bounded written objectives (files, sections, checks); each
  sub-agent follows these same conventions and the main agent
  consolidates, commits and writes the action log entry; the action
  log states which sub-agent produced what.

## Development constraints (quick reference)

- Stdlib only: no third-party import anywhere (NFR-1); tests use
  unittest.
- Deterministic: no randomness, no wall-clock reads in the
  simulation (NFR-2).
- Every Building and every importer validates its input before a
  simulation runs (NFR-7): unknown ids, bad quantities, out-of-range
  clearness raise ValueError.
- Every scenario builder returns a fresh Building; heaters and
  interface states mutate during a run, never reuse a Building.
- A tree change without its MANIFEST.md edit fails the harness:
  update the manifest in the same commit.
- RH may exceed 100 % in cold unheated volumes: condensation is a
  documented out-of-scope, decide changes through a spec update,
  not a silent code tweak.

## Definition of done

- The specification, plan and TODO exist and are committed; the
  pipeline is green end to end (lint, pre-commit, tests) on every
  run; the work is committed and pushed, TODO purged, the action
  log entry appended; and follow-up work is in TODO.md, in
  PLAN.md, or filed as an issue.
- The file manifest matches the tree: every file added, deleted or
  moved in the change has its MANIFEST.md edit in the same commit,
  and `python3 tools/building_sim_check/harness.py` passes.
- The tests of the delivered change ran with the task: the new or
  changed behavior is covered by a test that fails without it, and
  `bash build.sh --py-only` is green.
- The security audit of the delivered surface ran with the task:
  what it exposes, who may reach it, who must not (verified as a
  failing forbidden case), inputs validated, outputs escaped, data
  isolated. For this repository the surface is the importers and
  the CLI: malformed files raise ValueError (tested), the only
  file write is the explicit --csv path.
