"""Importer tests: custom XML, DPE XML, JSON scenario."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from building_sim.audit_import import (
    building_from_dict,
    import_custom_xml,
    import_dpe_xml,
    load_json_scenario,
)
from building_sim.simulate import Simulation

CUSTOM_XML = """<?xml version="1.0" encoding="UTF-8"?>
<building label="two rooms" latitude="48.8" day_of_year="100"
           clearness="0.9">
  <exterior>
    <point time_h="0" temp_c="5" x_g_per_kg="4"/>
    <point time_h="24" temp_c="9" x_g_per_kg="5"/>
  </exterior>
  <volume id="a" c_j_per_k="600000" air_volume_m3="45"
          t_init_c="19" x_init_g_per_kg="9"/>
  <volume id="b" c_j_per_k="250000" air_volume_m3="18"
          t_init_c="17" x_init_g_per_kg="9"/>
  <interface id="d1" volume_a="a" volume_b="b" g_closed="12"
              g_open="60" q_closed="2" q_open="60" state="0.5"/>
  <interface id="w1" volume_a="a" g_closed="5" g_open="60"
              q_closed="3" q_open="120"/>
  <aperture id="ap1" volume="a" azimuth="62" surface="1.8" g="0.6"/>
  <heater id="h1" volume="a" power_w="1375"/>
  <sensor id="s1" volume="a" interval_s="600" quantity="temperature"/>
  <thermostat id="th1" sensor="s1" heater="h1" setpoint_c="20"
              hysteresis_k="1"/>
  <event time_h="6" kind="interface_state" target="w1" value="1"/>
  <moisture volume="b" rate_g_per_h="30"/>
</building>
"""

DPE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<dpe>
  <logement surface_habitable="60"/>
  <enveloppe>
    <mur orientation="1" surface="20.0" u_value="0.4"/>
    <mur orientation="5" surface="18.0" u_value="0.35"/>
    <plancher_bas surface="60.0" u_value="0.27"/>
    <plancher_haut surface="60.0" u_value="0.25"/>
    <porte orientation="1" surface="2.0" u_value="3.5"/>
    <baie orientation="5" surface="6.0" u_value="1.4" sw="0.5"/>
    <baie orientation="7" surface="4.0" u_value="1.6" sw="0.45"/>
  </enveloppe>
</dpe>
"""

DPE_XML_NO_SURFACE = """<?xml version="1.0" encoding="UTF-8"?>
<dpe>
  <mur orientation="3" surface="20.0" u_value="0.4"/>
  <baie orientation="9" surface="4.0" u_value="1.6"/>
</dpe>
"""


def write_temp(content: str) -> str:
    fd, path = tempfile.mkstemp(suffix=".xml")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(content)
    return path


class TestCustomXml(unittest.TestCase):
    def setUp(self) -> None:
        self.path = write_temp(CUSTOM_XML)
        self.addCleanup(Path(self.path).unlink)

    def test_import_builds_valid_building(self) -> None:
        building = import_custom_xml(self.path)
        self.assertEqual(building.label, "two rooms")
        self.assertEqual([v.id for v in building.volumes], ["a", "b"])
        self.assertEqual(building.day_of_year, 100)
        self.assertAlmostEqual(building.clearness, 0.9)
        self.assertEqual(len(building.interfaces), 2)
        self.assertEqual(len(building.events), 1)
        self.assertEqual(building.moisture_sources, [("b", 30.0)])

    def test_interface_values(self) -> None:
        building = import_custom_xml(self.path)
        door, window = building.interfaces
        self.assertIsNone(window.volume_b)  # exterior
        self.assertAlmostEqual(door.state, 0.5)
        self.assertAlmostEqual(door.g_w_per_k, 36.0)  # blend at 0.5
        self.assertAlmostEqual(window.q_open_m3_per_h, 120.0)

    def test_exterior_interpolation(self) -> None:
        building = import_custom_xml(self.path)
        self.assertAlmostEqual(building.exterior.t_at(43200.0), 7.0)
        self.assertAlmostEqual(building.exterior.x_at(43200.0), 4.5)

    def test_imported_building_runs(self) -> None:
        building = import_custom_xml(self.path)
        result = Simulation(building, dt_s=60.0,
                            duration_s=3600.0).run()
        self.assertEqual(len(result.times), 60)
        self.assertIn(True, result.heater_on["h1"])
        # the event at 6 h must NOT have fired within 1 h
        self.assertAlmostEqual(building.interfaces[1].state, 0.0)

    def test_missing_attribute_raises(self) -> None:
        path = write_temp(
            '<building><volume id="a" c_j_per_k="1.0"/></building>')
        self.addCleanup(Path(path).unlink)
        with self.assertRaises(ValueError):
            import_custom_xml(path)

    def test_wrong_root_raises(self) -> None:
        path = write_temp("<house/>")
        self.addCleanup(Path(path).unlink)
        with self.assertRaises(ValueError):
            import_custom_xml(path)


