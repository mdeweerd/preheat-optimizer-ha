# MANIFEST

One row per file, updated in the same commit as any file addition,
deletion or move (enforced by the harness).

| File | Role |
| ---- | ---- |
| `.agents/skills/building-thermal-sim/SKILL.md` | project skill: working conventions for this repository. |
| `.ci/lint.yml` | GitLab CI lint job: harness, ruff, pre-commit. |
| `.ci/test.yml` | GitLab CI test job: Python 3.10/3.12 matrix, staged launcher. |
| `.github/workflows/lint.yml` | GitHub mirror lint workflow. |
| `.github/workflows/test.yml` | GitHub mirror test workflow. |
| `.gitignore` | ignores Python, coverage and CSV artifacts. |
| `.gitlab-ci.yml` | root CI file: stages and includes only. |
| `.pre-commit-config.yaml` | fast per-commit hooks; heavy checks stay in CI. |
| `LICENSE` | MIT license. |
| `MANIFEST.md` | this file manifest. |
| `PLAN.md` | phasing with acceptance lines and Done paragraphs. |
| `README.md` | overview, usage, scenarios, development, limitations. |
| `TODO.md` | steps in progress only. |
| `build.sh` | one-command local mirror of the CI pipeline. |
| `building_sim/__init__.py` | package exports. |
| `building_sim/audit_import.py` | custom XML, DPE XML and JSON scenario importers (FR-9). |
| `building_sim/model.py` | validated data model: volumes, interfaces, apertures, devices (FR-1, FR-2, FR-8). |
| `building_sim/physics.py` | Magnus humidity, solar geometry, Meinel irradiance (FR-3, FR-5). |
| `building_sim/preheat_learning.py` | auto-calibration cycles: closed-loop days, nightly guarded refit, convergence metrics (FR-18). |
| `building_sim/preheat_matrix.py` | ten-configuration preheat validation matrix, closed-loop activation, CLI export (FR-17). |
| `building_sim/run.py` | CLI: --list/--scenario/--json/--custom-xml/--dpe-xml/--csv/--preheat-matrix/--preheat-learn (FR-9, FR-17, FR-18). |
| `building_sim/scenarios.py` | six reference scenario builders and registry (FR-8). |
| `building_sim/simulate.py` | Euler loop: discrete sensors, bang-bang control, events, moisture (FR-4..FR-7). |
| `custom_components/preheat_optimizer/__init__.py` | HA integration entry: setup/unload forwarding to the sensor platform, shared hass.data store (FR-14, FR-18). |
| `custom_components/preheat_optimizer/config_flow.py` | HA config and options flow with the room parameters (FR-14). |
| `custom_components/preheat_optimizer/const.py` | integration constants and defaults (FR-14). |
| `custom_components/preheat_optimizer/core.py` | pure optimizer core: first-order room model, lead time, start time, calibration, hold duty, guarded auto-calibration (FR-10..FR-13, FR-18). |
| `custom_components/preheat_optimizer/manifest.json` | HA integration manifest (FR-14). |
| `custom_components/preheat_optimizer/sensor.py` | HA lead-time sensor, history recording, daily guarded recalibration (FR-14, FR-18). |
| `custom_components/preheat_optimizer/switch.py` | HA control switch commanding the heater during the preheat window, following the learned model (FR-16, FR-18). |
| `docs/ALGORITHM.md` | equations, constants and assumptions. |
| `docs/SPECIFICATION.md` | numbered functional and non-functional requirements; out of scope. |
| `pyproject.toml` | package metadata, ruff and coverage configuration. |
| `scenarios/two_rooms.json` | shipped JSON scenario (FR-9 acceptance). |
| `scripts/run-tests.sh` | staged local test launcher mirroring the CI jobs. |
| `tests/test_import.py` | importer tests: custom XML, DPE XML, JSON scenario. |
| `tests/test_physics.py` | Magnus and solar geometry tests. |
| `tests/test_preheat_activation.py` | preheat window and heater duty tests, including a simulated activation run (FR-16). |
| `tests/test_preheat_calibration.py` | least-squares calibration tests, including recovery from a building_sim history (FR-12, FR-15). |
| `tests/test_preheat_core.py` | room model, lead time and start time tests (FR-10, FR-11, FR-13). |
| `tests/test_preheat_learning.py` | hold duty, guarded refit and ten-cycle convergence tests (FR-18). |
| `tests/test_preheat_matrix.py` | matrix acceptance tests: ten configurations, comfort at target, CLI (FR-17). |
| `tests/test_preheat_validation.py` | optimizer-vs-simulation validation and component structure tests (FR-14, FR-15). |
| `tests/test_scenarios.py` | per-scenario smoke tests and CLI tests. |
| `tests/test_simulate.py` | simulation tests: energy, discrete control, moisture, events, validation. |
| `tools/building_sim_check/harness.py` | structural harness: manifest coverage, required files, JSON and Python checks, selftest. |
