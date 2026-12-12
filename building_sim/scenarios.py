"""Six reference scenarios built on the Bezons office values (FR-8).

The four office scenarios share one builder (_office): the real
Ynamics office volumes, a south-east facing window, a boost
schedule on the bureau thermostat, frost guards on the two
unheated rooms. Each scenario returns a fresh Building; heaters
and interfaces are mutated during a run, so never reuse a
Building across scenarios.
"""

from __future__ import annotations

from .model import (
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

DAY = 86_400.0
BOOST_SETPOINT_C = 20.0
SETBACK_SETPOINT_C = 7.0


def _office_building(boost_start_h: float) -> Building:
    """The Bezons office: 3 volumes, ENE window, boost schedule.

    boost_start_h is the start of the comfort window (09:15 for the
    fixed slot, 07:30 for the computed lead); the window ends at
    17:30. The setback setpoint is 7 C, frost guards 5 C (reunion)
    and 4 C (principale) never fire in these scenarios.
    """
    boost_end_h = 17.5
    return Building(
        volumes=[
            Volume(id="bureau", c_j_per_k=600_000.0, air_volume_m3=45.0,
                   t_init_c=19.0, x_init_g_per_kg=9.0),
            Volume(id="reunion", c_j_per_k=250_000.0, air_volume_m3=18.0,
                   t_init_c=17.0, x_init_g_per_kg=9.0),
            Volume(id="principale", c_j_per_k=400_000.0, air_volume_m3=30.0,
                   t_init_c=16.0, x_init_g_per_kg=9.0),
        ],
        interfaces=[
            Interface(id="porte_bureau_reunion", volume_a="bureau",
                      volume_b="reunion", g_closed_w_per_k=12.0,
                      g_open_w_per_k=60.0, q_closed_m3_per_h=2.0,
                      q_open_m3_per_h=60.0),
            Interface(id="porte_bureau_principale", volume_a="bureau",
                      volume_b="principale", g_closed_w_per_k=10.0,
                      g_open_w_per_k=50.0, q_closed_m3_per_h=2.0,
                      q_open_m3_per_h=50.0),
            Interface(id="mur_bureau", volume_a="bureau", volume_b=None,
                      g_closed_w_per_k=13.0, g_open_w_per_k=13.0,
                      q_closed_m3_per_h=0.2, q_open_m3_per_h=0.2),
            Interface(id="fen_bureau", volume_a="bureau", volume_b=None,
                      g_closed_w_per_k=2.0, g_open_w_per_k=30.0,
                      q_closed_m3_per_h=0.5, q_open_m3_per_h=120.0),
            Interface(id="mur_reunion", volume_a="reunion", volume_b=None,
                      g_closed_w_per_k=6.0, g_open_w_per_k=6.0,
                      q_closed_m3_per_h=0.2, q_open_m3_per_h=0.2),
            Interface(id="mur_principale", volume_a="principale",
                      volume_b=None, g_closed_w_per_k=8.0,
                      g_open_w_per_k=8.0, q_closed_m3_per_h=0.2,
                      q_open_m3_per_h=0.2),
        ],
        apertures=[
            Aperture(id="fen_sud_bureau", volume="bureau", azimuth_deg=62.0,
                     surface_m2=1.8, g_value=0.6),
        ],
        heaters=[
            Heater(id="rad_bureau", volume="bureau", power_w=1375.0),
            Heater(id="rad_reunion", volume="reunion", power_w=940.0),
            Heater(id="rad_principale", volume="principale",
                   power_w=1200.0),
        ],
        sensors=[
            Sensor(id="t_bureau", volume="bureau", interval_s=600.0),
            Sensor(id="t_reunion", volume="reunion", interval_s=600.0),
            Sensor(id="t_principale", volume="principale", interval_s=600.0),
            Sensor(id="rh_bureau", volume="bureau", interval_s=900.0,
                   quantity="humidity"),
        ],
        thermostats=[
            Thermostat(
                id="therm_bureau",
                sensor_id="t_bureau",
                heater_id="rad_bureau",
                setpoint_c=SETBACK_SETPOINT_C,
                hysteresis_k=1.0,
                schedule=[
                    (boost_start_h * 3600.0, boost_end_h * 3600.0,
                     BOOST_SETPOINT_C),
                    ((boost_start_h + 24.0) * 3600.0,
                     (boost_end_h + 24.0) * 3600.0, BOOST_SETPOINT_C),
                ],
            ),
            Thermostat(id="therm_reunion", sensor_id="t_reunion",
                       heater_id="rad_reunion", setpoint_c=5.0),
            Thermostat(id="therm_principale", sensor_id="t_principale",
                       heater_id="rad_principale", setpoint_c=4.0),
        ],
        exterior=Exterior(t_series=[(0.0, 5.0)],
                          x_series=[(0.0, 4.0)]),
        latitude_deg=48.8,
        day_of_year=355,
        clearness=1.0,
        label="Bezons office",
    )


def office_fixed_start() -> Building:
    """Boost at a fixed 09:15 slot (the baseline to beat)."""
    return _office_building(boost_start_h=9.25)


def office_optimal_start() -> Building:
    """Boost at 07:30: room warm when people arrive (FR-4 demo)."""
    return _office_building(boost_start_h=7.5)


def window_open_winter() -> Building:
    """Office + window open 12:00-12:30 while heating (FR-2 demo)."""
    building = _office_building(boost_start_h=9.25)
    building.events = [
        Event(t_s=12.0 * 3600.0, kind="interface_state",
              target="fen_bureau", value=1.0),
        Event(t_s=12.5 * 3600.0, kind="interface_state",
              target="fen_bureau", value=0.0),
    ]
    building.label = "Bezons office, window open 12:00-12:30"
    return building


def door_coupling() -> Building:
    """Office with the reunion door open from the start (FR-1 demo)."""
    building = _office_building(boost_start_h=9.25)
    for interface in building.interfaces:
        if interface.id == "porte_bureau_reunion":
            interface.state = 1.0
    building.label = "Bezons office, reunion door open"
    return building


def solar_shutters_day() -> Building:
    """South room, shutter open/half/closed over one day (FR-3 demo)."""
    return Building(
        volumes=[
            Volume(id="salon", c_j_per_k=900_000.0, air_volume_m3=60.0,
                   t_init_c=19.0, x_init_g_per_kg=8.0),
        ],
        interfaces=[
            Interface(id="fen_salon", volume_a="salon", volume_b=None,
                      g_closed_w_per_k=8.0, g_open_w_per_k=60.0,
                      q_closed_m3_per_h=1.0, q_open_m3_per_h=150.0),
        ],
        apertures=[
            Aperture(id="mur_sud", volume="salon", azimuth_deg=180.0,
                     surface_m2=2.5, g_value=0.7),
        ],
        heaters=[
            Heater(id="rad_salon", volume="salon", power_w=1000.0),
        ],
        sensors=[
            Sensor(id="t_salon", volume="salon", interval_s=300.0),
        ],
        thermostats=[
            Thermostat(id="therm_salon", sensor_id="t_salon",
                       heater_id="rad_salon", setpoint_c=19.5,
                       hysteresis_k=1.0),
        ],
        events=[
            Event(t_s=9.0 * 3600.0, kind="shade",
                  target="mur_sud", value="half"),
            Event(t_s=15.0 * 3600.0, kind="shade",
                  target="mur_sud", value="closed"),
        ],
        exterior=Exterior(t_series=[(0.0, 5.0)],
                          x_series=[(0.0, 4.0)]),
        latitude_deg=48.8,
        day_of_year=355,
        clearness=1.0,
        label="south room with shutters",
    )


def humidity_bathroom() -> Building:
    """Bathroom moisture: source, window flush (FR-5 demo).

    30 g/h continuous (towels drying); the closed-window leak
    (3 m3/h) removes about 7 g/h, so the balance stays humid until
    the 06:00 window opening flushes it toward the exterior ratio.
    A 750 W radiant heater holds 19 C: without it the room would
    drift to the 5 C exterior and the (unmodelled) condensation
    would hide the flush in supersaturated values above 100 % RH.
    """
    return Building(
        volumes=[
            Volume(id="sdb", c_j_per_k=100_000.0, air_volume_m3=12.0,
                   t_init_c=20.0, x_init_g_per_kg=6.0),
        ],
        interfaces=[
            Interface(id="fen_sdb", volume_a="sdb", volume_b=None,
                      g_closed_w_per_k=5.0, g_open_w_per_k=60.0,
                      q_closed_m3_per_h=3.0, q_open_m3_per_h=120.0),
        ],
        apertures=[],
        heaters=[
            Heater(id="radiant", volume="sdb", power_w=750.0),
        ],
        sensors=[
            Sensor(id="t_sdb", volume="sdb", interval_s=600.0),
            Sensor(id="rh_sdb", volume="sdb", interval_s=600.0,
                   quantity="humidity"),
        ],
        thermostats=[
            Thermostat(id="therm_sdb", sensor_id="t_sdb",
                       heater_id="radiant", setpoint_c=19.0,
                       hysteresis_k=1.0),
        ],
        moisture_sources=[("sdb", 30.0)],
        events=[
            Event(t_s=6.0 * 3600.0, kind="interface_state",
                  target="fen_sdb", value=1.0),
            Event(t_s=8.0 * 3600.0, kind="interface_state",
                  target="fen_sdb", value=0.0),
        ],
        exterior=Exterior(t_series=[(0.0, 5.0)],
                          x_series=[(0.0, 4.0)]),
        latitude_deg=48.8,
        day_of_year=355,
        clearness=1.0,
        label="bathroom humidity",
    )


# name: (builder, description, default duration_s, default dt_s)
SCENARIOS: dict[str, tuple] = {
    "office_fixed_start": (
        office_fixed_start,
        "Bezons office, boost at a fixed 09:15 slot, 10 min sensor",
        int(1.5 * DAY), 60.0,
    ),
    "office_optimal_start": (
        office_optimal_start,
        "Same office, boost at 07:30 from the computed lead time",
        int(1.5 * DAY), 60.0,
    ),
    "window_open_winter": (
        window_open_winter,
        "Window open 30 min during heating: drop and wasted energy",
        int(1.5 * DAY), 60.0,
    ),
    "door_coupling": (
        door_coupling,
        "Interior door open: unheated room rides along, more kWh",
        int(1.5 * DAY), 60.0,
    ),
    "solar_shutters_day": (
        solar_shutters_day,
        "South room, shutter states open/half/closed over a day",
        int(DAY), 60.0,
    ),
    "humidity_bathroom": (
        humidity_bathroom,
        "Bathroom moisture flush with the window open (humidity)",
        int(0.5 * DAY), 30.0,
    ),
}


def get(name: str) -> Building:
    if name not in SCENARIOS:
        raise KeyError(
            f"unknown scenario {name!r}; known: {sorted(SCENARIOS)}"
        )
    return SCENARIOS[name][0]()
