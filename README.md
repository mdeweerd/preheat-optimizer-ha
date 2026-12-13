# preheat-optimizer-ha

Home Assistant preheat optimizer for the Ynamics office: reach
comfort exactly at the target hour at minimum energy.

Status: complete. The tree carries both halves: the test
environment (a multi-volume building thermal simulator,
`building_sim`, that reproduces the office in accelerated time so
strategies are tested in seconds instead of real days) and the
rebuilt optimizer (`custom_components/preheat_optimizer`): a
pure-stdlib core that computes the radiator lead time, calibrated
and validated against the simulator, plus the Home Assistant
integration (config flow and lead-time sensor).

## The optimizer

- `core.py` models the room as C*dT/dt = P - G*(T - Text):
  analytic response, lead time to comfort (0 when already warm,
  unreachable when the equilibrium is too low), heater start time
  with a safety margin and midnight rollover, least-squares
  calibration of C and G from a recorded history (time, room and
  exterior temperatures, heater duty; malformed or unexcited
  histories raise ValueError), a hold duty (bang-bang band with
  the previous state inside) and a guarded nightly refit
  (`learn_model`: a failed fit keeps the previous model, each
  parameter moves at most x2 per day)
- validated against the simulator: the analytic lead matches a
  simulated cold start within 2 % (about 2.0 h for the office,
  5 -> 20 C at 1375 W, C = 600 kJ/K, G = 15 W/K), the calibration
  recovers C and G from a simulated thermostat-cycling history
  within 1 %, and the activation (heater off before the window
  start, on inside, comfort at the target hour, 2.7..3.2 kWh)
  is proven on a simulated run whose thermostat schedule
  reproduces the window
- ten-configuration validation matrix (`python3 -m
  building_sim.run --preheat-matrix`): rooms from 150 kJ/K to
  2.5 MJ/K, initial interior temperatures 4..18 C, exterior
  evolutions from a constant cold night to a cold wave, a warming
  morning, a frost drop and a full day cycle; each simulated
  closed-loop (window recomputed and heater commanded every
  minute, like the switch), comfort reached at the target hour
  within -1.5/+2.6 K and first crossed between the target minus
  the margin (plus a 2-minute tolerance) and the target itself:
  the preheat starts on time, never too early, never late;
  `--csv` exports every trajectory
- auto-calibration (FR-18, `python3 -m building_sim.run
  --preheat-learn`): the integration starts from typical values
  (C = 600 kJ/K, G = 15 W/K) so the first startup still
  anticipates, then learns its room from a one-minute rolling
  history with a guarded nightly refit at 23:00; ten-cycle
  closed-loop simulations with a daily schedule (comfort at
  07:30 held to 08:15, setback at comfort - 2 K, comfort again at
  18:30, the maintained comfort - 2 K setback overnight, FR-21)
  show the lead error drops below 5 % within 3
  calibrations and below 0.5 % within 4 startups for every
  simulated room (250 kJ/K to 2.5 MJ/K), and comfort keeps
  crossing on time at both targets from the first converged day
- maintained night setback, in-window thermostat band and
  committed preheat window (FR-21): the schedule keeps a
  setpoint at all times (comfort - 2 K at night, so the room
  never decays free), inside a preheat window the heater
  follows the same bang-bang band at comfort and plateaus
  there instead of overshooting, and a started window runs to
  its target hour: a nightly refit cannot close a running
  preheat and stall a lagged radiator short of comfort
- twenty-day stress suite over ten rooms (FR-20): the same
  learning loop over ten rooms from an office to a glass
  veranda, including hot-water radiators with a warm-up time
  constant, stored-heat release after the command drops and a
  start delay (the water must reach the radiator first), while
  the exterior night drifts progressively to -10 C at day 15
  then +10 C at day 20 (raised-cosine knots, no on/off step);
  the electric rooms converge exactly like FR-18, the lagged
  heaters stay within their guarded bounds: early starts on the
  coldest nights (stored heat coasts above comfort) and, for
  the slowest radiators, a few minutes late on the mildest
  days, both within per-case tolerances
