# Algorithm notes

The equations, the constants and the assumptions behind them.
Everything here is implemented in `building_sim/physics.py` and
`building_sim/simulate.py`; the DPE mapping is in
`building_sim/audit_import.py`.

## Integration

Explicit Euler with a fixed step dt (60 s in the office
scenarios, 30 s in the humidity scenario):

    T(t+dt) = T(t) + dt * P(t) / C
    x(t+dt) = x(t) + dt * dx/dt

P(t) sums the heater power, the solar gains, the conductive
flows g*(T_other - T) of every interface and nothing else. The
state is the temperature and humidity ratio per volume. dt must
stay well below the smallest time constant C/g of the model; the
scenarios were checked for dt-stability (halving dt changes the
36 h office energy by less than 1 %).

## Interface blending (FR-2)

An interface carries a closed and an open value for the
conductance g (W/K) and the air flow q (m3/h). With the open
fraction s in 0..1:

    g(s) = g_closed + s * (g_open - g_closed)
    q(s) = q_closed + s * (q_open - q_closed)   [converted to m3/s]

The humidity transport through an interface is q/V * (x_other -
x), with V the air volume of the volume being updated.

## Saturation and humidity ratio (FR-5)

Alduchov-Eskridge coefficients of the Magnus form:

    es(T) = 610.94 * exp(17.625*T / (T + 243.04))   [Pa]

accuracy about 0.3 % over the building range (-40..+50 C). The
humidity ratio (g/kg) at standard pressure p = 101325 Pa:

    x = 1000 * 0.622 * e / (p - e)   with e = RH * es(T)

and the inverse for the sensors:

    e = (x/1000) * p / (0.622 + x/1000),  RH = e / es(T)

The air mass holding x is 1.2 kg/m3 (AIR_DENSITY).

## Solar geometry (FR-3)

Simplified solar position for the latitude lat, the day of
the year d and the local hour h:

    declination = 23.44 * sin(2*pi*(284+d)/365)   [deg, Cooper]
    hour angle   = 15 * (h - 12)                  [deg]
    sin(alt)     = sin(lat) sin(dec) + cos(lat) cos(dec) cos(H)
    azimuth      = acos((sin(dec) - sin(alt) sin(lat))
                        / (cos(alt) cos(lat)))
                  measured from North, clockwise; 360 - az in the
                  afternoon

Flat horizon, no refraction: good enough for wall-level gains,
not for shading masks or sunrise timing to the minute.

Beam irradiance with the Meinel air-mass attenuation:

    DNI = 1353 * 0.7**(AM**0.678) * clearness
    AM  = 1 / sin(alt)

On a vertical wall facing plane_azimuth:

    beam    = DNI * max(0, cos(alt) * cos(az - plane_azimuth))
    diffuse = 0.1 * 1361 * sin(alt)
    plane   = beam + 0.5 * diffuse

The gain entering the volume is plane * surface * g_value *
shade_factor. The clearness factor (0..1) scales the beam only.

## Discrete control (FR-4, FR-6)

Per step, in order: events, then sensor sampling at interval
multiples, then thermostats acting on the last sample, then power
flows, then the Euler step. A thermostat switches its heater on
when sampled < setpoint - hysteresis/2 and off when sampled >
setpoint + hysteresis/2. The one-step delay between the physical
temperature and the acted-upon sample is the point of FR-6: it is
what makes the fixed-start office arrive cold at 09:15.

## Moisture balance (FR-5)

    dx/dt = source/(3600 * 1.2 * V)
          + sum over interfaces: q/V * (x_other - x)

No condensation sink: in a cold unheated volume with a source,
the relative humidity can exceed 100 % (supersaturation). This is
a documented out-of-scope limitation, not a bug.

## DPE import mapping (FR-9, best effort)

- every element carrying u_value and surface contributes
  u*surface to the envelope UA
- orientation 1..8 maps to azimuth 0, 45, 90, ..., 315 deg
  (N, NE, E, SE, S, SO, O, NO clockwise). This mapping is an
  ASSUMPTION: it matches the common French audit convention but
  the standard does not fix the clockwise order unambiguously.
  Every mapped element is reported in the warnings.
- baie elements become apertures; sw maps to the glazing g_value
  (default 0.6 when absent)
- capacity: 400 kJ/K per m2 of habitable surface, envelope
  surface as the fallback (warned)
- exterior: constant 7 C / 6 g/kg default (warned); no heater,
  sensor or thermostat is created

## Preheat optimizer (FR-10..FR-15)

