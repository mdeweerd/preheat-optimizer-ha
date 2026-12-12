"""Validation tests: the optimizer core against the building_sim
test environment (FR-15) and component structure (FR-14)."""

import importlib.util
import json
import os
import py_compile
import sys
import unittest
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPONENT = os.path.join(ROOT, "custom_components", "preheat_optimizer")

_core_spec = importlib.util.spec_from_file_location(
    "preheat_core3", os.path.join(COMPONENT, "core.py")
)
core = importlib.util.module_from_spec(_core_spec)
sys.modules[_core_spec.name] = core
_core_spec.loader.exec_module(core)
RoomModel = core.RoomModel

_const_spec = importlib.util.spec_from_file_location(
    "preheat_const", os.path.join(COMPONENT, "const.py")
)
const = importlib.util.module_from_spec(_const_spec)
sys.modules[_const_spec.name] = const
_const_spec.loader.exec_module(const)

C_TRUE = 600_000.0
G_TRUE = 15.0
P_TRUE = 1375.0


class TestLeadAgainstSimulation(unittest.TestCase):
    def _cold_start_building(self):
        from building_sim.model import (
            Building,
            Exterior,
            Heater,
            Interface,
            Sensor,
            Thermostat,
            Volume,
        )
        return Building(
            volumes=[
                Volume(
                    id="office",
                    c_j_per_k=C_TRUE,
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
                    g_closed_w_per_k=G_TRUE,
                    g_open_w_per_k=G_TRUE,
                )
            ],
            heaters=[Heater(id="h", volume="office", power_w=P_TRUE)],
            sensors=[
                Sensor(id="s", volume="office", interval_s=60.0)
            ],
            thermostats=[
                Thermostat(
                    id="th",
                    sensor_id="s",
                    heater_id="h",
                    setpoint_c=30.0,
                    hysteresis_k=0.2,
                )
            ],
            exterior=Exterior(
                t_series=[(0.0, 5.0), (14400.0, 5.0)],
                x_series=[(0.0, 4.0), (14400.0, 4.0)],
            ),
        )

    def test_predicted_lead_matches_simulated_cold_start(self):
        """The analytic lead time matches the simulated crossing of
        the comfort temperature within 2 % (FR-15)."""
        from building_sim.simulate import Simulation

        result = Simulation(
            self._cold_start_building(), dt_s=60.0, duration_s=14400.0
        ).run()
        temps = result.temps["office"]
        crossing_s = None
        for k, temp in enumerate(temps):
            if temp >= 20.0:
                crossing_s = result.times[k]
                break
        self.assertIsNotNone(crossing_s)
        model = RoomModel(
            c_j_per_k=C_TRUE, g_w_per_k=G_TRUE, power_w=P_TRUE
        )
        lead = core.lead_time_s(model, 5.0, 20.0, 5.0)
        self.assertAlmostEqual(lead, crossing_s, delta=0.02 * crossing_s)

    def test_start_datetime_from_current_temperature(self):
        """start_datetime derived from the simulated state lands
        before the target and reaches it (FR-13, FR-15)."""
        model = RoomModel(
            c_j_per_k=C_TRUE, g_w_per_k=G_TRUE, power_w=P_TRUE
        )
        target = datetime(2026, 12, 21, 9, 15)
        start = core.start_datetime(
            model, target, 20.0, 5.0, 5.0, margin_s=600.0
        )
        self.assertIsNotNone(start)
        self.assertLess(start, target)
        lead = core.lead_time_s(model, 5.0, 20.0, 5.0)
        self.assertAlmostEqual(
            (target - start).total_seconds(),
            lead + 600.0,
            delta=1e-6,
        )


class TestComponentStructure(unittest.TestCase):
    def test_manifest(self):
        with open(os.path.join(COMPONENT, "manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertEqual(manifest["domain"], "preheat_optimizer")
        self.assertEqual(manifest["name"], "Preheat Optimizer")
        self.assertIn("version", manifest)
        self.assertTrue(manifest["config_flow"])

    def test_const_domain(self):
        self.assertEqual(const.DOMAIN, "preheat_optimizer")

    def test_glue_files_compile(self):
        for name in ("const.py", "core.py", "__init__.py",
                     "config_flow.py", "sensor.py", "switch.py"):
            py_compile.compile(
                os.path.join(COMPONENT, name), doraise=True
            )


if __name__ == "__main__":
    unittest.main()
