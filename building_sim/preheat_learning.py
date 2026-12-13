"""Preheat auto-calibration cycles (FR-18): closed-loop simulated
days with a nightly refit of the room model from the recorded
history, starting from a blank history and typical values.

Daily schedule of every cycle: comfort reached at 07:30, held
until 08:15, setback at comfort - 2 K during the day, comfort
reached again at 18:30, held until 22:00, free decay overnight.
The controller is the learned model: preheat windows for both
targets recomputed every minute, plus bang-bang holds; every
night the model is refit from the day's samples (FR-12 least
squares) with the FR-18 guards (failed fit keeps the previous
model, each parameter moves at most by a factor 2).

The optimizer core is loaded by file path because the HA package
__init__ imports homeassistant while the core does not (NFR-8).

run_cycles_traced() additionally returns the per-minute arrays of
the requested days (desired setpoint, effective setpoint, measured
temperature, heater and window state) for the FR-19 HTML report.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta

from .model import (
    Building,
    Exterior,
    Heater,
    Interface,
    Volume,
)
from .simulate import Simulation

_CORE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "custom_components",
    "preheat_optimizer",
    "core.py",
)


def _load_core():
    """Load the pure optimizer core by file path (NFR-8)."""
    spec = importlib.util.spec_from_file_location(
        "preheat_core_learning", _CORE_PATH
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


core = _load_core()

DT_S = 60.0
X_G_PER_KG = 4.0
MAX_DRIFT = 2.0
HYSTERESIS_K = 0.5
DAY_S = 86_400.0
DAY_SETBACK_K = 2.0
REFERENCE_EXT_C = 5.0
REFERENCE_SPAN_K = 10.0

MORNING_H, MORNING_MIN = 7, 30
MORNING_HOLD_END_H, MORNING_HOLD_END_MIN = 8, 15
EVENING_H, EVENING_MIN = 18, 30
EVENING_HOLD_END_H, EVENING_HOLD_END_MIN = 22, 0


@dataclass
class LearningConfig:
    """One learning case: the true room, the exterior day profile
    and the typical starting model."""

    id: str
    c_j_per_k: float
    g_w_per_k: float
    power_w: float
    ext_day_series: list[tuple[float, float]]
    comfort_c: float
    initial_c_j_per_k: float
    initial_g_w_per_k: float
    margin_min: float = 10.0
    days: int = 10
    air_volume_m3: float = 40.0

    def exterior_series(self) -> list[tuple[float, float]]:
        """The day profile tiled over the full horizon."""
        series: list[tuple[float, float]] = []
        for day in range(self.days):
            for t_s, temp_c in self.ext_day_series:
                series.append((day * DAY_S + t_s, temp_c))
        series.append(
            (self.days * DAY_S, self.ext_day_series[0][1])
        )
        return series

    def reference_lead_s(self, model) -> float:
        """Lead on the fixed reference state (comfort - 10 K to
        comfort at 5 C exterior)."""
        return core.lead_time_s(
            model,
            self.comfort_c - REFERENCE_SPAN_K,
            self.comfort_c,
            REFERENCE_EXT_C,
        )


@dataclass
class DayReport:
    """One simulated day and its nightly calibration outcome."""

    day: int
    calib_ok: bool
    c_used: float
    g_used: float
    lead_err_used_pct: float
    c_learned: float
    g_learned: float
    lead_err_learned_pct: float
    morning_cross_min: int | None
    evening_cross_min: int | None
    t_at_morning_target: float
    energy_kwh: float

    def summary_line(self) -> str:
        """One-line summary for reports and CI logs."""
        morning = (
            f"{self.morning_cross_min} min"
            if self.morning_cross_min is not None
            else "none"
        )
        evening = (
            f"{self.evening_cross_min} min"
            if self.evening_cross_min is not None
            else "none"
        )
        return (
            f"day {self.day}: model C={self.c_used / 1000.0:g} kJ/K"
            f" G={self.g_used:g} W/K"
            f" (lead err {self.lead_err_used_pct:+.1f} %),"
            f" comfort at {morning} / {evening},"
            f" T@07:30={self.t_at_morning_target:.2f} C,"
            f" {self.energy_kwh:.2f} kWh,"
            f" calib {'ok' if self.calib_ok else 'FAILED'}"
            f" -> C={self.c_learned / 1000.0:g} kJ/K"
            f" G={self.g_learned:g} W/K"
            f" (lead err {self.lead_err_learned_pct:+.1f} %)"
        )


def _minute_of_day(now: datetime) -> int:
    return now.hour * 60 + now.minute


def _next_occurrence(now: datetime, hour: int,
                     minute: int) -> datetime:
    """Next occurrence of hour:minute at or after now."""
    target = now.replace(hour=hour, minute=minute,
                         second=0, microsecond=0)
    if target < now:
        target += timedelta(days=1)
    return target


def _hold_setpoint(minute_of_day: int,
                   comfort_c: float) -> float | None:
    """Setpoint of the active hold segment, None when free."""
    morning = MORNING_H * 60 + MORNING_MIN
    morning_end = (MORNING_HOLD_END_H * 60
                   + MORNING_HOLD_END_MIN)
    evening = EVENING_H * 60 + EVENING_MIN
    evening_end = (EVENING_HOLD_END_H * 60
                   + EVENING_HOLD_END_MIN)
    if morning <= minute_of_day < morning_end:
        return comfort_c
    if morning_end <= minute_of_day < evening:
        return comfort_c - DAY_SETBACK_K
    if evening <= minute_of_day < evening_end:
        return comfort_c
    return None


def run_cycles(config: LearningConfig) -> list[DayReport]:
    """Simulate config.days closed-loop days, refitting the model
    every night from the day's history (FR-18)."""
    reports, _ = _cycles_impl(config, ())
    return reports