One heated room as a first-order system:

    C*dT/dt = P - G*(T - Text)
    eq  = Text + P/G        (equilibrium at full power)
    tau = C/G              (time constant)
    T(t) = eq + (T0 - eq) * exp(-t/tau)

Lead time to comfort Tc (T0 < Tc < eq):

    lead = tau * ln((T0 - eq)/(Tc - eq))

0.0 when T0 >= Tc, undefined (None) when eq <= Tc. The heater
start for a target datetime is target - lead - margin, rolled
back over midnight.

Activation (FR-16): the heating window is (start, target) with a
closed start and an open end; the heater duty is on inside the
window, off outside it; an unreachable target yields no window
and the heater stays off. Validation protocol: a building_sim run
whose thermostat setpoint schedule (window_start, target, boost
setpoint; 0 outside) reproduces the window must show the heater
off before the start, on inside, off after the target, and the
comfort temperature at the target hour; the Euler lag (dt well
below C/g) is absorbed by the margin.

Validation matrix (FR-17): ten configurations span the room sizes
and climates (C 150 kJ/K..2.5 MJ/K, G 6..40 W/K, P 600..3000 W,
initial interior 4..18 C, targets 06:45..10:30). Each is
simulated closed-loop, minute by minute: the window is recomputed
from the current room and exterior temperatures and the heater
follows should_heat, which is what the HA switch does. Because the
plan is recomputed instead of frozen, the pre-window decay of the
room is absorbed: the switch-on happens when the recomputed start
crosses the current time. The recomputation tracks the trajectory
that crosses comfort at target minus margin: a room running ahead
of the plan sees its recomputed window start fall after the
current time and the heater pauses, a room running behind keeps
the start in the past and the heater stays on. The crossing of
the comfort temperature is therefore pinned just before the
target; the acceptance bounds it to target - margin - 2 min ..
target (the 2 minutes absorb the 60 s step discretization and
the one-step Euler lag), which is the on-time contract: never
late, never earlier than the margin allows. Once comfort is
crossed, the lead is 0, the recomputed start stays at target -
margin and the heater keeps running until the target hour, so
the margin surfaces as an overshoot of at most P*margin/C plus
the one-step Euler lag; the acceptance band is comfort
-1.5/+2.6 K. The matrix runs from the CLI (--preheat-matrix,
--csv exports the trajectories).

Calibration fits C and G by 2x2 least squares on the
forward-Euler residual of a recorded history (samples
(t_k, T_k, Text_k, on_k) at constant cadence h):

    T[k+1] - T[k] = (1/C)*x1 + (G/C)*x2
    x1 = P*on_k*h,  x2 = (Text_k - T_k)*h

The normal equations are solved in closed form; a degenerate
determinant (heater always on or always off), fewer than three
intervals, or a non-physical fit (1/C <= 0 or G/C <= 0) raises
ValueError.

