"""Core preheat computation: first-order room model, lead time,
calibration from history (FR-10..FR-13), preheat activation
window (FR-16), guarded auto-calibration and hold duty (FR-18).

Pure stdlib, no Home Assistant import (NFR-8): unit tests load this
module by file path, the HA glue imports it as ``.core``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass
class RoomModel:
    """First-order model of one heated room.

    c_j_per_k: total heat capacity [J/K]
    g_w_per_k: loss coefficient to exterior [W/K]
    power_w: heater power at full output [W]
    """

    c_j_per_k: float
    g_w_per_k: float
    power_w: float

    @property
    def equilibrium_rise_c(self) -> float:
        """Steady-state temperature rise above exterior at full power."""
        return self.power_w / self.g_w_per_k

    @property
    def tau_s(self) -> float:
        """Time constant of the room."""
        return self.c_j_per_k / self.g_w_per_k


def temperature_at(
    model: RoomModel, t_s: float, t_start_c: float, t_ext_c: float
) -> float:
    """Temperature after t_s seconds of full power, from t_start_c.

    Solution of C*dT/dt = P - G*(T - Text) (FR-10):
    T(t) = eq + (T0 - eq) * exp(-t/tau), eq = Text + P/G.
    """
    if t_s <= 0.0:
        return t_start_c
    eq = t_ext_c + model.equilibrium_rise_c
    return eq + (t_start_c - eq) * math.exp(-t_s / model.tau_s)


def lead_time_s(
    model: RoomModel, t_start_c: float, t_target_c: float, t_ext_c: float
) -> float | None:
    """Seconds of full power to reach t_target_c (FR-11).

    0.0 when the room is already at or above the target, None when
    the heater cannot reach it (equilibrium at or below target).
    """
    if t_start_c >= t_target_c:
        return 0.0
    eq = t_ext_c + model.equilibrium_rise_c
    if eq <= t_target_c:
        return None
    return model.tau_s * math.log(
        (t_start_c - eq) / (t_target_c - eq)
    )


def start_datetime(
    model: RoomModel,
    target_dt: datetime,
    comfort_c: float,
    t_now_c: float,
    t_ext_c: float,
    margin_s: float = 0.0,
) -> datetime | None:
    """Latest heater start that reaches comfort at target_dt (FR-13).

    start = target - lead - margin, rolling back over midnight if
    needed. None when the target is unreachable.
    """
    lead = lead_time_s(model, t_now_c, comfort_c, t_ext_c)
    if lead is None:
        return None
    return target_dt - timedelta(seconds=lead + margin_s)


def preheat_window(
    model: RoomModel,
    target_dt: datetime,
    comfort_c: float,
    t_now_c: float,
    t_ext_c: float,
    margin_s: float = 0.0,
) -> tuple[datetime, datetime] | None:
    """Heating window (start, target) reaching comfort at target
    (FR-16). None when the target is unreachable."""
    start = start_datetime(
        model, target_dt, comfort_c, t_now_c, t_ext_c, margin_s
    )
    if start is None:
        return None
    return (start, target_dt)


def should_heat(
    window: tuple[datetime, datetime] | None, now: datetime
) -> bool:
    """Heater duty at now: on inside the preheat window, closed
    start, open end (FR-16)."""
    if window is None:
        return False
    start, end = window
    return start <= now < end


def hold_duty(
    setpoint_c: float,
    t_now_c: float,
    hysteresis_k: float,
    previous_on: bool,
) -> bool:
    """Heater duty of a bang-bang hold around setpoint_c (FR-18):
    on below the lower band edge, off above the upper edge, the
    previous state inside the band."""
    if t_now_c < setpoint_c - hysteresis_k / 2.0:
        return True
    if t_now_c > setpoint_c + hysteresis_k / 2.0:
        return False
    return previous_on


def calibrate(samples: list[tuple[float, float, float, float]],
              power_w: float) -> RoomModel:
    """Fit capacity and loss from a recorded history (FR-12).

    samples: list of (t_s, t_c, t_ext_c, heater_on) sorted by time at
    a constant cadence; heater_on is the heater duty during the
    interval starting at that sample (1.0 = full power).

    Fits the forward-Euler equation T[i+1] - T[i] =
    (1/C)*x1 + (G/C)*x2 with x1 = P*on*h, x2 = (Text - T)*h by
    2x2 least squares. Raises ValueError when the history is too
    short, not sorted, does not excite both parameters, or yields a
    non-physical fit.
    """
    s11 = 0.0
    s12 = 0.0
    s22 = 0.0
    s1y = 0.0
    s2y = 0.0
    n = 0
    prev = samples[0] if samples else None
    for cur in samples[1:]:
        t0, temp0, ext0, on0 = prev
        t1, temp1 = cur[0], cur[1]
        prev = cur
        h = t1 - t0
        if h <= 0:
            raise ValueError("calibration: samples must be sorted by time")
        x1 = power_w * on0 * h
        x2 = (ext0 - temp0) * h
        y = temp1 - temp0
        s11 += x1 * x1
        s12 += x1 * x2
        s22 += x2 * x2
        s1y += x1 * y
        s2y += x2 * y
        n += 1
    if n < 3:
        raise ValueError("calibration: at least 4 samples are required")
    det = s11 * s22 - s12 * s12
    if abs(det) < 1e-9:
        raise ValueError(
            "calibration: history does not excite both "
            "capacity and loss (heater always on or always off?)"
        )
    inv_c = (s1y * s22 - s2y * s12) / det
    g_over_c = (s11 * s2y - s12 * s1y) / det
    if inv_c <= 0.0 or g_over_c <= 0.0:
        raise ValueError(
            f"calibration: non-physical fit (1/C={inv_c!r}, G/C={g_over_c!r})"
        )
    return RoomModel(
        c_j_per_k=1.0 / inv_c,
        g_w_per_k=g_over_c / inv_c,
        power_w=power_w,
    )


def learn_model(
    samples: list[tuple[float, float, float, float]],
    power_w: float,
    previous: RoomModel,
    max_drift: float = 2.0,
) -> RoomModel:
    """Guarded refit of C and G from a recorded history (FR-18).

    Keeps the previous model when the history is too short,
    unsorted, unexcited or non-physical (the FR-12 ValueError),
    and clamps each parameter to at most max_drift times (or
    1/max_drift times) its previous value, so one bad day cannot
    throw the model away.
    """
    try:
        fitted = calibrate(samples, power_w)
    except ValueError:
        return previous
    c_j_per_k = min(
        max(fitted.c_j_per_k, previous.c_j_per_k / max_drift),
        previous.c_j_per_k * max_drift,
    )
    g_w_per_k = min(
        max(fitted.g_w_per_k, previous.g_w_per_k / max_drift),
        previous.g_w_per_k * max_drift,
    )
    return RoomModel(
        c_j_per_k=c_j_per_k,
        g_w_per_k=g_w_per_k,
        power_w=power_w,
    )
