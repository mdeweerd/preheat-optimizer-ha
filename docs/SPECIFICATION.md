# Specification: building-thermal-sim

Single source of truth. Never build a feature that is not here;
when the scope changes, update this file in the same commit as the
code, with the FR number in the commit message.

## Purpose and context

Simulate the thermal and humidity behaviour of a multi-room
building fast enough to compare strategies (heating schedules,
window openings, shutter states) on a laptop, with the discrete
behaviour of real sensors and on/off heaters preserved. The
reference deployment is the Ynamics office in Bezons; the
simulator is generic and import-driven.

Hard constraints:

- Python 3.10+, standard library only, no platform dependency
- deterministic: same inputs, same outputs, no randomness
- accelerated time: a 36 h scenario runs in well under a second

Roles: a building owner comparing heating strategies (runs the CLI
scenarios), an energy auditor (imports audit XML), a developer
(extends the model under the tests).

## Functional requirements

FR-1 Multi-volume model. A building is a set of volumes, each
with a thermal capacity and an air volume; losses flow through
interfaces between volumes and to the exterior; the exterior
temperature and humidity are linear series.
Acceptance: two volumes with different initial temperatures
converge; a single volume decays exponentially to the exterior.

FR-2 Variable interfaces. An interface has an open fraction
state in 0..1; conductance and air flow are the linear blends of
the closed and open values. Acceptance: a half-open interface
decays between the closed and the open case; a window opened by
an event changes the trajectory from that moment on.

FR-3 Solar gains with shades. Apertures add gains computed from
the sun position (altitude/azimuth from day-of-year, hour,
latitude), attenuated by the air mass, projected on the wall,
scaled by a clearness factor, the glazing g-value and the shade
state (open/half/closed). Acceptance: gains are zero at night, a
closed shade blocks all gains, a south wall outperforms a north
wall at winter noon.

FR-4 On/off heaters, bang-bang thermostats, schedules. A heater
delivers constant power when on; a thermostat switches it on below
setpoint minus half the hysteresis and off above setpoint plus
half, from a setpoint schedule. Acceptance: the temperature stays
bounded around the setpoint; the fixed-start and optimal-start
office scenarios quantify comfort at arrival versus kWh.

FR-5 Humidity. Moisture sources add grams per hour to a volume;
interfaces exchange humidity with the air flow; sensors report
relative humidity from the temperature and the humidity ratio.
Acceptance: a source raises the ratio linearly in a closed room;
an open window flushes it toward the exterior ratio.

FR-6 Discrete sample-and-hold sensors. A sensor samples its
quantity every interval; a thermostat acts on the LAST SAMPLE
only. Acceptance: with an hourly sensor, a room that crashes
below the setpoint minutes after a sample does not heat until the
next sample.

FR-7 Scheduled events. Events change an interface state, a shade
state or a thermostat setpoint at a given time, applied once.
Acceptance: an event at t=0 applies on the first step; events are
idempotent across a run.

FR-8 Validated model and reference scenarios. Building
construction validates ids, references, quantities, states and
clearness, raising ValueError before any simulation; six reference
scenarios cover the FR demos. Acceptance: every invalid input
case has a failing test; each scenario has a smoke test asserting
its intended effect.

FR-9 CLI and imports. A CLI lists scenarios and runs one, or a
JSON scenario, a custom XML building or a DPE audit XML
(best-effort single-volume aggregation returning its assumptions
as warnings); it can export the full history as CSV. Acceptance:
the shipped JSON scenario loads and runs; the CLI exits 0 on
success, 2 on an unknown scenario; every import is covered by
tests.

## Data model

Volume (id, c_j_per_k, air_volume_m3, t_init_c, x_init_g_per_kg);
Interface (id, volume_a, volume_b=None for exterior, g and q
closed/open, state); Aperture (id, volume, azimuth_deg, surface,
g_value, shade_states, state); Heater (id, volume, power_w, on);
Sensor (id, volume, interval_s, quantity); Thermostat (id,
sensor, heater, setpoint, hysteresis, schedule); Event (t_s, kind,
target, value); Exterior (t_series, x_series); Building (all of
the above, latitude, day_of_year, clearness, label,
moisture_sources). Units: SI, humidity ratio in g/kg, air flows in
m3/h at the model level.

## Non-functional requirements

NFR-1 Stdlib only: no third-party dependency at runtime or in
the test suite (unittest, not pytest).

NFR-2 Determinism: no randomness, no wall-clock dependence; the
same inputs produce the same outputs.

NFR-3 One-command local check: `bash build.sh` runs the
structural harness (with its selftest) and the unit tests, and
mirrors the CI lint and test jobs.

NFR-4 Manifest enforcement: MANIFEST.md lists one row per file;
the harness fails on any missing or ghost row (updated in the same
commit as any file addition, deletion or move).

NFR-5 Documented algorithms: every formula (Euler, Magnus,
Meinel, solar geometry, blending, moisture balance) and every
assumption (DPE orientation mapping, capacity default) lives in
docs/ALGORITHM.md.

NFR-6 Lint clean: ruff (E, F, W, I, UP, B, SIM) passes on the
whole tree in the CI lint job; pre-commit carries the fast hooks.

NFR-7 Validated inputs: the model and every importer reject
malformed input with a ValueError naming the element, before any
simulation runs.

## Acceptance criteria summary

The six scenarios run and demonstrate FR-1..FR-7; the test suite
(unit + structural) is green on Python 3.10 and 3.12; the
shipped JSON scenario and the two XML importers load, run and
report their assumptions.

## Out of scope

- condensation and moisture buffering on surfaces (relative
  humidity may exceed 100 % in cold unheated volumes)
- PID or modulating heaters (bang-bang only)
- weather files (EPW) and forecast-driven control
- DPE conformance: the DPE import is a best-effort aggregation,
  not a claim against any audit standard
- radiation exchange between interior volumes
- graphical output (CSV only)
