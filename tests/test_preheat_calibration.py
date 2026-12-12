"""Calibration tests: least-squares fit of capacity and loss from a
recorded history (FR-12)."""

import importlib.util
import math
import os
import sys
import unittest


_CORE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "custom_components",
    "preheat_optimizer",
    "core.py",
)
_spec = importlib.util.spec_from_file_location("preheat_core2", _CORE)
core = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = core
_spec.loader.exec_module(core)

C_TRUE = 600_000.0
G_TRUE = 15.0
P_TRUE = 1375.0
DT = 60.0


def euler_history(c=C_TRUE, g=G_TRUE, p=P_TRUE, steps=181,
                  ext_pattern=None):
    """Deterministic synthetic history: forward-Euler with the true
    parameters, heater on/off blocks of 10 intervals. Sample k is
    (t_k, T_k, ext_k, duty_k) with T_k the temperature at the START
    of interval k, matching the calibration equation."""
    ext_pattern = ext_pattern or (lambda i: 5.0)
    temp = 5.0
    samples = []
    for i in range(steps):
        on = 1.0 if (i // 10) % 2 == 0 else 0.0
        ext = ext_pattern(i)
        samples.append((i * DT, temp, ext, on))
        temp = temp + (p * on + g * (ext - temp)) * DT / c
    samples.append((steps * DT, temp, ext_pattern(steps), 0.0))
    return samples


class TestCalibration(unittest.TestCase):
    def test_exact_recovery_on_clean_euler_history(self):
        samples = euler_history()
        model = core.calibrate(samples, P_TRUE)
        self.assertAlmostEqual(model.c_j_per_k, C_TRUE, delta=1e-6)
        self.assertAlmostEqual(model.g_w_per_k, G_TRUE, delta=1e-6)

    def test_recovery_with_deterministic_noise(self):
        samples = euler_history()
        noisy = [
            (t, temp + 0.05 * math.sin(i * 1.7), ext, on)
            for i, (t, temp, ext, on) in enumerate(samples)
        ]
        model = core.calibrate(noisy, P_TRUE)
        self.assertAlmostEqual(
            model.c_j_per_k, C_TRUE, delta=0.05 * C_TRUE
        )
        self.assertAlmostEqual(
            model.g_w_per_k, G_TRUE, delta=0.05 * G_TRUE
        )

    def test_too_few_samples_rejected(self):
        with self.assertRaises(ValueError):
            core.calibrate(euler_history(steps=2), P_TRUE)

    def test_heater_never_on_rejected(self):
        samples = euler_history()
        cold = [(t, temp, ext, 0.0) for t, temp, ext, _on in samples]
        with self.assertRaises(ValueError):
            core.calibrate(cold, P_TRUE)

    def test_recovery_from_building_sim_history(self):
        """Calibration recovers the parameters from a building_sim
        thermostat-cycling history (FR-15)."""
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

        exterior = Exterior(
            t_series=[(0.0, 5.0), (7200.0, 3.0), (14400.0, 6.0)],
            x_series=[(0.0, 4.0), (21600.0, 4.0)],
        )
        building = Building(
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
                Sensor(id="s", volume="office", interval_s=DT)
            ],
            thermostats=[
                Thermostat(
                    id="th",
                    sensor_id="s",
                    heater_id="h",
                    setpoint_c=18.0,
                    hysteresis_k=1.0,
                )
            ],
            exterior=exterior,
        )
        result = Simulation(
            building, dt_s=DT, duration_s=21600.0
        ).run()

        temps = result.temps["office"]
        on = result.heater_on["h"]
        t_init = 5.0
        samples = [
            (
                result.times[k],
                t_init if k == 0 else temps[k - 1],
                exterior.t_at(result.times[k]),
                1.0 if on[k] else 0.0,
            )
            for k in range(len(result.times))
        ]
        model = core.calibrate(samples, P_TRUE)
        self.assertAlmostEqual(
            model.c_j_per_k, C_TRUE, delta=0.01 * C_TRUE
        )
        self.assertAlmostEqual(
            model.g_w_per_k, G_TRUE, delta=0.01 * G_TRUE
        )


if __name__ == "__main__":
    unittest.main()
