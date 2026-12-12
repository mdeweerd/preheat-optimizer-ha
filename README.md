# preheat-optimizer-ha

Home Assistant preheat optimizer for the Ynamics office: reach
comfort exactly at the target hour at minimum energy.

Status: the optimizer itself (lead-time computation, Home
Assistant integration) is being rebuilt after an environment
reset. The current tree is its test environment, complete and
verified: a multi-volume building thermal simulator that
reproduces the office in accelerated time, so the optimizer is
tested against a full heating curve in seconds instead of waiting
for real days. The simulator package is `building_sim`; the
optimizer will land in its own directories on top of it.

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

No dependencies; Python 3.10 or newer.

    python3 -m building_sim.run --list
    python3 -m building_sim.run --scenario office_fixed_start
    python3 -m building_sim.run --scenario solar_shutters_day --csv out.csv

Import your own building:

    python3 -m building_sim.run --json scenarios/two_rooms.json
    python3 -m building_sim.run --custom-xml my_building.xml
    python3 -m building_sim.run --dpe-xml audit_dpe.xml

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