class TestDpeXml(unittest.TestCase):
    def setUp(self) -> None:
        self.path = write_temp(DPE_XML)
        self.addCleanup(Path(self.path).unlink)

    def test_aggregation_values(self) -> None:
        building, warnings = import_dpe_xml(self.path)
        self.assertTrue(warnings)
        volume = building.volumes[0]
        self.assertEqual(volume.id, "logement")
        self.assertAlmostEqual(volume.c_j_per_k, 400.0 * 1000.0 * 60.0)
        # UA = 0.4*20 + 0.35*18 + 0.27*60 + 0.25*60 + 3.5*2
        #    + 1.4*6 + 1.6*4 = 67.3 W/K
        self.assertAlmostEqual(building.interfaces[0].g_w_per_k, 67.3,
                              delta=0.01)
        self.assertEqual(len(building.apertures), 2)

    def test_aperture_orientation_mapping(self) -> None:
        building, _warnings = import_dpe_xml(self.path)
        azimuths = sorted(ap.azimuth_deg for ap in building.apertures)
        self.assertEqual(azimuths, [180.0, 270.0])
        g_values = {ap.id: ap.g_value for ap in building.apertures}
        self.assertIn(0.5, g_values.values())
        self.assertIn(0.45, g_values.values())

    def test_warnings_document_assumptions(self) -> None:
        _building, warnings = import_dpe_xml(self.path)
        joined = " ".join(warnings)
        self.assertIn("best-effort", joined)
        self.assertIn("orientation", joined)
        self.assertIn("azimuth", joined)
        self.assertIn("capacity", joined)

    def test_no_habitable_surface_and_bad_orientation(self) -> None:
        path = write_temp(DPE_XML_NO_SURFACE)
        self.addCleanup(Path(path).unlink)
        building, warnings = import_dpe_xml(path)
        joined = " ".join(warnings)
        self.assertIn("envelope surface", joined)
        self.assertIn("not in the 1..8", joined)
        # orientation 9: the baie aperture is skipped, its UA stays
        self.assertAlmostEqual(building.interfaces[0].g_w_per_k,
                               0.4 * 20.0 + 1.6 * 4.0, delta=0.01)
        self.assertEqual(building.apertures, [])

    def test_imported_dpe_runs(self) -> None:
        building, _warnings = import_dpe_xml(self.path)
        result = Simulation(building, dt_s=60.0,
                            duration_s=3600.0).run()
        self.assertLess(result.temps["logement"][-1], 19.0)


class TestJsonScenario(unittest.TestCase):
    def test_shipped_two_rooms_json_loads_and_runs(self) -> None:
        path = Path(__file__).resolve().parents[1] / "scenarios" / \
            "two_rooms.json"
        building = load_json_scenario(path)
        self.assertEqual(building.label, "two rooms")
        result = Simulation(building, dt_s=60.0,
                            duration_s=7200.0).run()
        self.assertEqual(len(result.times), 120)
        self.assertIn(True, result.heater_on["h_a"])

    def test_missing_file_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            load_json_scenario("/nonexistent/scenario.json")

    def test_non_object_top_level_raises(self) -> None:
        path = write_temp('[1, 2]')
        self.addCleanup(Path(path).unlink)
        with self.assertRaises(ValueError):
            load_json_scenario(path)

    def test_empty_scenario_raises(self) -> None:
        with self.assertRaises(ValueError):
            building_from_dict({"volumes": []})


if __name__ == "__main__":
    unittest.main()
