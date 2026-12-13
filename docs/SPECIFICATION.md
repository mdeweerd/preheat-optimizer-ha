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

- Python 3.14.2+ (the range supported by Home Assistant 2026.12,
  the target of the FR-14 component), standard library only, no
  platform dependency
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

FR-10 First-order room model. The optimizer models one heated
room as C*dT/dt = P - G*(T - Text) with a heat capacity C, a loss
coefficient G and a heater power P; the response is the analytic
exponential T(t) = eq + (T0 - eq)*exp(-t/tau) with
eq = Text + P/G and tau = C/G. Acceptance: the analytic response
tracks a 1 s Euler rollout of the same equation within 0.01 C.

FR-11 Lead time. The lead time is the seconds of full power
needed to reach the comfort temperature: tau*ln((T0 - eq)/(Tc -
eq)); it is 0.0 when the room is already at target and None when
the equilibrium cannot reach it. Acceptance: after the computed
lead, the response lands on the target within 0.01 C; the
infeasible and already-warm cases have their own tests.

FR-12 Calibration from history. From a recorded history of
(time, temperature, exterior temperature, heater duty) the
optimizer fits C and G by 2x2 least squares on the forward-Euler
residual equation T[i+1] - T[i] = (1/C)*x1 + (G/C)*x2 with
x1 = P*on*h and x2 = (Text - T)*h. Acceptance: exact recovery
on a clean synthetic Euler history, recovery within 5 % under
deterministic measurement noise, and recovery within 1 % from a
building_sim thermostat-cycling history; ValueError on short,
unsorted, unexcited or non-physical histories.

FR-13 Start time. The heater start for a target datetime is
target - lead - margin, rolling back over midnight; None when
the target is unreachable. Acceptance: a long lead before an
early target starts the previous day.

FR-14 Home Assistant custom component. A custom_components/
preheat_optimizer integration exposes a config flow (heater
entity, room and exterior temperature sensors, target hour and
minute, comfort temperature, power, capacity, loss, margin), an
options flow with the same numeric fields, and one sensor entity
reporting the lead time in minutes with the start and target
datetimes as attributes, recomputed on every tracked change.
Acceptance: manifest.json carries domain/name/version/
config_flow; the glue compiles; the sensor uses the same core
as the tests.

FR-15 Optimizer validated against the test environment. The
analytic lead time matches a building_sim cold start (same C, G,
P, exterior; thermostat forced always on) crossing the comfort
temperature within 2 %, and the calibration recovers the
parameters of a building_sim thermostat-cycling run within
1 %. Acceptance: both comparisons are unit tests, executed in
CI.

FR-16 Preheat activation. The optimizer computes the heating
window (start = target - lead - margin, end = target; closed
start, open end; None when unreachable) and the heater duty:
on inside the window, off outside it. A Home Assistant switch
entity commands the configured heater entity accordingly,
recomputed on tracked temperature changes and every minute.
Acceptance: the window and duty rules have unit tests including
the boundaries and the unreachable case; a building_sim run
whose thermostat schedule reproduces the window keeps the heater
off before the start, on inside, off after the target, reaches
the comfort temperature at the target hour (20.0..21.6 C for the
office cold start) and consumes the expected energy (2.7..3.2
kWh); the switch glue compiles.

FR-17 Validation matrix. Ten configurations with different room
parameters (C 150 kJ/K..2.5 MJ/K, G 6..40 W/K, P 600..3000 W),
different initial interior temperatures (4..18 C) and different
exterior temperature evolutions (constant cold, warming morning,
warming day, cooling day, cold wave, frost drop, day cycle)
exercise the closed-loop activation: the heater is commanded
minute by minute from the recomputed preheat window, exactly as
the switch does. Acceptance: every configuration keeps the
heater off at the start, on just before the target, off after
it, first crosses the comfort temperature no earlier than the
target hour minus the margin minus 2 minutes and no later than
the target hour itself (the preheat starts on time: never so
early that comfort arrives before the margin window, never late
- the 2 minutes absorb the 60 s step discretization), reaches
the comfort temperature at the target hour within -1.5/+2.6 K
and consumes 0.5..2.5 times the planned lead energy (the actual
energy legitimately exceeds the plan when the room has decayed
below the planned trajectory before the window, which the
closed-loop controller compensates); the CLI runs the matrix
and exports the trajectories (--preheat-matrix, --csv).

