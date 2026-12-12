"""Activation tests: the preheat window and heater duty (FR-16),
including a building_sim run whose thermostat schedule reproduces
the window: heater off before the start, comfort at the target."""

import importlib.util
import os
import sys
import unittest

_CORE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "custom_components",
    "preheat_optimizer",
    "core.py",
)
_spec = importlib.util.spec_from_file_location("preheat_core4", _CORE)
core = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = core
_spec.loader.exec_module(core)
RoomModel = core.RoomModel

MODEL = RoomModel(c_j_per_k=600_000.0, g_w_per_k=15.0, power_w=1375.0)


class TestWindow(unittest.TestCase):
    def test_window_matches_start_datetime(self):
        from datetime import datetime
        target = datetime(2026, 12, 13, 9, 15)
        window = core.preheat_window(
            MODEL, target, 20.0, 5.0, 5.0, margin_s=600.0
        )
        self.assertIsNotNone(window)
        start, end = window
        self.assertEqual(end, target)
        self.assertEqual(
            start,
            core.start_datetime(
                MODEL, target, 20.0, 5.0, 5.0, margin_s=600.0
            ),
        )

    def test_none_when_unreachable(self):
        from datetime import datetime
        weak = RoomModel(
            c_j_per_k=600_000.0, g_w_per_k=15.0, power_w=100.0
        )
        window = core.preheat_window(
            weak, datetime(2026, 12, 13, 9, 15), 20.0, 5.0, 5.0
        )
        self.assertIsNone(window)


class TestShouldHeat(unittest.TestCase):
    def setUp(self):
        from datetime import datetime
        self.window = (
            datetime(2026, 12, 13, 6, 55, 12),
            datetime(2026, 12, 13, 9, 15),
        )

    def test_inside_window(self):
        from datetime import datetime
        self.assertTrue(
            core.should_heat(self.window, datetime(2026, 12, 13, 8, 0))
        )

    def test_boundaries(self):
        from datetime import datetime
        self.assertTrue(core.should_heat(self.window, self.window[0]))
        self.assertFalse(core.should_heat(self.window, self.window[1]))

    def test_outside_window(self):
        from datetime import datetime
        self.assertFalse(
            core.should_heat(
                self.window, datetime(2026, 12, 13, 6, 55, 11)
            )
        )
        self.assertFalse(
            core.should_heat(
                self.window, datetime(2026, 12, 13, 12, 0)
            )
        )

    def test_none_window_never_heats(self):
        from datetime import datetime
        self.assertFalse(
            core.should_heat(None, datetime(2026, 12, 13, 8, 0))
        )


class TestSimulatedActivation(unittest.TestCase):
    def test_heater_off_before_start_comfort_at_target(self):
        """The simulated activation: off before the window, on
        inside it, comfort reached at the target hour, bounded
        energy (FR-15, FR-16)."""
        from datetime import datetime

        from building_sim.model import (
            Building,
            Exterior,
            Heater,
            Interface,
            Sensor,
            Thermostat,
            Volume,
        )
        from building_sim.simulate import Simulation

        now = datetime(2026, 12, 13, 0, 0)
        target = datetime(2026, 12, 13, 9, 15)
        window = core.preheat_window(
            MODEL, target, 20.0, 5.0, 5.0, margin_s=600.0
        )
        start_s = (window[0] - now).total_seconds()
        target_s = (target - now).total_seconds()

        building = Building(
            volumes=[
                Volume(
                    id="office",
                    c_j_per_k=600_000.0,
                    air_volume_m3=40.0,
                    t_init_c=5.0,
                    x_init_g_per_kg=4.0,
                )
            ],
            interfaces=[
                Interface(
                    id="ext_wall",
                    volume_a="office",
                    volume_b=None,
                    g_closed_w_per_k=15.0,
                    g_open_w_per_k=15.0,
                )
            ],
            heaters=[Heater(id="h", volume="office", power_w=1375.0)],
            sensors=[
                Sensor(id="s", volume="office", interval_s=60.0)
            ],
            thermostats=[
                Thermostat(
                    id="th",
                    sensor_id="s",
                    heater_id="h",
                    setpoint_c=0.0,
                    hysteresis_k=1.0,
                    schedule=[(start_s, target_s, 30.0)],
                )
            ],
            exterior=Exterior(
                t_series=[(0.0, 5.0), (43200.0, 5.0)],
                x_series=[(0.0, 4.0), (43200.0, 4.0)],
            ),
        )
        result = Simulation(
            building, dt_s=60.0, duration_s=target_s + 3600.0
        ).run()

        on = result.heater_on["h"]
        temps = result.temps["office"]
        start_idx = int(start_s // 60)
        target_idx = int(target_s // 60)

        self.assertTrue(
            all(not flag for flag in on[:start_idx]),
            "heater must stay off before the window start",
        )
        self.assertTrue(
            all(flag for flag in on[start_idx + 1:target_idx]),
            "heater must stay on inside the window",
        )
        comfort_at_target = temps[target_idx]
        self.assertGreaterEqual(comfort_at_target, 20.0)
        self.assertLessEqual(comfort_at_target, 21.6)
        self.assertFalse(on[target_idx + 1], "heater off after target")
        energy_kwh = result.energy_kwh["h"]
        self.assertGreaterEqual(energy_kwh, 2.7)
        self.assertLessEqual(energy_kwh, 3.2)


if __name__ == "__main__":
    unittest.main()
