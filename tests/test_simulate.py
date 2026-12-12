"""Simulation unit tests: energy, discrete control, moisture, events."""

from __future__ import annotations

import math
import unittest

from building_sim.model import (
    Aperture,
    Building,
    Event,
    Exterior,
    Heater,
    Interface,
    Sensor,
    Thermostat,
    Volume,
)
from building_sim.physics import relative_humidity_pct
from building_sim.simulate import Simulation


def one_volume_building(**overrides) -> Building:
    """A single volume 'v', exterior 5 C / 4 g/kg, no interface."""
    data = dict(
        volumes=[Volume(id="v", c_j_per_k=100_000.0, air_volume_m3=10.0,
                        t_init_c=20.0, x_init_g_per_kg=8.0)],
        exterior=Exterior(t_series=[(0.0, 5.0)],
                          x_series=[(0.0, 4.0)]),
    )
    data.update(overrides)
    return Building(**data)


class TestEnergyAndTemperature(unittest.TestCase):
    def test_isolated_heated_volume(self) -> None:
        # 1000 W into 100 kJ/K for 1 h: +36 K exactly, 1 kWh spent
        building = one_volume_building(
            heaters=[Heater(id="h", volume="v", power_w=1000.0)],
            sensors=[Sensor(id="s", volume="v", interval_s=60.0)],
            thermostats=[Thermostat(id="th", sensor_id="s",
                                   heater_id="h", setpoint_c=100.0)],
        )
        result = Simulation(building, dt_s=60.0,
                            duration_s=3600.0).run()
        self.assertAlmostEqual(result.temps["v"][-1], 56.0, delta=0.01)
        self.assertAlmostEqual(result.energy_kwh["h"], 1.0, delta=1e-9)
        self.assertTrue(all(result.heater_on["h"]))

    def test_decay_to_exterior_is_exponential(self) -> None:
        # g=50 W/K to 5 C, C=100 kJ/K: T(2h) = 5 + 15*exp(-3.6)
        building = one_volume_building(
            interfaces=[Interface(id="i", volume_a="v", volume_b=None,
                                  g_closed_w_per_k=50.0,
                                  g_open_w_per_k=50.0)])
        result = Simulation(building, dt_s=10.0,
                            duration_s=7200.0).run()
        expected = 5.0 + 15.0 * math.exp(-3.6)
        self.assertAlmostEqual(result.temps["v"][-1], expected, delta=0.05)

    def test_two_volumes_meet_at_the_mean(self) -> None:
        building = Building(
            volumes=[
                Volume(id="a", c_j_per_k=100_000.0, air_volume_m3=10.0,
                        t_init_c=20.0, x_init_g_per_kg=8.0),
                Volume(id="b", c_j_per_k=100_000.0, air_volume_m3=10.0,
                        t_init_c=10.0, x_init_g_per_kg=8.0),
            ],
            interfaces=[Interface(id="d", volume_a="a", volume_b="b",
                                   g_closed_w_per_k=100.0,
                                   g_open_w_per_k=100.0)],
            exterior=Exterior(t_series=[(0.0, 5.0)],
                              x_series=[(0.0, 4.0)]),
        )
        result = Simulation(building, dt_s=10.0,
                            duration_s=7200.0).run()
        self.assertAlmostEqual(result.temps["a"][-1], 15.0, delta=0.05)
        self.assertAlmostEqual(result.temps["b"][-1], 15.0, delta=0.05)


