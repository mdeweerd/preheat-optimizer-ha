# PLAN

Phase 0 exists so nothing else lands on sand. Acceptance lines
close the test pass and the security pass of what the phase
delivered.

## Phase 0 - environment and scaffolding

Specification, plan, TODO, manifest, structural harness with its
selftest, staged local launcher mirroring the CI jobs, CI
definition (GitLab), pre-commit hooks, license.

Done - 2026-12-12: docs/SPECIFICATION.md (FR-1..FR-9, NFR-1..NFR-7,
out of scope), MANIFEST.md enforced by tools/building_sim_check/
harness.py (selftest included in run-tests.sh stage 1 and in the CI
lint job), scripts/run-tests.sh staged launcher, build.sh mirror,
.gitlab-ci.yml + .ci/{lint,test}.yml, GitHub mirror workflows,
.pre-commit-config.yaml, MIT LICENSE. Test pass: harness selftest
green; security pass: stdlib only, no secret, no network access,
inputs validated (NFR-7).

## Phase 1 - core model and simulation (FR-1..FR-7)

Data model with validation, physics helpers (Magnus humidity,
solar geometry, Meinel irradiance), the Euler simulation loop
with discrete sensors, thermostats, events and moisture.

Done - 2026-12-12: building_sim/{model,physics,simulate}.py with
the unit suite (tests/test_physics.py, tests/test_simulate.py):
conservation, exponential decay, inter-volume equilibrium, state
blending, discrete sample-and-hold control, hysteresis bounds,
event application, moisture linearity and flush, validation
failures. Deliberately left out: condensation sink (spec change
would be needed), PID variant.

## Phase 2 - scenarios, importers, CLI (FR-8, FR-9)

Six reference scenarios on the Bezons office values, the custom
XML / DPE / JSON importers, the CLI with --list/--scenario/
--json/--custom-xml/--dpe-xml/--csv.

Done - 2026-12-12: six scenarios (office fixed start, office
computed lead, window open, door coupling, south shutters, bathroom
humidity), importers with warnings, CLI with --list/--csv, all
tested. The office scenarios reproduce the intended effects
(comfort reached, window drop, coupling, free gains, flush).
Test pass: 51 tests green; security pass: importers raise
ValueError on malformed input (no partial building), no file
write outside the explicit --csv path.

## Phase 3 - preheat optimizer on the test environment (rebuild)

The optimizer itself, on top of building_sim: compute the radiator
lead time that reaches the setpoint exactly at the target hour,
validated against the office scenarios in accelerated time, then
the Home Assistant integration. The earlier optimizer phases were
lost in an environment reset; this phase rebuilds them against a
test environment that now exists.

Done - 2026-12-12: custom_components/preheat_optimizer/ with a
pure-stdlib core (FR-10..FR-13: RoomModel, analytic response,
lead time with 0/None cases, start datetime with midnight
rollover, least-squares calibration with ValueError guards) and
the HA glue (FR-14: manifest, config and options flow, lead-time
sensor recomputed on tracked changes; syntax-checked only,
NFR-8). Validation against building_sim (FR-15): the analytic
lead (7148 s, about 2.0 h for the office cold start 5 -> 20 C at
1375 W, C = 600 kJ/K, G = 15 W/K) matches the simulated crossing
within 2 %; calibration recovers C and G from a thermostat-cycling
history within 1 %. Test pass: 92 tests green (21 new); security
pass: core is stdlib-only, no secret, no network, calibration
rejects non-physical fits.

## Phase 4 - preheat activation (FR-16)

The activation half of the optimizer: compute the heating window
(target minus lead minus margin, to target), command the heater
on inside it, and prove the activation against building_sim.

Done - 2026-12-13: core.preheat_window + core.should_heat (closed
start, open end, None window when unreachable), HA switch entity
commanding the configured heater entity (recomputed on tracked
temperature changes and every minute; manual turn_on/turn_off
forwarded to the heater), glue compiles (NFR-8). Validation: the
simulated activation (thermostat schedule reproducing the
window) keeps the heater off before the start, on inside, off
after the target, reaches 20.0..21.6 C at the 09:15 target from
the 5 C cold start, consumes 2.7..3.2 kWh. Test pass: 99 tests
green (7 new); security pass: stdlib core, no secret, no
network, unreachable targets never heat.

## Phase 5 - validation matrix (FR-17)

A simulation over ten configurations with different interior and
exterior temperature evolutions, each closed-loop like the real
switch: window recomputed and heater commanded every minute.

