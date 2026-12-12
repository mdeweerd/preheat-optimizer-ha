"""Explicit Euler simulation over the validated model (FR-4..FR-7).

One time step, in order:

1. Events whose time has come are applied (once each).
2. Discrete sensors sample-and-hold their quantity.
3. Thermostats act on the LAST SAMPLE of their sensor only.
4. Power flows are computed (heaters, solar gains, conductances and
   air flows of every interface in its current state).
5. Temperatures and humidity ratios advance by one Euler step.

The state mutated across runs is limited to the heaters' on flag and
the event targets; run() resets the event markers. Simulations are
deterministic: same building state, same result.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import Building
from .physics import (
    AIR_DENSITY_KG_M3,
    irradiance_on_plane,
    relative_humidity_pct,
    sun_position,
)


@dataclass
class Result:
    """Full recorded history of one run."""

    times: list[float] = field(default_factory=list)
    temps: dict[str, list[float]] = field(default_factory=dict)
    humidity_rh: dict[str, list[float]] = field(default_factory=dict)
    x_g_per_kg: dict[str, list[float]] = field(default_factory=dict)
    heater_on: dict[str, list[bool]] = field(default_factory=dict)
    energy_kwh: dict[str, float] = field(default_factory=dict)
    solar_kwh: dict[str, float] = field(default_factory=dict)
    samples: dict[str, list[tuple[float, float]]] = field(default_factory=dict)

    def summary(self, volume_id: str) -> dict[str, float]:
        series = self.temps[volume_id]
        return {
            "t_min_c": min(series),
            "t_mean_c": sum(series) / len(series),
            "t_max_c": max(series),
        }


class Simulation:
    """Accelerated-time simulation of a Building (FR-4)."""

    def __init__(self, building: Building, dt_s: float = 60.0,
                 duration_s: float = 86400.0) -> None:
        if dt_s <= 0.0:
            raise ValueError("dt_s must be > 0")
        if duration_s <= 0.0:
            raise ValueError("duration_s must be > 0")
        self.b = building
        self.dt_s = float(dt_s)
        self.duration_s = float(duration_s)
        self._done_events: set[int] = set()
        self._heaters = {h.id: h for h in building.heaters}
        self._interfaces = {i.id: i for i in building.interfaces}
        self._apertures = {a.id: a for a in building.apertures}
        self._thermostats = {t.id: t for t in building.thermostats}

    # -- events -------------------------------------------------------
    def _apply_events(self, t: float) -> None:
        for index, event in enumerate(self.b.events):
            if index in self._done_events:
                continue
            if event.t_s <= t + 1e-9:
                if event.kind == "interface_state":
                    self._interfaces[event.target].state = float(event.value)
                elif event.kind == "shade":
                    self._apertures[event.target].state = str(event.value)
                else:  # "setpoint", validated in Building
                    self._thermostats[event.target].setpoint_c = float(
                        event.value
                    )
                self._done_events.add(index)

    # -- solar --------------------------------------------------------
    def _solar_power_w(self, t: float) -> dict[str, float]:
        power = {v.id: 0.0 for v in self.b.volumes}
        if not self.b.apertures:
            return power
        hour = (t % 86400.0) / 3600.0
        alt, az = sun_position(
            hour, self.b.day_of_year, self.b.latitude_deg
        )
        for ap in self.b.apertures:
            irradiance = irradiance_on_plane(
                alt, az, ap.azimuth_deg, self.b.clearness
            )
            power[ap.volume] += (
                irradiance * ap.surface_m2 * ap.g_value * ap.shade_factor()
            )
        return power

    # -- main loop ----------------------------------------------------
    def run(self) -> Result:
        b = self.b
        result = Result()
        for volume in b.volumes:
            result.temps[volume.id] = []
            result.humidity_rh[volume.id] = []
            result.x_g_per_kg[volume.id] = []
        for heater in b.heaters:
            result.heater_on[heater.id] = []
            result.energy_kwh[heater.id] = 0.0
        for volume in b.volumes:
            result.solar_kwh[volume.id] = 0.0
        for sensor in b.sensors:
            result.samples[sensor.id] = []

        temps = {v.id: v.t_init_c for v in b.volumes}
        x_val = {v.id: v.x_init_g_per_kg for v in b.volumes}
        self._done_events = set()
        last_sample: dict[str, float | None] = {s.id: None for s in b.sensors}
        next_sample = {s.id: 0.0 for s in b.sensors}
        moisture = dict(b.moisture_sources)

        steps = int(round(self.duration_s / self.dt_s))
        for step in range(steps):
            t = step * self.dt_s
            self._apply_events(t)

            # 1. discrete sensors sample-and-hold (FR-6)
            for sensor in b.sensors:
                if t + 1e-9 >= next_sample[sensor.id]:
                    if sensor.quantity == "temperature":
                        value = temps[sensor.volume]
                    else:
                        value = relative_humidity_pct(
                            temps[sensor.volume], x_val[sensor.volume]
                        )
                    last_sample[sensor.id] = value
                    result.samples[sensor.id].append((t, value))
                    next_sample[sensor.id] += sensor.interval_s

            # 2. thermostats act on the LAST SAMPLE only (FR-4, FR-6)
            for thermostat in b.thermostats:
                sampled = last_sample[thermostat.sensor_id]
                if sampled is None:
                    continue
                heater = self._heaters[thermostat.heater_id]
                setpoint = thermostat.setpoint_at(t)
                half = thermostat.hysteresis_k / 2.0
                if sampled < setpoint - half:
                    heater.on = True
                elif sampled > setpoint + half:
                    heater.on = False

            # 3. power flows
            solar = self._solar_power_w(t)
            heater_power = {v.id: 0.0 for v in b.volumes}
            for heater in b.heaters:
                if heater.on:
                    heater_power[heater.volume] += heater.power_w
                    result.energy_kwh[heater.id] += (
                        heater.power_w * self.dt_s / 3_600_000.0
                    )

            # 4. Euler step: temperatures then humidity ratios
            ext_t = b.exterior.t_at(t)
            ext_x = b.exterior.x_at(t)
            new_temps: dict[str, float] = {}
            new_x: dict[str, float] = {}
            for volume in b.volumes:
                flux_w = solar[volume.id] + heater_power[volume.id]
                for itf in b.interfaces:
                    g = itf.g_w_per_k
                    if g == 0.0:
                        continue
                    if itf.volume_a == volume.id:
                        other = (
                            ext_t if itf.volume_b is None
                            else temps[itf.volume_b]
                        )
                        flux_w += g * (other - temps[volume.id])
                    elif itf.volume_b == volume.id:
                        flux_w += g * (temps[itf.volume_a] - temps[volume.id])
                new_temps[volume.id] = (
                    temps[volume.id] + flux_w * self.dt_s / volume.c_j_per_k
                )

                dx_dt = 0.0
                for itf in b.interfaces:
                    q = itf.q_m3_per_s
                    if q == 0.0:
                        continue
                    if itf.volume_a == volume.id:
                        x_other = (
                            ext_x if itf.volume_b is None
                            else x_val[itf.volume_b]
                        )
                        dx_dt += (
                            q / volume.air_volume_m3
                            * (x_other - x_val[volume.id])
                        )
                    elif itf.volume_b == volume.id:
                        dx_dt += (
                            q / volume.air_volume_m3
                            * (x_val[itf.volume_a] - x_val[volume.id])
                        )
                dx_dt += moisture.get(volume.id, 0.0) / 3600.0 / (
                    AIR_DENSITY_KG_M3 * volume.air_volume_m3
                )
                new_x[volume.id] = x_val[volume.id] + dx_dt * self.dt_s

            temps = new_temps
            x_val = new_x

            # 5. record
            result.times.append(t)
            for volume in b.volumes:
                result.temps[volume.id].append(temps[volume.id])
                result.x_g_per_kg[volume.id].append(x_val[volume.id])
                result.humidity_rh[volume.id].append(
                    relative_humidity_pct(temps[volume.id], x_val[volume.id])
                )
                result.solar_kwh[volume.id] += (
                    solar[volume.id] * self.dt_s / 3_600_000.0
                )
            for heater in b.heaters:
                result.heater_on[heater.id].append(heater.on)

        return result
