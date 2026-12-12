"""Core model tests: response, lead time, start time (FR-10, FR-11,
FR-13)."""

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
_spec = importlib.util.spec_from_file_location("preheat_core", _CORE)
core = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = core
_spec.loader.exec_module(core)
RoomModel = core.RoomModel

MODEL = RoomModel(c_j_per_k=600_000.0, g_w_per_k=15.0, power_w=1375.0)


class TestResponse(unittest.TestCase):
    def test_matches_small_step_euler(self):
        """The analytic response tracks a 1 s forward-Euler rollout."""
        eq = 5.0 + MODEL.equilibrium_rise_c
        temp = 5.0
        ext = 5.0
        h = 1.0
        for _ in range(3600):
            temp += (MODEL.power_w
                     - MODEL.g_w_per_k * (temp - ext)) * h / MODEL.c_j_per_k
        analytic = core.temperature_at(MODEL, 3600.0, 5.0, 5.0)
        self.assertAlmostEqual(temp, analytic, delta=0.01)

    def test_reaches_equilibrium(self):
        """After many time constants the room sits at equilibrium."""
        eq = 5.0 + MODEL.equilibrium_rise_c
        t = 10.0 * MODEL.tau_s
        self.assertAlmostEqual(
            core.temperature_at(MODEL, t, 5.0, 5.0), eq, delta=0.01
        )


class TestLeadTime(unittest.TestCase):
    def test_zero_when_already_at_target(self):
        lead = core.lead_time_s(MODEL, 20.0, 20.0, 5.0)
        self.assertEqual(lead, 0.0)

    def test_none_when_equilibrium_below_target(self):
        weak = RoomModel(
            c_j_per_k=600_000.0, g_w_per_k=15.0, power_w=100.0
        )
        lead = core.lead_time_s(weak, 5.0, 20.0, 5.0)
        self.assertIsNone(lead)

    def test_end_temperature_reaches_target(self):
        lead = core.lead_time_s(MODEL, 5.0, 20.0, 5.0)
        end = core.temperature_at(MODEL, lead, 5.0, 5.0)
        self.assertAlmostEqual(end, 20.0, delta=0.01)

    def test_scales_with_capacity(self):
        lead1 = core.lead_time_s(MODEL, 5.0, 20.0, 5.0)
        big = RoomModel(
            c_j_per_k=1_200_000.0, g_w_per_k=15.0, power_w=1375.0
        )
        lead2 = core.lead_time_s(big, 5.0, 20.0, 5.0)
        self.assertAlmostEqual(lead2, 2.0 * lead1, delta=0.1)

    def test_longer_when_exterior_colder(self):
        lead_warm = core.lead_time_s(MODEL, 5.0, 20.0, 5.0)
        lead_cold = core.lead_time_s(MODEL, 5.0, 20.0, -5.0)
        self.assertGreater(lead_cold, lead_warm)


class TestStartDatetime(unittest.TestCase):
    def test_start_before_target_same_day(self):
        from datetime import datetime, timedelta
        target = datetime(2026, 12, 21, 9, 15)
        start = core.start_datetime(
            MODEL, target, 20.0, 5.0, 5.0, margin_s=600.0
        )
        lead = core.lead_time_s(MODEL, 5.0, 20.0, 5.0)
        self.assertEqual(start, target - timedelta(seconds=lead + 600.0))

    def test_start_rolls_over_midnight(self):
        """An early target with a long lead starts the day before."""
        from datetime import datetime, timedelta
        target = datetime(2026, 12, 21, 0, 30)
        lead = core.lead_time_s(MODEL, 5.0, 20.0, 5.0)
        self.assertGreater(lead, 1800.0)
        start = core.start_datetime(MODEL, target, 20.0, 5.0, 5.0)
        self.assertEqual(start.date(), datetime(2026, 12, 20).date())
        self.assertEqual(target - start, timedelta(seconds=lead))

    def test_none_when_unreachable(self):
        from datetime import datetime
        weak = RoomModel(
            c_j_per_k=600_000.0, g_w_per_k=15.0, power_w=100.0
        )
        start = core.start_datetime(
            weak, datetime(2026, 12, 21, 9, 15), 20.0, 5.0, 5.0
        )
        self.assertIsNone(start)


class TestModelProperties(unittest.TestCase):
    def test_equilibrium_and_tau(self):
        self.assertAlmostEqual(MODEL.equilibrium_rise_c, 1375.0 / 15.0)
        self.assertAlmostEqual(MODEL.tau_s, 40_000.0)


if __name__ == "__main__":
    unittest.main()