Done - 2026-12-13: building_sim/preheat_matrix.py (MatrixConfig,
run_config closed-loop minute by minute, default_configs: office
cold wave, warm morning, small cold room, insulated slow, leaky,
warm cooling day, night frost, big hall, fast room, office day
cycle), CLI --preheat-matrix with --csv trajectories export, 4
new tests (distinct evolutions, per-configuration comfort/energy
acceptance with the summary lines printed for the CI log, CLI x2).
103 tests green. Security pass: stdlib, no secret, no network,
infeasible or never-activating configurations raise ValueError.

Crossing-time acceptance added 2026-12-13: run_config records the
first minute at or above the comfort temperature (comfort_idx,
printed in the summary line with the target minute and margin)
and every configuration must cross comfort no earlier than
target - margin - 2 min and no later than the target hour: the
preheat starts on time, never so early that comfort arrives
before the margin window, above all never late.

## Phase 6 - auto-calibration (FR-18)

The integration learns its room: a one-minute rolling history and
a nightly guarded refit of C and G replace the configured typical
values; ten-cycle simulations measure how many startups the
convergence takes, on a daily schedule with two comfort targets
(morning and evening) and a daytime setback.

Done - 2026-12-13: core.hold_duty (bang-bang band with the
previous state inside) and core.learn_model (nightly refit with
the FR-12 guards plus a x2 drift clamp per parameter),
building_sim/preheat_learning.py (three cases with true rooms
250 kJ/K..2.5 MJ/K and 10..40 W/K, daily schedule comfort 07:30
held to 08:15, setback comfort - 2 K, comfort 18:30 held to
22:00, free overnight decay, one-minute closed loop, nightly
refit on the day's samples, per-day reports with lead errors on a
fixed reference state, comfort crossings and energy), HA glue
wiring (the sensor records one sample per minute and recalibrates
daily at 23:00, the learned model lands in hass.data and the
switch prefers it; syntax-checked only, NFR-8), CLI
--preheat-learn, 6 new tests (hold band x2, unexcited history
keeps the previous model, drift clamp, ten-cycle convergence
with the per-day lines printed for the CI log, CLI). 109 tests
green. Security pass: stdlib, no secret, no network, the guards
keep the previous model on any failed fit.

Closed-loop carry fix 2026-12-13 (CI pipeline 7548): the first
version of run_cycles never carried the room temperature inside
the day loop, so the one-step run() reset the room to its daily
initial temperature every minute and every calibration residual
collapsed to zero (the nightly refit then correctly refused the
non-physical fit and the model never moved off the typical
values). The carry now updates the state each minute like the
matrix loop; convergence measured in CI: office_like exact after
one night (strict from startup 2), small_shop two nights (strict
from startup 3, capacity clamp 600 -> 300 -> 250 kJ/K), big_hall
three nights (strict from startup 4, clamp ladder 600 -> 1200 ->
2400 -> 2500 kJ/K), comfort crossed 441/1101 min against the
450/1110 targets on every converged day.

## Phase 7 - self-contained HTML results page (FR-19)

The learning simulations get a results page that opens in any
browser without a server or external resources: the desired
temperature (schedule), the effective preheat setpoint and the
measured room temperature, per case on day 1 (typical model) and
day 10 (learned model), with the exterior temperature, the
preheat windows and the target hours as context, plus a
convergence summary table.

Done - 2026-12-13: building_sim/report_html.py (inline SVG
charts, step paths for the setpoints, per-minute measured
polyline, window bands, target markers, French caption per day
from the DayReport), run_cycles_traced in
building_sim/preheat_learning.py (the day loop extracted into
_simulate_day unchanged, now also recording the desired and
effective setpoints, the window and heater state and the
exterior temperature per minute; run_cycles output verified
identical to pipeline 7549), CLI --preheat-report (default
docs/preheat_learning_results.html), the committed page
(198651 bytes, 6 charts, zero external reference), 3 new tests
(report self-contained, report regenerates byte-identical to
the committed file, CLI write), 112 tests total. Security
pass: stdlib, no network, no script tag, no secret, the page
is static data only.

## Phase 8 - twenty-day stress suite over ten rooms (FR-20)

The learning loop of FR-18 extends to ten rooms with different
heater delivery dynamics (electric steps, hot-water radiators
with a warm-up time constant, stored-heat release and a start
delay), and the exterior temperature drifts progressively to a
-10 C night at day 15 then a +10 C night at day 20. The FR-19
page charts all twenty days of every case on one timeline.