- self-contained HTML report (FR-19, `python3 -m
  building_sim.run --preheat-report [file]`): the learning
  simulations as one static page that opens in any browser with
  no external resources, per room the whole simulated span
  charted on one timeline with the desired temperature, the
  effective setpoint (comfort in the windows and holds, the
  maintained comfort - 2 K setback otherwise, night included)
  and the measured room temperature,
  with the preheat windows and target hours marked; the
  committed docs/preheat_learning_results.html regenerates
  byte-identically, enforced by a unit test
- Home Assistant integration: config flow (heater entity, room and
  exterior temperature sensors, target time, comfort temperature,
  power, capacity, loss, margin), options flow, a sensor entity
  reporting the lead time in minutes with the start and target
  datetimes as attributes, and a control switch that commands the
  heater on during the preheat window and off outside it
  (recomputed on tracked temperature changes and every minute);
  the sensor records one temperature sample per minute and
  refits the model nightly, the switch prefers the learned model
  over the configured typical values; the glue is syntax-checked
  here, behavioural HA tests stay out of this repository

## What the test environment models

- volumes with a thermal capacity (structure + air share) and an
  air humidity capacity
- interfaces with an open fraction (0..1): conductance and air flow
  are linear blends of the closed and open values (door ajar,
  window open 30 minutes)
- solar gains: sun altitude/azimuth from day-of-year, hour and
  latitude; beam irradiance with the Meinel air-mass attenuation;
  diffuse share; shade states (open/half/closed) per aperture
- on/off heaters controlled by bang-bang thermostats with
  hysteresis and a setpoint schedule
- discrete sensors with a sampling interval: a thermostat acts on
  the last SAMPLE of its sensor, not on the continuous temperature
- moisture sources (g/h), air-exchange humidity transport,
  humidity sensors reporting relative humidity
- scheduled events: interface open fraction, shade state, setpoint

## Install and run

No dependencies; Python 3.14.2 or newer (the range supported by
Home Assistant 2026.12, the target of the component).

    python3 -m building_sim.run --list
    python3 -m building_sim.run --scenario office_fixed_start
    python3 -m building_sim.run --scenario solar_shutters_day --csv out.csv

Import your own building:

    python3 -m building_sim.run --json scenarios/two_rooms.json
    python3 -m building_sim.run --custom-xml my_building.xml
    python3 -m building_sim.run --dpe-xml audit_dpe.xml

Open the learning results page in a browser:

    python3 -m building_sim.run --preheat-report results.html

The custom XML schema is documented in
`building_sim/audit_import.py` and `docs/ALGORITHM.md`. The DPE
import is a best-effort single-volume aggregation and returns its
assumptions as warnings.

## Scenarios

| name | effect demonstrated |
| ---- | ---- |
| `office_fixed_start` | Bezons office, boost at a fixed 09:15 slot |
| `office_optimal_start` | same office, boost at 07:30: warm at arrival, quantified extra kWh |
| `window_open_winter` | window open 30 min while heating: wasted kWh |
| `door_coupling` | interior door open: the unheated room rides along |
| `solar_shutters_day` | south room, shutters open/half/closed, free kWh |
| `humidity_bathroom` | bathroom moisture source flushed by the window |

## Development

One command runs everything CI runs:

    bash build.sh            # harness, unit tests, ruff/pre-commit if installed
    bash build.sh --py-only  # harness + unit tests only

- `tools/building_sim_check/harness.py`: structural checks
  (MANIFEST.md coverage, required files, JSON validity, Python
  compilation) with a built-in selftest
- `tests/`: stdlib `unittest` suite; run with
  `python3 -m unittest discover -s tests`
- CI: GitLab (`.gitlab-ci.yml`, jobs in `.ci/`) and the GitHub
  mirror (`.github/workflows/`)
- docs: `docs/SPECIFICATION.md` (numbered requirements),
  `docs/ALGORITHM.md` (equations and assumptions)

## Limitations

- no condensation: relative humidity can exceed 100 % in cold
  unheated volumes (documented out of scope)
- the DPE orientation mapping (1..8 = N..NW clockwise) is an
  assumption, reported in the import warnings
- bang-bang thermostats only; no PID, no weather files

## License

MIT, see LICENSE.
