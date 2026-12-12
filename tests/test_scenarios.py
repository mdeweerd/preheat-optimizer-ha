"""Scenario smoke tests: each scenario reproduces its intended effect."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from building_sim.scenarios import SCENARIOS, get
from building_sim.simulate import Simulation


def run(name: str):
    building = get(name)
    _, _, duration_s, dt_s = SCENARIOS[name]
    simulation = Simulation(building, dt_s=dt_s, duration_s=duration_s)
    return building, simulation.run()


class TestScenarios(unittest.TestCase):
    def test_registry_complete(self) -> None:
        self.assertEqual(set(SCENARIOS), {
            "office_fixed_start", "office_optimal_start",
            "window_open_winter", "door_coupling",
            "solar_shutters_day", "humidity_bathroom",
        })

    def test_optimal_start_beats_fixed_at_arrival(self) -> None:
        # at 09:15 the optimal-start office is warm, the fixed one is not
        _, fixed = run("office_fixed_start")
        _, optimal = run("office_optimal_start")
        arrival = int(9.25 * 3600 / 60.0)
        self.assertGreater(optimal.temps["bureau"][arrival],
                           fixed.temps["bureau"][arrival] + 5.0)
        # comfort costs energy: the optimal start heats longer
        self.assertGreater(optimal.energy_kwh["rad_bureau"],
                           fixed.energy_kwh["rad_bureau"])

    def test_window_open_costs_energy(self) -> None:
        _, closed = run("office_fixed_start")
        _, opened = run("window_open_winter")
        self.assertGreater(opened.energy_kwh["rad_bureau"],
                           closed.energy_kwh["rad_bureau"])

    def test_door_coupling_warms_the_meeting_room(self) -> None:
        _, closed = run("office_fixed_start")
        _, opened = run("door_coupling")
        t_17h = int(17 * 3600 / 60.0)
        self.assertGreater(opened.temps["reunion"][t_17h],
                           closed.temps["reunion"][t_17h])

    def test_solar_shutters_free_gains(self) -> None:
        _, result = run("solar_shutters_day")
        self.assertGreater(result.solar_kwh["salon"], 0.5)
        self.assertGreater(result.energy_kwh["rad_salon"], 0.0)

    def test_humidity_scenario_flushes(self) -> None:
        _, result = run("humidity_bathroom")
        x_series = result.x_g_per_kg["sdb"]
        self.assertGreater(max(x_series), x_series[0])  # source on
        after_flush = x_series[int(7.5 * 3600 / 30.0)]
        self.assertLess(after_flush, max(x_series))  # window flushed
        self.assertLess(max(result.humidity_rh["sdb"]), 100.0)


class TestCli(unittest.TestCase):
    def test_cli_lists(self) -> None:
        from building_sim.run import main
        self.assertEqual(main(["--list"]), 0)

    def test_cli_runs_scenario(self) -> None:
        from building_sim.run import main
        self.assertEqual(
            main(["--scenario", "humidity_bathroom", "--duration",
                  "3600", "--dt", "60"]), 0)

    def test_cli_unknown_scenario_fails(self) -> None:
        from building_sim.run import main
        self.assertEqual(main(["--scenario", "nope"]), 2)

    def test_cli_csv_export(self) -> None:
        from building_sim.run import main
        with tempfile.NamedTemporaryFile(suffix=".csv") as tmp:
            code = main(["--scenario", "humidity_bathroom",
                         "--duration", "3600", "--dt", "60",
                         "--csv", tmp.name])
            self.assertEqual(code, 0)
            content = Path(tmp.name).read_text(encoding="utf-8")
        self.assertIn("time_s", content)
        self.assertIn("RH_sdb_pct", content)
        self.assertIn("on_radiant", content)


if __name__ == "__main__":
    unittest.main()