Done - 2026-12-13: HeaterSpec/HeaterState and _apply_heater in
building_sim/preheat_learning.py (first-order power ramp,
stored-heat decay, start delay, exact zero-tau for electric
radiators; the state crosses the day boundaries and the energy
integrates the delivered power), the cosine exterior stress
offset (exact -10 C and +10 C knot nights, days 1..10
bit-identical to FR-18), ten default cases from office_like to
glass_veranda including four water-radiator rooms
(office_water, shop_water_slow, hall_water_slow, slow_start_flat
with a 15-minute start delay), building_sim/report_html.py
rewritten (one chart per case over the whole span, sampled
measured and exterior polylines, exact crossing markers, day
grid, summary table for the ten cases), the committed page
regenerated (327982 bytes, 10 charts, zero external reference),
7 new tests (4 heater dynamics, 2 stress profile, 1 ten-room
suite) and the convergence, report and CLI tests updated to the
ten-room suite. Emergent finding kept honest: the calibration
history records the commanded duty, so the lagged heaters carry
a biased learned model (under-capacity) within the guarded
bounds; comfort is never crossed late after stabilization, the
coldest nights start early. Security pass: stdlib, no network,
no script tag, static data only.

## Phase 9 - night setback, in-window band, committed window (FR-21)

The daily schedule keeps a setpoint at all times: comfort during
the two hold segments, comfort - 2 K everywhere else, night
included. Inside a preheat window the effective setpoint is
comfort under the same bang-bang band, and a started window is
committed until its target hour. The FR-19 page states and
charts the three rules.

Done - 2026-12-13: building_sim/preheat_learning.py (_hold_setpoint
returns the maintained comfort - 2 K setback at night instead
of None, the in-window effective setpoint is comfort under
hold_duty's hysteresis band, the engaged map commits a started
window to its target datetime across minutes and day boundaries,
a comfort crossing counts only at the comfort setpoint,
DayReport gains t_at_evening_target), building_sim/report_html.py
(intro, schedule and water-radiator paragraphs state the night
setback, the committed window and the honest early/late
profile; the setpoint curves carry the night), tests updated
(schedule profile test, per-case earliness and lateness
tolerances, per-case temperature band at both target hours,
re-pinned convergence bounds; 120 tests), the committed page
regenerated (294246 bytes, 10 charts, zero external reference),
SPECIFICATION FR-18/FR-19/FR-20 wording and the FR-21 block,
ALGORITHM schedule, controller rules and amplified-bias note.
Emergent finding kept honest: the night setback cycling
dominates the history of a slow water radiator, so the
commanded-duty bias grows within the guarded bounds; early
starts coast the stored heat above comfort on cold nights and
the slowest radiators run a few minutes late on the mildest
days. Security pass: stdlib, no network, no script tag, static
data only.

## Maintenance - Python baseline aligned with Home Assistant 2026.12

The CI Python versions move from the historical 3.10/3.12 pair to
the range supported by Home Assistant 2026.12.1 (requires-python
>= 3.14.2, Python 3.14 the only declared classifier): matrix
["3.14"] in .ci/test.yml and .github/workflows/test.yml, the lint
jobs on 3.14, requires-python ">=3.14.2" and the ruff target py314
in pyproject.toml. The pinned lint tools move with the baseline:
ruff 0.8.6 -> 0.17.7 and pre-commit 4.0.1 -> 4.7.0, in .ci/
lint.yml, .github/workflows/lint.yml and .pre-commit-config.yaml.

Done - 2026-12-13: twelve files (two GitLab CI jobs, two GitHub
mirror workflows, the pre-commit config, pyproject, the
SPECIFICATION hard constraint and acceptance line, the README
run section, the MANIFEST .ci/test.yml row, the project skill
pinned references, the scripts/run-tests.sh install hints, this
plan). Test pass: CI only (no local test
run), pipeline green on the 3.14 image with ruff 0.17.7 and
pre-commit 4.7.0; security pass: toolchain pins and documentation
only, no behavior change.

## Later / on demand

- Mirror to GitHub: done, the test environment lives in
  mdeweerd/preheat-optimizer-ha (owner-created repo; the GitHub
  App connector cannot create repositories, 403).
- Condensation sink: closed 2026-12-13, stays out of scope as
  documented (RH may exceed 100 % in cold unheated volumes).
- EPW/weather-file exterior series.
- PID thermostat variant for comparison studies.
- Behavioural Home Assistant tests on a real HA harness.
- Graphical output (matplotlib) behind an optional dependency.