FR-18 Auto-calibration (self-learning). The integration records
a rolling history of (time, room temperature, exterior
temperature, heater duty) at a one-minute cadence and, once per
day, refits the capacity and loss from that history with the
FR-12 least squares, guarded: a failed, unexcited or non-physical
fit keeps the previous model, and each parameter moves at most
by a factor 2 per daily update. The learned model replaces the
configured one for the lead time, the start time and the
activation duty; the configuration keeps providing the heater
power and the typical starting values (C 600 kJ/K, G 15 W/K),
so the first startup already anticipates. Acceptance: from a
blank history and the typical starting values, a ten-cycle
closed-loop simulation on three rooms with different true
parameters (C 250 kJ/K..2.5 MJ/K, G 10..40 W/K, comfort 18..21
C) following the daily schedule (comfort at 07:30, held to 08:15,
setback at comfort - 2 K during the day, comfort at 18:30, held
to 22:00, the maintained comfort - 2 K setback overnight,
FR-21) converges: every nightly refit
succeeds, the lead error on a fixed reference state falls under
5 % within 3 calibrations and stays there, the model in use is
strict (under 0.5 % error) within 4 startups, and from that
startup on comfort is crossed no later than the target and no
earlier than the margin plus 2 minutes at both targets; the
convergence speed (number of startups) is printed per case; the
CLI runs the cycles (--preheat-learn).

FR-19 Self-contained HTML report. The learning simulations of
FR-18 are viewable as one self-contained HTML page: per case
every simulated day is charted on one timeline with the desired
temperature (the daily schedule), the effective setpoint
(comfort held from the start of the preheat window and during
the hold segments, the reduced day and night setpoint at
comfort - 2 K, FR-21) and the measured room temperature, with
the exterior
temperature, the preheat windows and the two target hours as
context. Acceptance: the page carries no external resource
(styles and data inline, no network reference, it opens
standalone in any browser); the CLI writes it (--preheat-report
[path], default docs/preheat_learning_results.html); a unit test
regenerates it from the simulations and the output is
byte-identical to the committed file; a summary table lists the
convergence numbers of every case.

FR-20 Twenty-day stress suite over ten rooms. The learning
cycles of FR-18 extend to ten rooms with different true
parameters (C 250 kJ/K..2.5 MJ/K, G 8..40 W/K, P 1000..2500 W,
comfort 19..21 C) and different heater delivery dynamics: the
commanded power is filtered by a first-order ramp with a warm
time constant tau_warm (0 s for an electric radiator, 8..45 min
for hot-water radiators), a cooling time constant tau_cool (the
stored water keeps releasing heat after the command drops) and a
start delay (0..15 min, the water must reach the radiator
first); the calibration history still records the commanded
duty, so the refit absorbs the delivery lag as a capacity-loss
bias, exactly as the real integration would. The suite runs
twenty closed-loop days per room: days 1..10 at the exterior
profile of FR-18, then a progressive cold wave to a -10 C night
at day 15, then a progressive warm spell to a +10 C night at day
20; the offset is a cosine interpolation between those knots
(continuous slope, no on/off step, the coldest and warmest
nights are exactly -10 C and +10 C, days 1..10 unchanged).
Acceptance: every nightly refit stays physical (a failed or
non-physical fit keeps the previous model); every case
stabilizes within its own number of startups (recorded per
case); from its stabilization day on, comfort is crossed at
both targets within a per-case earliness tolerance before the
margin and a per-case lateness tolerance after the target (the
lagged heaters legitimately start earlier because their biased
learned model overestimates the lead, and the slowest ones run
a few minutes late on the mildest days, their lead learned on
a colder regime, FR-21), and the temperature at both target
hours stays within a per-case band around comfort (a lagged
radiator coasts above comfort after an early start); a
crossing counts only when the effective setpoint is comfort;
the exterior stress profile has unit tests (exact knots,
progressivity); the FR-19 page charts the twenty days of every
case on one timeline; the CLI runs the suite (--preheat-learn).