class TestInterfaces(unittest.TestCase):
    def test_state_blends_conductance(self) -> None:
        interface = Interface(id="i", volume_a="v", volume_b=None,
                              g_closed_w_per_k=10.0, g_open_w_per_k=100.0,
                              state=0.5)
        self.assertAlmostEqual(interface.g_w_per_k, 55.0)
        interface.state = 1.0
        self.assertAlmostEqual(interface.g_w_per_k, 100.0)
        interface.state = 0.0
        self.assertAlmostEqual(interface.g_w_per_k, 10.0)

    def test_half_open_decays_between_closed_and_open(self) -> None:
        def run(state: float) -> float:
            building = one_volume_building(
                interfaces=[Interface(
                    id="i", volume_a="v", volume_b=None,
                    g_closed_w_per_k=20.0, g_open_w_per_k=200.0,
                    state=state)])
            return Simulation(building, dt_s=10.0,
                              duration_s=3600.0).run().temps["v"][-1]

        t_closed, t_half, t_open = run(0.0), run(0.5), run(1.0)
        self.assertLess(t_open, t_half)
        self.assertLess(t_half, t_closed)

    def test_interface_state_event_applied_once(self) -> None:
        building = one_volume_building(
            interfaces=[Interface(
                id="i", volume_a="v", volume_b=None,
                g_closed_w_per_k=20.0, g_open_w_per_k=200.0)],
            events=[Event(t_s=1800.0, kind="interface_state",
                         target="i", value=1.0)])
        result = Simulation(building, dt_s=60.0,
                            duration_s=7200.0).run()
        interface = building.interfaces[0]
        self.assertEqual(interface.state, 1.0)
        # before the event the trajectory is the closed reference
        index_before = 1700 // 60  # t < 1800 s
        self.assertAlmostEqual(
            result.temps["v"][index_before], run_reference_closed(),
            delta=1e-9)

    def test_event_at_time_zero_applies(self) -> None:
        building = one_volume_building(
            interfaces=[Interface(
                id="i", volume_a="v", volume_b=None,
                g_closed_w_per_k=20.0, g_open_w_per_k=200.0)],
            events=[Event(t_s=0.0, kind="interface_state",
                          target="i", value=1.0)])
        Simulation(building, dt_s=60.0, duration_s=600.0).run()
        self.assertEqual(building.interfaces[0].state, 1.0)


