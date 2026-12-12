"""Data model for the building simulator (FR-1, FR-2, FR-8).

All dataclasses are plain and validated once, in Building, so the
simulation loop can trust every reference. Units are SI except the
humidity ratio x (g of water per kg of dry air) and interface air
flows (m3/h at the model level, converted to m3/s internally).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Volume:
    """One thermal zone.

    c_j_per_k includes the air and the furniture/structure share.
    air_volume_m3 is the air volume used for the humidity capacity
    (x is a ratio per kg of dry air, converted with AIR_DENSITY).
    """

    id: str
    c_j_per_k: float
    air_volume_m3: float
    t_init_c: float
    x_init_g_per_kg: float


@dataclass
class Interface:
    """Thermal and air path between two volumes, or to the exterior.

    volume_b=None means volume_a faces the exterior. state is the
    open fraction: 0 closed, 1 open, any fraction in between; g and
    q are the linear blends of the closed and open values (FR-2).
    """

    id: str
    volume_a: str
    volume_b: str | None
    g_closed_w_per_k: float
    g_open_w_per_k: float
    q_closed_m3_per_h: float = 0.0
    q_open_m3_per_h: float = 0.0
    state: float = 0.0

    @property
    def g_w_per_k(self) -> float:
        span = self.g_open_w_per_k - self.g_closed_w_per_k
        return self.g_closed_w_per_k + self.state * span

    @property
    def q_m3_per_s(self) -> float:
        span = self.q_open_m3_per_h - self.q_closed_m3_per_h
        return (self.q_closed_m3_per_h + self.state * span) / 3600.0


@dataclass
class Aperture:
    """Glazed surface bringing solar gains into a volume (FR-3).

    azimuth_deg is the wall facing, degrees from North, clockwise
    (0=N, 90=E, 180=S, 270=W). shade_states maps a state name to the
    fraction of the solar gain that still passes (solar gain
    multiplier applied to surface * g_value).
    """

    id: str
    volume: str
    azimuth_deg: float
    surface_m2: float
    g_value: float = 0.7
    shade_states: dict[str, float] = field(
        default_factory=lambda: {"open": 1.0, "half": 0.5, "closed": 0.0}
    )
    state: str = "open"

    def shade_factor(self) -> float:
        return self.shade_states[self.state]


@dataclass
class Heater:
    """On/off radiant heater (FR-4)."""

    id: str
    volume: str
    power_w: float
    on: bool = False


@dataclass
class Sensor:
    """Discrete sample-and-hold sensor (FR-6).

    quantity is "temperature" (C) or "humidity" (relative, %).
    A thermostat reading this sensor acts on the last sample only.
    """

    id: str
    volume: str
    interval_s: float
    quantity: str = "temperature"


@dataclass
class Thermostat:
    """Bang-bang thermostat with hysteresis and setpoint schedule (FR-4).

    schedule is a list of (t_start_s, t_end_s, setpoint_c); the last
    matching window wins, setpoint_c applies outside every window.
    The control acts on the last sample of its sensor, not on the
    continuous temperature (FR-6).
    """

    id: str
    sensor_id: str
    heater_id: str
    setpoint_c: float
    hysteresis_k: float = 1.0
    schedule: list[tuple[float, float, float]] = field(default_factory=list)

    def setpoint_at(self, t_s: float) -> float:
        setpoint = self.setpoint_c
        for start, end, value in self.schedule:
            if start <= t_s < end:
                setpoint = value
        return setpoint


@dataclass
class Event:
    """Scheduled change at t_s (FR-7).

    kind is one of:
      "interface_state" -> target is an Interface id, value an open
                           fraction (0..1)
      "shade"           -> target is an Aperture id, value a shade
                           state name
      "setpoint"        -> target is a Thermostat id, value the new
                           constant setpoint (C)
    """

    t_s: float
    kind: str
    target: str
    value: object


@dataclass
class Exterior:
    """Exterior temperature and humidity as linear series (FR-1).

    Each series is a list of (t_s, value) points; outside the range
    the first/last value is held.
    """

    t_series: list[tuple[float, float]]
    x_series: list[tuple[float, float]]

    @staticmethod
    def _interp(series: list[tuple[float, float]], t_s: float) -> float:
        if len(series) == 1:
            return series[0][1]
        for (t0, v0), (t1, v1) in zip(series, series[1:],
                                       strict=False):
            if t_s <= t1:
                if t_s <= t0:
                    return v0
                span = t1 - t0
                frac = (t_s - t0) / span if span > 0.0 else 0.0
                return v0 + frac * (v1 - v0)
        return series[-1][1]

    def t_at(self, t_s: float) -> float:
        return self._interp(self.t_series, t_s)

    def x_at(self, t_s: float) -> float:
        return self._interp(self.x_series, t_s)


@dataclass
class Building:
    """A complete, validated model (FR-1, FR-8).

    Validation raises ValueError before any simulation runs: unique
    ids, every reference resolvable, quantities and states known,
    clearness within 0..1.
    """

    volumes: list[Volume]
    interfaces: list[Interface] = field(default_factory=list)
    apertures: list[Aperture] = field(default_factory=list)
    heaters: list[Heater] = field(default_factory=list)
    sensors: list[Sensor] = field(default_factory=list)
    thermostats: list[Thermostat] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    moisture_sources: list[tuple[str, float]] = field(default_factory=list)
    exterior: Exterior = field(
        default_factory=lambda: Exterior(
            t_series=[(0.0, 10.0), (86400.0, 10.0)],
            x_series=[(0.0, 6.0), (86400.0, 6.0)],
        )
    )
    latitude_deg: float = 48.8
    day_of_year: int = 355
    clearness: float = 1.0
    label: str | None = None

    def __post_init__(self) -> None:
        volume_ids = [v.id for v in self.volumes]
        if not volume_ids:
            raise ValueError("building: at least one volume is required")
        for prefix, ids in (
            ("volume", volume_ids),
            ("interface", [i.id for i in self.interfaces]),
            ("aperture", [a.id for a in self.apertures]),
            ("heater", [h.id for h in self.heaters]),
            ("sensor", [s.id for s in self.sensors]),
            ("thermostat", [t.id for t in self.thermostats]),
        ):
            if len(ids) != len(set(ids)):
                raise ValueError(f"{prefix}: duplicate ids in {ids}")
        known = set(volume_ids)
        for itf in self.interfaces:
            for side in (itf.volume_a, itf.volume_b):
                if side is not None and side not in known:
                    raise ValueError(
                        f"interface {itf.id!r}: unknown volume {side!r}"
                    )
        for ap in self.apertures:
            if ap.volume not in known:
                raise ValueError(f"aperture {ap.id!r}: unknown volume {ap.volume!r}")
            if ap.state not in ap.shade_states:
                raise ValueError(
                    f"aperture {ap.id!r}: unknown shade state {ap.state!r}"
                    f" (known: {sorted(ap.shade_states)})"
                )
            if ap.surface_m2 < 0.0 or ap.g_value < 0.0:
                raise ValueError(f"aperture {ap.id!r}: surface and g must be >= 0")
        heater_ids = {h.id for h in self.heaters}
        for h in self.heaters:
            if h.volume not in known:
                raise ValueError(f"heater {h.id!r}: unknown volume {h.volume!r}")
            if h.power_w < 0.0:
                raise ValueError(f"heater {h.id!r}: power must be >= 0")
        sensor_ids = {s.id for s in self.sensors}
        for s in self.sensors:
            if s.volume not in known:
                raise ValueError(f"sensor {s.id!r}: unknown volume {s.volume!r}")
            if s.quantity not in ("temperature", "humidity"):
                raise ValueError(
                    f"sensor {s.id!r}: quantity must be 'temperature'"
                    f" or 'humidity', got {s.quantity!r}"
                )
            if s.interval_s <= 0.0:
                raise ValueError(f"sensor {s.id!r}: interval must be > 0")
        for th in self.thermostats:
            if th.sensor_id not in sensor_ids:
                raise ValueError(
                    f"thermostat {th.id!r}: unknown sensor {th.sensor_id!r}"
                )
            if th.heater_id not in heater_ids:
                raise ValueError(
                    f"thermostat {th.id!r}: unknown heater {th.heater_id!r}"
                )
        for volume, _rate in self.moisture_sources:
            if volume not in known:
                raise ValueError(f"moisture source: unknown volume {volume!r}")
        if not 0.0 <= self.clearness <= 1.0:
            raise ValueError(
                f"clearness must be within 0..1, got {self.clearness}"
            )
        for event in self.events:
            if event.kind not in ("interface_state", "shade", "setpoint"):
                raise ValueError(f"event: unknown kind {event.kind!r}")