def run_cycles_traced(
    config: LearningConfig, trace_days
) -> tuple[list[DayReport], dict[int, DayTrace]]:
    """Same closed-loop simulation as run_cycles, also returning
    the per-minute trace of the requested days: (reports,
    {day: DayTrace}) for the HTML report (FR-19)."""
    return _cycles_impl(config, tuple(sorted(trace_days)))


@dataclass
class DaySim:
    """One simulated day: the samples for the nightly refit and
    the per-minute arrays the report plots."""

    samples: list[tuple[float, float, float, float]]
    temps: list[float]
    duty: list[bool]
    in_window: list[bool]
    desired_c: list[float | None]
    effective_c: list[float | None]
    exterior_c: list[float]
    start_temp_c: float
    morning_cross: int | None
    evening_cross: int | None


@dataclass
class DayTrace:
    """The per-minute arrays of one traced day (FR-19 report)."""

    day: int
    c_used: float
    g_used: float
    comfort_c: float
    start_temp_c: float
    temps: list[float]
    duty: list[bool]
    in_window: list[bool]
    desired_c: list[float | None]
    effective_c: list[float | None]
    exterior_c: list[float]


def _simulate_day(
    config: LearningConfig,
    model,
    day: int,
    start_temp_c: float,
    start_on: bool,
    exterior,
    building,
    sim,
    ext_series,
    heater,
    volume,
) -> tuple[DaySim, bool]:
    """One minute-stepped closed-loop day with the given model;
    returns the day arrays and the heater state at day end."""
    base = datetime(2026, 12, 14)
    steps_per_day = int(DAY_S // DT_S)
    margin_s = config.margin_min * 60.0
    samples: list[tuple[float, float, float, float]] = []
    temps: list[float] = []
    duty: list[bool] = []
    in_window: list[bool] = []
    desired_out: list[float | None] = []
    effective_out: list[float | None] = []
    exterior_out: list[float] = []
    duty_sum = 0
    morning_cross: int | None = None
    evening_cross: int | None = None
    temp = start_temp_c
    prev_on = start_on
    prev_temp = temp
    for step in range(steps_per_day):
        t = (day - 1) * DAY_S + step * DT_S
        now = base + timedelta(seconds=t)
        ext_now = exterior.t_at(t)
        window_on = False
        for hour, minute in ((MORNING_H, MORNING_MIN),
                             (EVENING_H, EVENING_MIN)):
            window = core.preheat_window(
                model,
                _next_occurrence(now, hour, minute),
                config.comfort_c, temp, ext_now, margin_s,
            )
            if core.should_heat(window, now):
                window_on = True
                break
        on = window_on
        setpoint = _hold_setpoint(
            _minute_of_day(now), config.comfort_c
        )
        if not on and setpoint is not None:
            on = core.hold_duty(
                setpoint, temp, HYSTERESIS_K, prev_on
            )
        heater.on = on
        # A one-step run() restarts its clock at 0 and re-reads
        # t_init_c: carry the room state through t_init_c and
        # shift the exterior series so chunk-time 0 maps to
        # global time t.
        volume.t_init_c = temp
        building.exterior.t_series = [
            (t0 - t, value) for t0, value in ext_series
        ]
        result = sim.run()
        new_temp = result.temps["room"][0]
        samples.append(
            (t, temp, ext_now, 1.0 if on else 0.0)
        )
        temps.append(new_temp)
        duty.append(bool(on))
        in_window.append(window_on)
        desired_out.append(setpoint)
        effective_out.append(
            config.comfort_c if window_on else setpoint
        )
        exterior_out.append(ext_now)
        duty_sum += 1 if on else 0
        if prev_temp < config.comfort_c <= new_temp:
            cross = step + 1
            if cross < 15 * 60:
                if morning_cross is None:
                    morning_cross = cross
            elif evening_cross is None:
                evening_cross = cross
        prev_temp = new_temp
        prev_on = on
        # Carry the room state into the next minute (the
        # one-step run() re-reads t_init_c; without this the
        # room resets to the day's initial temperature and
        # every calibration residual collapses to zero).
        temp = new_temp
    return (
        DaySim(
            samples=samples,
            temps=temps,
            duty=duty,
            in_window=in_window,
            desired_c=desired_out,
            effective_c=effective_out,
            exterior_c=exterior_out,
            start_temp_c=start_temp_c,
            morning_cross=morning_cross,
            evening_cross=evening_cross,
        ),
        prev_on,
    )


def _cycles_impl(
    config: LearningConfig, trace_days
) -> tuple[list[DayReport], dict[int, DayTrace]]:
    """The shared core of run_cycles and run_cycles_traced."""
    ext_series = config.exterior_series()
    exterior = Exterior(
        t_series=list(ext_series),
        x_series=[(0.0, X_G_PER_KG),
                  (config.days * DAY_S, X_G_PER_KG)],
    )
    # The controller reads the pristine series; the building gets
    # its own object, shifted step by step in the loop below.
    building = Building(
        volumes=[
            Volume(
                id="room",
                c_j_per_k=config.c_j_per_k,
                air_volume_m3=config.air_volume_m3,
                t_init_c=config.comfort_c,
                x_init_g_per_kg=X_G_PER_KG,
            )
        ],
        interfaces=[
            Interface(
                id="ext_wall",
                volume_a="room",
                volume_b=None,
                g_closed_w_per_k=config.g_w_per_k,
                g_open_w_per_k=config.g_w_per_k,
            )
        ],
        heaters=[Heater(id="h", volume="room",
                        power_w=config.power_w)],
        exterior=Exterior(
            t_series=list(ext_series),
            x_series=[(0.0, X_G_PER_KG),
                      (config.days * DAY_S, X_G_PER_KG)],
        ),
    )
    true_model = core.RoomModel(
        c_j_per_k=config.c_j_per_k,
        g_w_per_k=config.g_w_per_k,
        power_w=config.power_w,
    )
    learned = core.RoomModel(
        c_j_per_k=config.initial_c_j_per_k,
        g_w_per_k=config.initial_g_w_per_k,
        power_w=config.power_w,
    )
    lead_true_s = config.reference_lead_s(true_model)

    heater = building.heaters[0]
    volume = building.volumes[0]
    sim = Simulation(building, dt_s=DT_S, duration_s=DT_S)
    reports: list[DayReport] = []
    traces: dict[int, DayTrace] = {}
    temp = config.comfort_c
    prev_on = False
    for day in range(1, config.days + 1):
        day_sim, prev_on = _simulate_day(
            config, learned, day, temp, prev_on, exterior,
            building, sim, ext_series, heater, volume,
        )
        temp = day_sim.temps[-1]
        # Night: refit from the day's samples, guarded (FR-18).
        calib_ok = True
        try:
            core.calibrate(day_sim.samples, config.power_w)
        except ValueError:
            calib_ok = False
        model_used = learned
        learned = core.learn_model(
            day_sim.samples, config.power_w, learned, MAX_DRIFT
        )
        lead_used = config.reference_lead_s(model_used)
        lead_learned = config.reference_lead_s(learned)
        reports.append(
            DayReport(
                day=day,
                calib_ok=calib_ok,
                c_used=model_used.c_j_per_k,
                g_used=model_used.g_w_per_k,
                lead_err_used_pct=(
                    100.0 * (lead_used - lead_true_s) / lead_true_s
                ),
                c_learned=learned.c_j_per_k,
                g_learned=learned.g_w_per_k,
                lead_err_learned_pct=(
                    100.0
                    * (lead_learned - lead_true_s) / lead_true_s
                ),
                morning_cross_min=day_sim.morning_cross,
                evening_cross_min=day_sim.evening_cross,
                t_at_morning_target=(
                    day_sim.temps[MORNING_H * 60 + MORNING_MIN - 1]
                ),
                energy_kwh=(
                    config.power_w * DT_S * sum(day_sim.duty)
                    / 3_600_000.0
                ),
            )
        )
        if day in trace_days:
            traces[day] = DayTrace(
                day=day,
                c_used=model_used.c_j_per_k,
                g_used=model_used.g_w_per_k,
                comfort_c=config.comfort_c,
                start_temp_c=day_sim.start_temp_c,
                temps=day_sim.temps,
                duty=day_sim.duty,
                in_window=day_sim.in_window,
                desired_c=day_sim.desired_c,
                effective_c=day_sim.effective_c,
                exterior_c=day_sim.exterior_c,
            )
    return reports, traces


def default_learning_configs() -> list[LearningConfig]:
    """Three learning cases: rooms from 2 to 4 times the typical
    capacity or loss, cold to mild exterior profiles, all starting
    from the typical values (blank history)."""
    typical_c = 600_000.0
    typical_g = 15.0
    return [
        LearningConfig(
            id="office_like",
            c_j_per_k=900_000.0, g_w_per_k=24.0, power_w=1800.0,
            ext_day_series=[
                (0.0, 3.0), (21600.0, 2.0), (32400.0, 4.0),
                (43200.0, 6.0), (54000.0, 8.0), (64800.0, 6.0),
                (75600.0, 4.0),
            ],
            comfort_c=20.0,
            initial_c_j_per_k=typical_c,
            initial_g_w_per_k=typical_g,
        ),
        LearningConfig(
            id="small_shop",
            c_j_per_k=250_000.0, g_w_per_k=10.0, power_w=800.0,
            ext_day_series=[
                (0.0, -2.0), (21600.0, -4.0), (32400.0, -1.0),
                (43200.0, 2.0), (54000.0, 3.0), (64800.0, 1.0),
                (75600.0, -1.0),
            ],
            comfort_c=19.0,
            initial_c_j_per_k=typical_c,
            initial_g_w_per_k=typical_g,
        ),
        LearningConfig(
            id="big_hall",
            c_j_per_k=2_500_000.0, g_w_per_k=40.0,
            power_w=3000.0,
            ext_day_series=[
                (0.0, 6.0), (21600.0, 5.0), (43200.0, 8.0),
                (64800.0, 7.0),
            ],
            comfort_c=18.0,
            initial_c_j_per_k=typical_c,
            initial_g_w_per_k=typical_g,
            air_volume_m3=200.0,
        ),
    ]
