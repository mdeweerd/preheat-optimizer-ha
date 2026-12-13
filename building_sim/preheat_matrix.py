"""Preheat validation matrix: ten configurations with different
room parameters, initial interior temperatures and exterior
temperature evolutions (FR-17).

Each configuration is simulated closed-loop, the way the Home
Assistant switch commands the heater: every minute the preheat
window is recomputed from the current room and exterior
temperatures and the heater is switched accordingly. The result
records the interior and exterior trajectories, the activation
time, the minute comfort is first reached, the comfort temperature
at the target hour and the energy.

The optimizer core is loaded by file path because the HA package
__init__ imports homeassistant while the core does not (NFR-8).
"""

from __future__ import annotations

import csv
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
        "preheat_core_matrix", _CORE_PATH
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


core = _load_core()

DT_S = 60.0
POST_TARGET_S = 7200.0
X_G_PER_KG = 4.0


@dataclass
class MatrixConfig:
    """One matrix configuration: a room, an exterior evolution, a
    comfort target and a target time."""

    id: str
    c_j_per_k: float
    g_w_per_k: float
    power_w: float
    t_init_c: float
    ext_t_series: list[tuple[float, float]]
    comfort_c: float
    target_hour: int
    target_minute: int
    margin_min: float = 10.0
    air_volume_m3: float = 40.0

    def target_s(self) -> float:
        """Target time in simulated seconds."""
        return (self.target_hour * 60 + self.target_minute) * 60.0


@dataclass
class MatrixResult:
    """Closed-loop simulation outcome of one configuration."""

    config: MatrixConfig
    lead_s: float
    plan_start_s: float
    first_on_s: float
    target_idx: int
    comfort_idx: int | None
    comfort_at_target: float
    energy_kwh: float
    times: list[float]
    temps: list[float]
    exts: list[float]
    heater_on: list[bool]

    def summary_line(self) -> str:
        """One-line summary for reports and CI logs."""
        config = self.config
        comfort_min = (
            f"{self.comfort_idx * DT_S / 60.0:.0f}"
            if self.comfort_idx is not None
            else "never"
        )
        return (
            f"{config.id}: T0={config.t_init_c:g} C, ext "
            f"{self.exts[0]:.1f}->"
            f"{self.exts[self.target_idx]:.1f} C, "
            f"lead={self.lead_s:.0f} s, on at "
            f"{self.first_on_s / 60.0:.0f} min, "
            f"comfort at {comfort_min} min "
            f"(target {self.target_idx}, "
            f"margin {config.margin_min:g}), "
            f"T@target={self.comfort_at_target:.2f} C "
            f"(comfort {config.comfort_c:g}), "
            f"energy={self.energy_kwh:.2f} kWh"
        )


