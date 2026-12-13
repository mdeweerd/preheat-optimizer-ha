"""Auto-calibration tests: hold duty and guarded refit (FR-18),
the ten-cycle convergence from typical values on three rooms with
different true parameters, and the self-contained HTML report of
the cycles (FR-19)."""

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
_spec = importlib.util.spec_from_file_location("preheat_core5", _CORE)
core = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = core
_spec.loader.exec_module(core)
RoomModel = core.RoomModel

CONVERGENCE_PCT = 5.0
STRICT_PCT = 0.5
MAX_CALIBRATIONS = 3
MAX_STARTUPS = 4
EARLY_TOLERANCE_MIN = 2
MORNING_TARGET_MIN = 7 * 60 + 30
EVENING_TARGET_MIN = 18 * 60 + 30


class TestHoldDuty(unittest.TestCase):
    def test_band_edges(self) -> None:
        """On below the lower edge, off above the upper edge."""
        self.assertTrue(core.hold_duty(20.0, 19.7, 0.5, False))
        self.assertTrue(core.hold_duty(20.0, 19.74, 0.5, False))
        self.assertFalse(core.hold_duty(20.0, 20.3, 0.5, True))
        self.assertFalse(core.hold_duty(20.0, 20.26, 0.5, True))

    def test_inside_band_keeps_previous(self) -> None:
        """Inside the band the duty keeps its previous state."""
        self.assertTrue(core.hold_duty(20.0, 19.9, 0.5, True))
        self.assertFalse(core.hold_duty(20.0, 20.1, 0.5, False))


class TestLearnModel(unittest.TestCase):
    def test_unexcited_history_keeps_previous(self) -> None:
        """A history without heater activity cannot excite the
        fit: the previous model is kept (FR-18 guard)."""
        previous = RoomModel(600_000.0, 15.0, 1375.0)
        samples = [
            (60.0 * i, 15.0, 5.0, 0.0) for i in range(10)
        ]
        fitted = core.learn_model(samples, 1375.0, previous)
        self.assertEqual(fitted.c_j_per_k,
                         previous.c_j_per_k)
        self.assertEqual(fitted.g_w_per_k,
                         previous.g_w_per_k)

    def test_drift_clamped(self) -> None:
        """A clean history whose exact fit is 4x the previous
        capacity is clamped to 2x in one update (FR-18)."""
        previous = RoomModel(600_000.0, 15.0, 1375.0)
        c_true = 2_400_000.0
        g_true = 15.0
        power = 1375.0
        h = 60.0
        temp = 10.0
        samples = []
        for i in range(120):
            on = 1.0 if i % 2 == 0 else 0.0
            samples.append((i * h, temp, 5.0, on))
            temp = temp + (
                power * on / c_true
                + g_true * (5.0 - temp) / c_true
            ) * h
        fitted = core.learn_model(samples, power, previous, 2.0)
        self.assertAlmostEqual(fitted.c_j_per_k,
                               1_200_000.0, delta=1.0)
        self.assertAlmostEqual(fitted.g_w_per_k, 15.0,
                               delta=0.01)


class TestConvergence(unittest.TestCase):
    def _assert_crossing(self, cross, target_min,
                         margin_min) -> None:
        """Comfort crossed no later than the target, no earlier
        than the margin (plus the discretization tolerance)."""
        self.assertIsNotNone(cross)
        self.assertLessEqual(cross, target_min)
        self.assertGreaterEqual(
            cross,
            target_min - margin_min - EARLY_TOLERANCE_MIN,
        )

    def test_ten_cycles_converge(self) -> None:
        """From a blank history and the typical values, ten
        closed-loop days converge: every nightly refit succeeds,
        the lead error falls under 5 % within 3 calibrations,
        the model in use is strict (under 0.5 %) within 4
        startups, and from that startup on comfort is crossed on
        time at both daily targets (FR-18)."""
        from building_sim.preheat_learning import (
            default_learning_configs,
            run_cycles,
        )

        for config in default_learning_configs():
            with self.subTest(config.id):
                reports = run_cycles(config)
                self.assertEqual(len(reports), 10)
                for report in reports:
                    print(f"[learn] {config.id} "
                          f"{report.summary_line()}")
                self.assertTrue(
                    all(r.calib_ok for r in reports),
                    "every nightly refit must succeed",
                )
                converged = [
                    r.day for r in reports
                    if abs(r.lead_err_learned_pct)
                    < CONVERGENCE_PCT
                ]
                self.assertTrue(converged)
                first_conv = min(converged)
                self.assertLessEqual(first_conv,
                                     MAX_CALIBRATIONS)
                for report in reports:
                    if report.day >= first_conv:
                        self.assertLess(
                            abs(report.lead_err_learned_pct),
                            CONVERGENCE_PCT,
                        )
                strict = [
                    r.day for r in reports
                    if abs(r.lead_err_used_pct) < STRICT_PCT
                ]
                self.assertTrue(strict)
                first_strict = min(strict)
                self.assertLessEqual(first_strict,
                                     MAX_STARTUPS)
                for report in reports:
                    if report.day >= first_strict:
                        self.assertLess(
                            abs(report.lead_err_used_pct),
                            STRICT_PCT,
                        )
                        self._assert_crossing(
                            report.morning_cross_min,
                            MORNING_TARGET_MIN,
                            config.margin_min,
                        )
                        self._assert_crossing(
                            report.evening_cross_min,
                            EVENING_TARGET_MIN,
                            config.margin_min,
                        )


class TestCliLearn(unittest.TestCase):
    def test_cli_preheat_learn(self) -> None:
        from building_sim.run import main

        self.assertEqual(main(["--preheat-learn"]), 0)


class TestHtmlReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from building_sim.report_html import render_learning_html

        cls.html = render_learning_html()

    def test_self_contained(self) -> None:
        """One static page, no external resource: styles and
        data inline, no scripting (FR-19)."""
        self.assertNotIn("http://", self.html)
        self.assertNotIn("https://", self.html)
        self.assertNotIn("src=", self.html)
        self.assertNotIn("<script", self.html)
        self.assertEqual(self.html.count("<svg"), 6)
        self.assertIn("température souhaitée", self.html)
        self.assertIn("consigne effective", self.html)
        self.assertIn("température mesurée", self.html)

    def test_matches_committed_page(self) -> None:
        """The committed page regenerates byte for byte from the
        simulations (FR-19)."""
        path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(
                __file__))),
            "docs",
            "preheat_learning_results.html",
        )
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), self.html)

    def test_cli_preheat_report(self) -> None:
        """The CLI writes the same page to any path (FR-19)."""
        import tempfile

        from building_sim.run import main

        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "report.html")
            self.assertEqual(main(["--preheat-report", out]), 0)
            with open(out, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), self.html)


if __name__ == "__main__":
    unittest.main()