def run_reference_closed() -> float:
    """The same closed building, same dt: identical pre-event steps."""
    building = one_volume_building(
        interfaces=[Interface(id="i", volume_a="v", volume_b=None,
                              g_closed_w_per_k=20.0,
                              g_open_w_per_k=200.0)])
    result = Simulation(building, dt_s=60.0,
                        duration_s=1800.0).run()
    return result.temps["v"][1700 // 60]


class TestSolar(unittest.TestCase):
    def day_building(self, aperture: Aperture | None) -> Building:
        return Building(
            volumes=[Volume(id="v", c_j_per_k=500_000.0,
                            air_volume_m3=40.0, t_init_c=15.0,
                            x_init_g_per_kg=8.0)],
            apertures=[aperture] if aperture else [],
            exterior=Exterior(t_series=[(0.0, 10.0)],
                              x_series=[(0.0, 6.0)]),
            latitude_deg=48.8,
            day_of_year=355,
            clearness=1.0,
        )

    def test_solar_gain_raises_temperature(self) -> None:
        with_ap = self.day_building(
            Aperture(id="ap", volume="v", azimuth_deg=180.0,
                     surface_m2=2.5, g_value=0.7))
        without = self.day_building(None)
        result_with = Simulation(with_ap, dt_s=60.0,
                                 duration_s=86400.0).run()
        result_without = Simulation(without, dt_s=60.0,
                                    duration_s=86400.0).run()
        self.assertGreater(
            sum(result_with.temps["v"]) / len(result_with.times),
            sum(result_without.temps["v"]) / len(result_without.times))
        self.assertGreater(result_with.solar_kwh["v"], 0.5)

    def test_closed_shade_blocks_all_gains(self) -> None:
        open_ap = Aperture(id="ap", volume="v", azimuth_deg=180.0,
                           surface_m2=2.5, g_value=0.7, state="open")
        closed_ap = Aperture(id="ap", volume="v", azimuth_deg=180.0,
                             surface_m2=2.5, g_value=0.7, state="closed")
        result_open = Simulation(self.day_building(open_ap), dt_s=60.0,
                                 duration_s=86400.0).run()
        result_closed = Simulation(self.day_building(closed_ap), dt_s=60.0,
                                   duration_s=86400.0).run()
        self.assertGreater(result_open.solar_kwh["v"], 0.0)
        self.assertEqual(result_closed.solar_kwh["v"], 0.0)

    def test_shade_event_changes_state(self) -> None:
        building = self.day_building(
            Aperture(id="ap", volume="v", azimuth_deg=180.0,
                     surface_m2=2.5, g_value=0.7))
        building.events = [Event(t_s=3600.0, kind="shade",
                                 target="ap", value="closed")]
        Simulation(building, dt_s=60.0, duration_s=7200.0).run()
        self.assertEqual(building.apertures[0].state, "closed")


class TestDiscreteControl(unittest.TestCase):
    def test_sensor_samples_at_interval(self) -> None:
        building = one_volume_building(
            sensors=[Sensor(id="s", volume="v", interval_s=600.0)])
        result = Simulation(building, dt_s=60.0,
                            duration_s=1860.0).run()
        times = [t for t, _ in result.samples["s"]]
        self.assertEqual(times, [0.0, 600.0, 1200.0, 1800.0])

    def test_humidity_sensor_reports_relative_humidity(self) -> None:
        building = one_volume_building(
            sensors=[Sensor(id="s", volume="v", interval_s=600.0,
                            quantity="humidity")])
        result = Simulation(building, dt_s=60.0,
                            duration_s=600.0).run()
        first = result.samples["s"][0][1]
        self.assertAlmostEqual(first, relative_humidity_pct(20.0, 8.0),
                               delta=0.1)

    def test_bang_bang_stays_bounded(self) -> None:
        # setpoint 20, hysteresis 1: the room cycles, max below 21.5
        building = one_volume_building(
            interfaces=[Interface(
                id="i", volume_a="v", volume_b=None,
                g_closed_w_per_k=50.0, g_open_w_per_k=50.0)],
            heaters=[Heater(id="h", volume="v", power_w=1000.0)],
            sensors=[Sensor(id="s", volume="v", interval_s=600.0)],
            thermostats=[Thermostat(id="th", sensor_id="s", heater_id="h",
                                   setpoint_c=20.0, hysteresis_k=1.0)],
        )
        # setpoint 20, hysteresis 1: cycles between the sample bounds
        # plus at most one sample-interval of rise (about +1.2 K)
        result = Simulation(building, dt_s=60.0,
                            duration_s=86400.0).run()
        self.assertLess(max(result.temps["v"]), 22.0)
        self.assertGreater(min(result.temps["v"]), 14.0)
        states = result.heater_on["h"]
        self.assertIn(True, states)
        self.assertIn(False, states)

    def test_thermostat_acts_on_last_sample_only(self) -> None:
        # hourly sample: the temperature crashes below the setpoint
        # within minutes, but the heater must stay off until t=3600 s
        building = one_volume_building(
            interfaces=[Interface(
                id="i", volume_a="v", volume_b=None,
                g_closed_w_per_k=200.0, g_open_w_per_k=200.0)],
            heaters=[Heater(id="h", volume="v", power_w=1000.0)],
            sensors=[Sensor(id="s", volume="v", interval_s=3600.0)],
            thermostats=[Thermostat(id="th", sensor_id="s", heater_id="h",
                                   setpoint_c=20.0, hysteresis_k=0.2)],
        )
        building.volumes[0].t_init_c = 20.5  # first sample: 20.5 > 20.1
        result = Simulation(building, dt_s=60.0,
                            duration_s=4200.0).run()
        self.assertLess(result.temps["v"][500 // 60], 19.0)  # t=500 s
        before = result.heater_on["h"][:59]  # t < 3600 s
        self.assertNotIn(True, before)
        self.assertIn(True, result.heater_on["h"][59:])

    def test_setpoint_event_moves_the_target(self) -> None:
        building = one_volume_building(
            interfaces=[Interface(
                id="i", volume_a="v", volume_b=None,
                g_closed_w_per_k=50.0, g_open_w_per_k=50.0)],
            heaters=[Heater(id="h", volume="v", power_w=1000.0)],
            sensors=[Sensor(id="s", volume="v", interval_s=60.0)],
            thermostats=[Thermostat(id="th", sensor_id="s", heater_id="h",
                                   setpoint_c=10.0)],
            events=[Event(t_s=1800.0, kind="setpoint",
                          target="th", value=25.0)],
        )
        result = Simulation(building, dt_s=60.0,
                            duration_s=7200.0).run()
        thermostat = building.thermostats[0]
        self.assertEqual(thermostat.setpoint_c, 25.0)
        self.assertGreater(result.temps["v"][-1], 19.0)


class TestMoisture(unittest.TestCase):
    def test_source_raises_x_linearly(self) -> None:
        # 30 g/h into 1.2*10 = 12 kg of air for 2 h: +5 g/kg
        building = one_volume_building(
            moisture_sources=[("v", 30.0)])
        result = Simulation(building, dt_s=30.0,
                            duration_s=7200.0).run()
        self.assertAlmostEqual(result.x_g_per_kg["v"][-1], 13.0, delta=0.01)

    def test_open_window_flushes_humidity(self) -> None:
        building = one_volume_building(
            interfaces=[Interface(
                id="i", volume_a="v", volume_b=None,
                g_closed_w_per_k=5.0, g_open_w_per_k=60.0,
                q_closed_m3_per_h=3.0, q_open_m3_per_h=120.0,
                state=1.0)])
        result = Simulation(building, dt_s=30.0,
                            duration_s=3600.0).run()
        # time constant 300 s: after 1 h, x is within 0.1 of exterior
        self.assertLess(result.x_g_per_kg["v"][-1], 4.1)

    def test_rh_recorded_from_x_and_t(self) -> None:
        building = one_volume_building()
        result = Simulation(building, dt_s=60.0,
                            duration_s=600.0).run()
        expected = relative_humidity_pct(
            result.temps["v"][-1], result.x_g_per_kg["v"][-1])
        self.assertAlmostEqual(result.humidity_rh["v"][-1], expected,
                               delta=1e-6)


class TestValidation(unittest.TestCase):
    def test_duplicate_volume_ids_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Building(volumes=[
                Volume(id="v", c_j_per_k=1.0, air_volume_m3=1.0,
                       t_init_c=20.0, x_init_g_per_kg=8.0),
                Volume(id="v", c_j_per_k=1.0, air_volume_m3=1.0,
                       t_init_c=20.0, x_init_g_per_kg=8.0),
            ])

    def test_unknown_volume_in_interface_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Building(
                volumes=[Volume(id="v", c_j_per_k=1.0, air_volume_m3=1.0,
                                t_init_c=20.0, x_init_g_per_kg=8.0)],
                interfaces=[Interface(id="i", volume_a="v", volume_b="w",
                                      g_closed_w_per_k=1.0,
                                      g_open_w_per_k=1.0)])

    def test_clearness_out_of_range_rejected(self) -> None:
        volume = Volume(id="v", c_j_per_k=1.0, air_volume_m3=1.0,
                        t_init_c=20.0, x_init_g_per_kg=8.0)
        with self.assertRaises(ValueError):
            Building(volumes=[volume], clearness=1.5)
        with self.assertRaises(ValueError):
            Building(volumes=[volume], clearness=-0.1)

    def test_unknown_shade_state_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Building(
                volumes=[Volume(id="v", c_j_per_k=1.0, air_volume_m3=1.0,
                                t_init_c=20.0, x_init_g_per_kg=8.0)],
                apertures=[Aperture(id="ap", volume="v", azimuth_deg=180.0,
                                    surface_m2=1.0, state="tilted")])

    def test_unknown_sensor_in_thermostat_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Building(
                volumes=[Volume(id="v", c_j_per_k=1.0, air_volume_m3=1.0,
                                t_init_c=20.0, x_init_g_per_kg=8.0)],
                heaters=[Heater(id="h", volume="v", power_w=100.0)],
                thermostats=[Thermostat(id="th", sensor_id="nope",
                                        heater_id="h", setpoint_c=20.0)])

    def test_bad_sensor_quantity_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Building(
                volumes=[Volume(id="v", c_j_per_k=1.0, air_volume_m3=1.0,
                                t_init_c=20.0, x_init_g_per_kg=8.0)],
                sensors=[Sensor(id="s", volume="v", interval_s=60.0,
                                quantity="pressure")])

    def test_bad_event_kind_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Building(
                volumes=[Volume(id="v", c_j_per_k=1.0, air_volume_m3=1.0,
                                t_init_c=20.0, x_init_g_per_kg=8.0)],
                events=[Event(t_s=0.0, kind="explosion",
                              target="v", value=1.0)])

    def test_moisture_unknown_volume_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Building(
                volumes=[Volume(id="v", c_j_per_k=1.0, air_volume_m3=1.0,
                                t_init_c=20.0, x_init_g_per_kg=8.0)],
                moisture_sources=[("w", 30.0)])

    def test_exterior_series_interpolation(self) -> None:
        exterior = Exterior(t_series=[(0.0, 5.0), (86400.0, 15.0)],
                            x_series=[(0.0, 4.0), (86400.0, 8.0)])
        self.assertAlmostEqual(exterior.t_at(43200.0), 10.0)
        self.assertAlmostEqual(exterior.x_at(21600.0), 5.0)
        self.assertEqual(exterior.t_at(-100.0), 5.0)
        self.assertEqual(exterior.t_at(100000.0), 15.0)


if __name__ == "__main__":
    unittest.main()