FR-21 Maintained night setback, in-window thermostat band and
committed preheat window. The daily schedule keeps a setpoint
at all times: comfort during the two hold segments, comfort
- 2 K everywhere else, night included, so the room never
decays free overnight (a free night crashes the temperature
and forces an oversized, overshooting morning preheat). The
controller follows a bang-bang band with a 0.5 K hysteresis at
the effective setpoint, and inside a preheat window the
effective setpoint is comfort: the heater cuts at comfort and
plateaus there instead of running full power until the target
hour (the former overshoot). A preheat window that has started
is committed: the controller keeps it open until its target
hour, so a nightly refit that moves the computed start cannot
close a running window and stall a lagged heater short of
comfort. Acceptance: the schedule setpoint has unit tests at
every segment boundary; the ten-room suite of FR-20 keeps its
acceptance (the tolerance bands above); the committed window
and the in-window band are the behaviour charted on the FR-19
page, stated in its legend and intro.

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
m3/h at the model level. Optimizer: RoomModel (c_j_per_k,
g_w_per_k, power_w) with derived equilibrium_rise_c and tau_s.
Validation matrix: MatrixConfig (id, C, G, P, t_init_c,
ext_t_series, comfort_c, target hour and minute, margin_min,
air_volume_m3); MatrixResult adds the minute comfort is first
reached (comfort_idx). Auto-calibration: history samples
(t_s, T, Text, heater duty) at a 60 s cadence; LearningConfig
(true room, exterior day profile, comfort, typical starting C
and G, margin, days); DayReport (per-cycle model in use and
learned, lead errors, comfort crossings, energy); DayTrace (the
per-minute arrays of one traced day: desired and effective
setpoint, measured temperature, exterior temperature, window
and heater state); HeaterSpec (label, tau_warm_s, tau_cool_s,
delay_s) with the all-zero electric default, HeaterState (power
currently delivered, remaining start delay) carried across
minutes and day boundaries; DayReport also carries the room
temperature at both target hours (t_at_morning_target,
t_at_evening_target); the committed preheat windows (FR-21) as
a map of target hour:minute to its target datetime, engaged
once and carried across minutes and day boundaries; and the
twenty-day stress offsets (0 C through day 10, a -10 C night at
day 15, a +10 C night at day 20, cosine interpolation in
between).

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

NFR-8 Pure core: the optimizer core (FR-10..FR-13, FR-18 pure
functions) imports nothing outside the standard library, and the
unit tests load it by file path without Home Assistant installed;
the HA glue (manifest, config flow, sensor, switch) is
syntax-checked only in this repository (no HA runtime dependency
in CI).

## Acceptance criteria summary

The six scenarios run and demonstrate FR-1..FR-7; the optimizer
core, calibration and activation pass FR-10..FR-12 and FR-16,
the building_sim comparisons of FR-15, the ten-configuration
validation matrix of FR-17, the auto-calibration cycles of FR-18, the self-contained HTML
report of FR-19 and the twenty-day stress suite of FR-20; the HA
component structure satisfies FR-14; the test
suite (unit + structural) is green on Python 3.14; the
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
- interactive dashboards: the HTML report of FR-19 is a static,
  self-contained page (no scripting, no framework)
- a running Home Assistant instance in CI: the HA glue is
  syntax-checked only; behavioural HA tests belong to a HA test
  harness, out of this repository
