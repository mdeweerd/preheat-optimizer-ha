"""Physics unit tests: Magnus humidity and solar geometry."""

from __future__ import annotations

import math
import unittest

from building_sim.physics import (
    irradiance_on_plane,
    relative_humidity_pct,
    saturation_pressure_pa,
    sun_position,
    x_from_relative_humidity,
)


class TestMagnus(unittest.TestCase):
    def test_saturation_at_0c(self) -> None:
        self.assertAlmostEqual(
            saturation_pressure_pa(0.0), 610.94, delta=610.94 * 0.003)

    def test_saturation_at_20c(self) -> None:
        self.assertAlmostEqual(
            saturation_pressure_pa(20.0), 2338.8, delta=2338.8 * 0.003)

    def test_saturation_at_30c(self) -> None:
        self.assertAlmostEqual(
            saturation_pressure_pa(30.0), 4246.9, delta=4246.9 * 0.003)

    def test_saturation_at_negative_temperature(self) -> None:
        value = saturation_pressure_pa(-10.0)
        self.assertGreater(value, 0.0)
        self.assertLess(value, 610.94)

    def test_saturation_monotonic(self) -> None:
        values = [saturation_pressure_pa(t) for t in range(-10, 41, 5)]
        self.assertEqual(values, sorted(values))


class TestHumidityConversions(unittest.TestCase):
    def test_x_rh_roundtrip(self) -> None:
        x = x_from_relative_humidity(20.0, 55.0)
        self.assertAlmostEqual(relative_humidity_pct(20.0, x), 55.0,
                               delta=0.1)

    def test_saturation_point_roundtrip(self) -> None:
        x = x_from_relative_humidity(20.0, 100.0)
        self.assertAlmostEqual(x, 14.7, delta=0.1)
        self.assertAlmostEqual(relative_humidity_pct(20.0, x), 100.0,
                               delta=0.1)

    def test_rh_rises_when_temperature_falls(self) -> None:
        self.assertGreater(
            relative_humidity_pct(15.0, 10.0),
            relative_humidity_pct(20.0, 10.0))

    def test_rh_zero_for_dry_air(self) -> None:
        self.assertEqual(relative_humidity_pct(20.0, 0.0), 0.0)


class TestSunPosition(unittest.TestCase):
    # Winter day, Bezons latitude
    LAT = 48.8
    DOY = 355

    def test_noon_winter_altitude_and_azimuth(self) -> None:
        alt, az = sun_position(12.0, self.DOY, self.LAT)
        self.assertGreater(alt, 10.0)
        self.assertLess(alt, 25.0)
        self.assertAlmostEqual(az, 180.0, delta=2.0)

    def test_night_below_horizon(self) -> None:
        alt, _ = sun_position(0.0, self.DOY, self.LAT)
        self.assertLess(alt, 0.0)

    def test_morning_sun_in_the_southeast(self) -> None:
        _, az = sun_position(9.0, self.DOY, self.LAT)
        self.assertGreater(az, 90.0)
        self.assertLess(az, 180.0)

    def test_afternoon_sun_in_the_southwest(self) -> None:
        _, az = sun_position(15.0, self.DOY, self.LAT)
        self.assertGreater(az, 180.0)
        self.assertLess(az, 270.0)

    def test_symmetry_around_noon(self) -> None:
        alt_am, az_am = sun_position(10.0, self.DOY, self.LAT)
        alt_pm, az_pm = sun_position(14.0, self.DOY, self.LAT)
        self.assertAlmostEqual(alt_am, alt_pm, delta=0.5)
        self.assertAlmostEqual(az_am, 360.0 - az_pm, delta=2.0)


class TestIrradiance(unittest.TestCase):
    LAT = 48.8
    DOY = 355

    def test_zero_below_horizon(self) -> None:
        self.assertEqual(irradiance_on_plane(-5.0, 180.0, 180.0), 0.0)

    def test_noon_above_morning(self) -> None:
        alt_noon, az_noon = sun_position(12.0, self.DOY, self.LAT)
        alt_am, az_am = sun_position(9.0, self.DOY, self.LAT)
        irr_noon = irradiance_on_plane(alt_noon, az_noon, 180.0)
        irr_am = irradiance_on_plane(alt_am, az_am, 180.0)
        self.assertGreater(irr_noon, irr_am)

    def test_clearness_scales_beam(self) -> None:
        alt, az = sun_position(12.0, self.DOY, self.LAT)
        full = irradiance_on_plane(alt, az, 180.0, 1.0)
        half = irradiance_on_plane(alt, az, 180.0, 0.5)
        ratio = half / full
        self.assertGreater(ratio, 0.45)
        self.assertLess(ratio, 0.55)

    def test_north_wall_gets_diffuse_only(self) -> None:
        alt, az = sun_position(12.0, self.DOY, self.LAT)
        north = irradiance_on_plane(alt, az, 0.0)
        south = irradiance_on_plane(alt, az, 180.0)
        self.assertGreater(north, 0.0)
        self.assertLess(north, south / 20.0)

    def test_positive_and_finite(self) -> None:
        for hour in range(24):
            alt, az = sun_position(hour, self.DOY, self.LAT)
            value = irradiance_on_plane(alt, az, 180.0)
            self.assertFalse(math.isnan(value))
            self.assertGreaterEqual(value, 0.0)


if __name__ == "__main__":
    unittest.main()
