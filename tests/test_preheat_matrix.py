"""Matrix tests: ten configurations with different interior and
exterior temperature evolutions, closed-loop activation (FR-17)."""

import tempfile
import unittest
from pathlib import Path

from building_sim.preheat_matrix import (
    default_configs,
    run_matrix,
)

COMFORT_TOLERANCE_K = 1.5
OVERSHOOT_LIMIT_K = 2.6
ENERGY_MAX_FACTOR = 2.5
EARLY_TOLERANCE_MIN = 2


class TestMatrixConfigs(unittest.TestCase):
    def test_ten_configs_distinct_evolutions(self) -> None:
        """Ten configurations, pairwise distinct initial interior
        temperatures and exterior evolutions."""
        configs = default_configs()
        self.assertEqual(len(configs), 10)
        inits = [config.t_init_c for config in configs]
        series = [tuple(config.ext_t_series) for config in configs]
        self.assertEqual(len(set(inits)), 10)
        self.assertEqual(len(set(series)), 10)

    def test_every_config_reaches_comfort_at_target(self) -> None:
        """Closed-loop activation: heater off at the start, on
        before the target, off after it, comfort first reached
        between the target minus the margin (minus a 2-minute
        discretization tolerance) and the target hour itself
        (started on time: never too early, never late) and
        bounded energy (FR-17)."""
        for result in run_matrix():
            config = result.config
            with self.subTest(config.id):
                print(f"[matrix] {result.summary_line()}")
                self.assertGreaterEqual(
                    result.comfort_at_target,
                    config.comfort_c - COMFORT_TOLERANCE_K,
                )
                self.assertLessEqual(
                    result.comfort_at_target,
                    config.comfort_c + OVERSHOOT_LIMIT_K,
                )
                self.assertIsNotNone(result.comfort_idx)
                self.assertLessEqual(
                    result.comfort_idx,
                    result.target_idx,
                    "comfort must be reached by the target hour, "
                    "never later: the preheat must not start "
                    "too late",
                )
                self.assertGreaterEqual(
                    result.comfort_idx,
                    result.target_idx - config.margin_min
                    - EARLY_TOLERANCE_MIN,
                    "comfort must not be reached more than the "
                    "margin before the target: the preheat must "
                    "not start too early",
                )
                self.assertFalse(result.heater_on[0])
                self.assertTrue(
                    result.heater_on[result.target_idx - 1]
                )
                self.assertFalse(
                    result.heater_on[result.target_idx + 1]
                )
                planned_kwh = (
                    config.power_w * result.lead_s / 3_600_000.0
                )
                self.assertGreaterEqual(
                    result.energy_kwh, 0.5 * planned_kwh
                )
                self.assertLessEqual(
                    result.energy_kwh, ENERGY_MAX_FACTOR * planned_kwh
                )


class TestMatrixCli(unittest.TestCase):
    def test_cli_preheat_matrix(self) -> None:
        from building_sim.run import main

        self.assertEqual(main(["--preheat-matrix"]), 0)

    def test_cli_preheat_matrix_csv(self) -> None:
        from building_sim.run import main

        with tempfile.NamedTemporaryFile(suffix=".csv") as tmp:
            code = main(["--preheat-matrix", "--csv", tmp.name])
            self.assertEqual(code, 0)
            content = Path(tmp.name).read_text(encoding="utf-8")
        self.assertIn("config_id", content)
        self.assertIn("office_day_cycle", content)
        self.assertIn("heater_on", content)


if __name__ == "__main__":
    unittest.main()