Validation protocol (FR-15): the analytic lead is compared to a
building_sim cold start with the same C, G, P and a thermostat
forced always on (setpoint above every reachable temperature),
asserting the simulated crossing of Tc within 2 % (Euler lag);
the calibration is compared to a building_sim thermostat-cycling
run (setpoint 18 C, hysteresis 1 K, 60 s sensor), asserting
recovery of C and G within 1 % (the residual equation is exactly
the simulator's Euler step).

## Auto-calibration (FR-18)

The learner appends one sample per minute (time, room
temperature, exterior temperature, heater duty) and refits C and
G nightly on the last day of samples with the FR-12 residual,
which is exactly the simulator's Euler step when only the heater
and the exterior interface act on the room. Guards: a ValueError
(too short, unsorted, unexcited, non-physical) keeps the previous
model, and each parameter moves at most by a factor 2 per daily
update, so one bad day cannot throw the model away and a very
wrong typical start converges over a few days instead of jumping.

The hold duty of the daily schedule is a bang-bang band: on
below setpoint - h/2, off above setpoint + h/2, the previous
state inside the band (core.hold_duty). The validation schedule
runs two preheat targets a day (comfort at 07:30 and 18:30) plus
three holds (comfort to 08:15, comfort - 2 K during the day,
comfort to 22:00), then the maintained comfort - 2 K setback
overnight (FR-21): the room never decays free, the night is
regulated like the rest of the day. The holds both answer
the occupancy question and excite the fit (the heater must be
on and off inside the calibration window for the determinant to
be non-degenerate); the night setback cycles the heater around
comfort - 2 K, which dominates the sample count of a lagged
radiator and amplifies the commanded-duty bias below.

Two FR-21 controller rules complete the schedule:

- inside a preheat window the effective setpoint is comfort, so
  the same bang-bang band cuts the heater at comfort + h/2 and
  the room plateaus at comfort instead of running full power
  until the target hour (the former overshoot); outside a
  window the effective setpoint is the schedule setpoint;
- a preheat window that has started is committed: the engaged
  map keeps the (target hour:minute, target datetime) pair
  until the target, so a nightly refit that moves the computed
  start cannot close a running window mid-preheat and stall a
  lagged heater short of comfort (the recomputed start moves
  with the rising room).

A comfort crossing counts only when the effective setpoint is
comfort (window or hold): a night-maintenance pulse can coast a
lagged radiator through comfort on a mild night without any
preheat running.

Convergence dynamics: the first startup runs on the typical
model and can cross comfort late (optimistic model: too high an
equilibrium or too short a time constant) or early (pessimistic
model); the holds catch a late morning up to comfort within
their segment. The first nightly refit already fits the exact
Euler residuals of the day, so the remaining error comes from
the drift clamp: with the typical start (C 600 kJ/K, G 15 W/K),
one calibration converges a room within a factor 2 of typical,
two or three the rooms further away. From the first strict
startup (under 0.5 % lead error on the fixed reference state,
comfort - 10 K to comfort at 5 C exterior) the crossings behave
exactly like the FR-17 matrix: comfort crossed at target -
margin, never late, never more than the margin early. The number
of startups is the convergence metric, printed per case by the
CLI (--preheat-learn).

In Home Assistant the sensor records the samples (one per
minute, heater duty from the configured heater entity), the
nightly refit at 23:00 stores the learned model in hass.data and
the switch prefers it over the configured one; the configured
capacity and loss remain the starting point and the fallback.

## Heater delivery dynamics (FR-20)

The commanded power is not the delivered power. Each room
carries a HeaterSpec (tau_warm_s, tau_cool_s, delay_s) and the
simulator advances a HeaterState one minute (dt) at a time:

- on edge (commanded on after off): the start delay is armed,
  delay_left = delay_s; during the delay the delivered power
  keeps decaying with tau_cool (or drops to zero for an
  electric radiator, tau_cool = 0);
- past the delay, commanded on, the power follows the
  first-order ramp toward the nominal power P:
  p(t+dt) = P - (P - p(t)) * exp(-dt / tau_warm);
- commanded off (or delay armed then released), the stored
  heat decays: p(t+dt) = p(t) * exp(-dt / tau_cool),
  and a tau of zero is exact: an electric radiator steps to
  full power and to zero within the minute.

The state crosses the day boundaries (a radiator still releases
its stored heat at midnight) and the energy integrates the
delivered power, not the commanded duty. The calibration
history, however, still records the commanded duty, exactly as
the HA integration does: the nightly refit therefore absorbs the
delivery lag as a biased capacity-loss pair (an apparent
under-capacity), which is the honest outcome of calibrating on
commands instead of delivery; the guard rails (factor 2 per
day, physicality) keep that bias bounded, and the resulting
pessimistic model starts the lagged heaters early rather than
late. With the maintained night setback (FR-21) the bias grows
further than under a free night: the setback cycling dominates
the history of a slow radiator (short on pulses, long tails),
so the refit sees even less apparent capacity. Two honest
consequences survive the guards: an early start on the coldest
nights, whose stored heat coasts the room up to a few K above
comfort before the radiator decays, and on the mildest days a
few minutes of lateness for the slowest radiators, their lead
having been learned on a colder regime.

## Exterior stress profile (FR-20)

The FR-18 exterior day profile repeats unchanged for days
1..10 (offset 0, added as x + 0.0 so the FR-18 numerics stay
bit-identical). From day 10 the whole daily profile is shifted
by an offset that eases between three knots: 0 C at day 10,
-10 C at day 15 (coldest night), +10 C at day 20 (warmest
night). Writing b the night minimum of the unshifted profile
and w(d; d0, d1) = (1 - cos(pi * (d - d0) / (d1 - d0))) / 2
the raised-cosine weight (0 at d0, 1 at d1):

offset(d) = 0 for d <= 10;
offset(d) = w(d; 10, 15) * (-10 - b) for 10 < d <= 15;
offset(d) = (-10 - b) + w(d; 15, 20) * (10 - (-10))
           = (-10 - b) + 20 * w(d; 15, 20) for 15 < d <= 20.

The derivative vanishes at every knot, so the evolution is
progressive, never an on/off step, and the daily minimum lands
exactly on -10 C at day 15 and +10 C at day 20.

## Known limitations

- no radiation exchange between interior volumes (only the
  conductive interface term)
- no wind-driven infiltration: q is a schedule/state property
- no thermal stratification within a volume
- the Euler step is first order; keep dt well below C/g