def run_config(config: MatrixConfig) -> MatrixResult:
    """Closed-loop simulation of one configuration (FR-17): the
    heater follows the window recomputed every minute."""
    exterior = Exterior(
        t_series=list(config.ext_t_series),
        x_series=[(0.0, X_G_PER_KG), (86400.0, X_G_PER_KG)],
    )
    # The controller reads the pristine series; the building gets
    # its own object, shifted step by step in the loop below.
    sim_exterior = Exterior(
        t_series=list(config.ext_t_series),
        x_series=[(0.0, X_G_PER_KG), (86400.0, X_G_PER_KG)],
    )
    building = Building(
        volumes=[
            Volume(
                id="room",
                c_j_per_k=config.c_j_per_k,
                air_volume_m3=config.air_volume_m3,
                t_init_c=config.t_init_c,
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
        heaters=[Heater(id="h", volume="room", power_w=config.power_w)],
        exterior=sim_exterior,
    )
    model = core.RoomModel(
        c_j_per_k=config.c_j_per_k,
        g_w_per_k=config.g_w_per_k,
        power_w=config.power_w,
    )
    margin_s = config.margin_min * 60.0
    base = datetime(2026, 12, 13)
    target_dt = base + timedelta(seconds=config.target_s())
    window = core.preheat_window(
        model, target_dt, config.comfort_c,
        config.t_init_c, exterior.t_at(0.0), margin_s,
    )
    if window is None:
        raise ValueError(f"matrix config {config.id!r} is infeasible")
    lead_s = core.lead_time_s(
        model, config.t_init_c, config.comfort_c, exterior.t_at(0.0)
    )

    heater = building.heaters[0]
    volume = building.volumes[0]
    sim = Simulation(building, dt_s=DT_S, duration_s=DT_S)
    steps = int((config.target_s() + POST_TARGET_S) // DT_S)
    times: list[float] = []
    temps: list[float] = []
    exts: list[float] = []
    heater_on: list[bool] = []
    for step in range(steps):
        t = step * DT_S
        now = base + timedelta(seconds=t)
        temp_now = temps[-1] if temps else config.t_init_c
        win = core.preheat_window(
            model, target_dt, config.comfort_c,
            temp_now, exterior.t_at(t), margin_s,
        )
        on = core.should_heat(win, now)
        heater.on = on
        # A one-step run() restarts its clock at 0 and re-reads
        # t_init_c: carry the room state through t_init_c and shift
        # the exterior series so chunk-time 0 maps to global time t.
        volume.t_init_c = temp_now
        building.exterior.t_series = [
            (t0 - t, value) for t0, value in config.ext_t_series
        ]
        result = sim.run()
        times.append(t)
        temps.append(result.temps["room"][0])
        exts.append(exterior.t_at(t))
        heater_on.append(on)

    first_on = next(
        (i for i, flag in enumerate(heater_on) if flag), None
    )
    if first_on is None:
        raise ValueError(
            f"matrix config {config.id!r} never activates the heater"
        )
    target_idx = int(config.target_s() // DT_S)
    comfort_idx = next(
        (
            i for i, temp in enumerate(temps)
            if temp >= config.comfort_c
        ),
        None,
    )
    energy_kwh = (
        config.power_w * DT_S * sum(heater_on) / 3_600_000.0
    )
    return MatrixResult(
        config=config,
        lead_s=lead_s,
        plan_start_s=(window[0] - base).total_seconds(),
        first_on_s=first_on * DT_S,
        target_idx=target_idx,
        comfort_idx=comfort_idx,
        comfort_at_target=temps[target_idx],
        energy_kwh=energy_kwh,
        times=times,
        temps=temps,
        exts=exts,
        heater_on=heater_on,
    )


def default_configs() -> list[MatrixConfig]:
    """The ten validation configurations: distinct rooms, initial
    interior temperatures and exterior evolutions (FR-17)."""
    return [
        MatrixConfig(
            id="office_cold_wave",
            c_j_per_k=600_000.0, g_w_per_k=15.0, power_w=1375.0,
            t_init_c=5.0,
            ext_t_series=[(0.0, 5.0), (43200.0, -2.0)],
            comfort_c=20.0, target_hour=9, target_minute=15,
        ),
        MatrixConfig(
            id="office_warm_morning",
            c_j_per_k=600_000.0, g_w_per_k=15.0, power_w=1375.0,
            t_init_c=12.0,
            ext_t_series=[(0.0, 8.0), (43200.0, 13.0)],
            comfort_c=21.0, target_hour=8, target_minute=30,
        ),
        MatrixConfig(
            id="small_room_cold",
            c_j_per_k=300_000.0, g_w_per_k=8.0, power_w=750.0,
            t_init_c=7.0,
            ext_t_series=[(0.0, 3.0), (43200.0, 3.0)],
            comfort_c=19.0, target_hour=7, target_minute=0,
        ),
        MatrixConfig(
            id="insulated_slow",
            c_j_per_k=900_000.0, g_w_per_k=8.0, power_w=1375.0,
            t_init_c=10.0,
            ext_t_series=[(0.0, 2.0), (43200.0, 6.0)],
            comfort_c=20.0, target_hour=10, target_minute=0,
            margin_min=15.0,
        ),
        MatrixConfig(
            id="leaky_room",
            c_j_per_k=400_000.0, g_w_per_k=25.0, power_w=2000.0,
            t_init_c=8.0,
            ext_t_series=[(0.0, 0.0), (43200.0, 5.0)],
            comfort_c=19.0, target_hour=6, target_minute=45,
            margin_min=5.0,
        ),
        MatrixConfig(
            id="warm_day_cooling",
            c_j_per_k=600_000.0, g_w_per_k=15.0, power_w=1375.0,
            t_init_c=18.0,
            ext_t_series=[(0.0, 15.0), (43200.0, 10.0)],
            comfort_c=21.0, target_hour=9, target_minute=0,
        ),
        MatrixConfig(
            id="night_frost",
            c_j_per_k=600_000.0, g_w_per_k=15.0, power_w=1100.0,
            t_init_c=6.0,
            ext_t_series=[(0.0, 2.0), (43200.0, -6.0)],
            comfort_c=19.0, target_hour=8, target_minute=0,
            margin_min=12.0,
        ),
        MatrixConfig(
            id="big_hall",
            c_j_per_k=2_500_000.0, g_w_per_k=40.0, power_w=3000.0,
            t_init_c=9.0,
            ext_t_series=[(0.0, 4.0), (43200.0, 4.0)],
            comfort_c=18.0, target_hour=10, target_minute=30,
            air_volume_m3=200.0,
        ),
        MatrixConfig(
            id="fast_room",
            c_j_per_k=150_000.0, g_w_per_k=6.0, power_w=600.0,
            t_init_c=11.0,
            ext_t_series=[(0.0, 10.0), (43200.0, 7.0)],
            comfort_c=20.0, target_hour=9, target_minute=45,
            margin_min=5.0,
        ),
        MatrixConfig(
            id="office_day_cycle",
            c_j_per_k=600_000.0, g_w_per_k=15.0, power_w=1375.0,
            t_init_c=4.0,
            ext_t_series=[(0.0, 2.0), (21600.0, -1.0),
                          (32400.0, 4.0), (54000.0, 7.0),
                          (86400.0, 2.0)],
            comfort_c=20.0, target_hour=9, target_minute=15,
        ),
    ]


def run_matrix(
    configs: list[MatrixConfig] | None = None,
) -> list[MatrixResult]:
    """Run every configuration of the matrix."""
    if configs is None:
        configs = default_configs()
    return [run_config(config) for config in configs]


def matrix_csv(results: list[MatrixResult], path: str) -> None:
    """Write the trajectories of every configuration: config_id,
    time_s, interior_c, exterior_c, heater_on."""
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["config_id", "time_s", "interior_c",
             "exterior_c", "heater_on"]
        )
        for result in results:
            for index in range(len(result.times)):
                writer.writerow(
                    [result.config.id,
                     f"{result.times[index]:.0f}",
                     f"{result.temps[index]:.3f}",
                     f"{result.exts[index]:.3f}",
                     "1" if result.heater_on[index] else "0"]
                )
