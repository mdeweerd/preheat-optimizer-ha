"""Physics helpers: humidity and solar geometry (FR-3, FR-5).

Two blocks:

- Humidity: Alduchov-Eskridge coefficients of the Magnus saturation
  formula (accuracy about 0.3 % over the usual building range),
  humidity-ratio x (g/kg) <-> relative humidity conversions at
  standard pressure.
- Solar: sun altitude/azimuth from day-of-year, hour and latitude
  (flat horizon, no refraction), then beam irradiance with the Meinel
  air-mass attenuation plus a diffuse share of the solar constant.
  Details and limitations: docs/ALGORITHM.md.
"""

from __future__ import annotations

import math

AIR_DENSITY_KG_M3 = 1.2
ATM_PRESSURE_PA = 101_325.0
SOLAR_CONSTANT_W_M2 = 1361.0
MAGNUS_A = 17.625
MAGNUS_B = 243.04
MAGNUS_ES0_PA = 610.94


def saturation_pressure_pa(t_c: float) -> float:
    """Water vapour saturation pressure in Pa (Alduchov-Eskridge)."""
    return MAGNUS_ES0_PA * math.exp(MAGNUS_A * t_c / (t_c + MAGNUS_B))


def x_from_relative_humidity(t_c: float, rh_pct: float) -> float:
    """Humidity ratio in g/kg from relative humidity in percent."""
    e = rh_pct / 100.0 * saturation_pressure_pa(t_c)
    return 1000.0 * 0.622 * e / (ATM_PRESSURE_PA - e)


def relative_humidity_pct(t_c: float, x_g_per_kg: float) -> float:
    """Relative humidity in percent from the humidity ratio in g/kg."""
    ratio = x_g_per_kg / 1000.0
    e = ratio * ATM_PRESSURE_PA / (0.622 + ratio)
    return 100.0 * e / saturation_pressure_pa(t_c)


def sun_position(
    hour_of_day: float, day_of_year: int, latitude_deg: float
) -> tuple[float, float]:
    """Sun altitude and azimuth (degrees from North, clockwise).

    Simplified solar geometry: Cooper declination, 15 deg/hour hour
    angle, flat horizon, no refraction. Good enough for wall-level
    gains, not for shading masks or sunrise timing to the minute.
    """
    lat = math.radians(latitude_deg)
    decl = math.radians(23.44 * math.sin(2.0 * math.pi * (284 + day_of_year) / 365.0))
    hour_angle = math.radians(15.0 * (hour_of_day - 12.0))
    sin_alt = (
        math.sin(lat) * math.sin(decl)
        + math.cos(lat) * math.cos(decl) * math.cos(hour_angle)
    )
    sin_alt = max(-1.0, min(1.0, sin_alt))
    alt = math.asin(sin_alt)
    cos_az = (math.sin(decl) - math.sin(alt) * math.sin(lat)) / max(
        1e-9, math.cos(alt) * math.cos(lat)
    )
    cos_az = max(-1.0, min(1.0, cos_az))
    az = math.degrees(math.acos(cos_az))
    if hour_angle > 0.0:  # afternoon: the sun is in the west
        az = 360.0 - az
    return math.degrees(alt), az


def irradiance_on_plane(
    altitude_deg: float,
    azimuth_deg: float,
    plane_azimuth_deg: float,
    clearness: float = 1.0,
) -> float:
    """Global irradiance in W/m2 on a vertical plane (FR-3).

    Beam: Meinel DNI 1353 * 0.7**(air_mass**0.678), scaled by the
    clearness factor, projected on the wall. Diffuse: 10 % of the
    solar constant times sin(altitude), half of it reaching the
    vertical plane. Night returns 0.
    """
    if altitude_deg <= 0.0:
        return 0.0
    sin_alt = max(1e-6, math.sin(math.radians(altitude_deg)))
    air_mass = 1.0 / sin_alt
    dni = 1353.0 * (0.7 ** (air_mass**0.678)) * clearness
    cos_incidence = math.cos(math.radians(altitude_deg)) * math.cos(
        math.radians(azimuth_deg - plane_azimuth_deg)
    )
    beam = dni * max(0.0, cos_incidence)
    diffuse = 0.1 * SOLAR_CONSTANT_W_M2 * sin_alt
    return beam + 0.5 * diffuse
