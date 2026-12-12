"""Importers: custom XML, DPE audit XML, JSON scenario (FR-9).

Custom XML schema (documented contract, import_custom_xml):

    <building label="..." latitude="48.8" day_of_year="355"
               clearness="1.0">
      <exterior>
        <point time_h="0" temp_c="5" x_g_per_kg="4"/>
        <point time_h="24" temp_c="7" x_g_per_kg="4"/>
      </exterior>
      <volume id="a" c_j_per_k="600000" air_volume_m3="45"
              t_init_c="19" x_init_g_per_kg="9"/>
      <interface id="d1" volume_a="a" volume_b="b"
                 g_closed="12" g_open="60" q_closed="2"
                 q_open="60" state="0"/>
      <interface id="w1" volume_a="a" g_closed="5" g_open="60"
                 q_closed="3" q_open="120"/>
      <aperture id="ap1" volume="a" azimuth="62" surface="1.8"
                g="0.6" state="open"/>
      <heater id="h1" volume="a" power_w="1375"/>
      <sensor id="s1" volume="a" interval_s="600"
              quantity="temperature"/>
      <thermostat id="th1" sensor="s1" heater="h1" setpoint_c="20"
                  hysteresis_k="1"/>
      <event time_h="6" kind="interface_state" target="w1"
             value="1"/>
      <moisture volume="a" rate_g_per_h="30"/>
    </building>

volume_b omitted (or "ext") means volume_a faces the exterior. Every
attribute is parsed as float except ids, states and kinds; a missing
required attribute raises ValueError naming the element.

DPE import (import_dpe_xml) is a BEST-EFFORT single-volume
aggregation of an energy-audit file (best-effort: NOT a conformance
claim against any audit standard):

    <dpe>
      <logement surface_habitable="60"/>
      <mur orientation="5" surface="18.0" u_value="0.35"/>
      <plancher_bas surface="60.0" u_value="0.27"/>
      <plancher_haut surface="60.0" u_value="0.25"/>
      <porte orientation="1" surface="2.0" u_value="3.5"/>
      <baie orientation="5" surface="6.0" u_value="1.4" sw="0.5"/>
    </dpe>

- every element carrying u_value and surface adds u*surface to UA
- orientation 1..8 maps to azimuth 0..315 (N..NW clockwise),
  an ASSUMPTION returned in the warnings
- sw maps to the aperture g_value (default 0.6 when absent)
- thermal capacity: 400 kJ/K per m2 of habitable surface
  (envelope surface as the fallback, always warned)
- no heater/sensor/thermostat is created: the caller adds them
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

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

DPE_ORIENTATIONS = {
    "1": 0.0, "2": 45.0, "3": 90.0, "4": 135.0,
    "5": 180.0, "6": 225.0, "7": 270.0, "8": 315.0,
}
DPE_DEFAULT_CAPACITY_KJ_PER_M2 = 400.0
DPE_DEFAULT_G_VALUE = 0.6


def _float(elem: ET.Element, attr: str, default: float | None = None
           ) -> float:
    raw = elem.get(attr)
    if raw is None:
        if default is None:
            raise ValueError(
                f"<{elem.tag}>: missing required attribute {attr!r}"
            )
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(
            f"<{elem.tag}>: attribute {attr!r} is not a number: {raw!r}"
        ) from exc


def import_custom_xml(path: str | Path) -> Building:
    """Build a Building from the documented custom XML schema."""
    tree = ET.parse(str(path))
    root = tree.getroot()
    if root.tag != "building":
        raise ValueError(f"root element must be <building>, got <{root.tag}>")

    volumes: list[Volume] = []
    for elem in root.findall("volume"):
        volumes.append(Volume(
            id=elem.get("id") or "",
            c_j_per_k=_float(elem, "c_j_per_k"),
            air_volume_m3=_float(elem, "air_volume_m3"),
            t_init_c=_float(elem, "t_init_c"),
            x_init_g_per_kg=_float(elem, "x_init_g_per_kg"),
        ))
    if not volumes:
        raise ValueError("custom xml: at least one <volume> is required")

    interfaces: list[Interface] = []
    for elem in root.findall("interface"):
        volume_b = elem.get("volume_b")
        if volume_b in (None, "", "ext"):
            volume_b = None
        interfaces.append(Interface(
            id=elem.get("id") or "",
            volume_a=elem.get("volume_a") or "",
            volume_b=volume_b,
            g_closed_w_per_k=_float(elem, "g_closed"),
            g_open_w_per_k=_float(elem, "g_open"),
            q_closed_m3_per_h=_float(elem, "q_closed", 0.0),
            q_open_m3_per_h=_float(elem, "q_open", 0.0),
            state=_float(elem, "state", 0.0),
        ))

    apertures: list[Aperture] = []
    for elem in root.findall("aperture"):
        apertures.append(Aperture(
            id=elem.get("id") or "",
            volume=elem.get("volume") or "",
            azimuth_deg=_float(elem, "azimuth"),
            surface_m2=_float(elem, "surface"),
            g_value=_float(elem, "g", DPE_DEFAULT_G_VALUE),
            state=elem.get("state", "open"),
        ))

    heaters: list[Heater] = []
    for elem in root.findall("heater"):
        heaters.append(Heater(
            id=elem.get("id") or "",
            volume=elem.get("volume") or "",
            power_w=_float(elem, "power_w"),
        ))

    sensors: list[Sensor] = []
    for elem in root.findall("sensor"):
        sensors.append(Sensor(
            id=elem.get("id") or "",
            volume=elem.get("volume") or "",
            interval_s=_float(elem, "interval_s"),
            quantity=elem.get("quantity", "temperature"),
        ))

    thermostats: list[Thermostat] = []
    for elem in root.findall("thermostat"):
        thermostats.append(Thermostat(
            id=elem.get("id") or "",
            sensor_id=elem.get("sensor") or "",
            heater_id=elem.get("heater") or "",
            setpoint_c=_float(elem, "setpoint_c"),
            hysteresis_k=_float(elem, "hysteresis_k", 1.0),
        ))

    events: list[Event] = []
    for elem in root.findall("event"):
        kind = elem.get("kind") or ""
        raw_value = elem.get("value", "")
        value: object = raw_value
        if kind in ("interface_state", "setpoint"):
            try:
                value = float(raw_value)
            except ValueError as exc:
                raise ValueError(
                    f"<event kind={kind!r}>: value must be a number,"
                    f" got {raw_value!r}"
                ) from exc
        events.append(Event(
            t_s=_float(elem, "time_h") * 3600.0,
            kind=kind,
            target=elem.get("target") or "",
            value=value,
        ))

    moisture: list[tuple[str, float]] = []
    for elem in root.findall("moisture"):
        moisture.append(
            (elem.get("volume") or "", _float(elem, "rate_g_per_h"))
        )

    exterior_elem = root.find("exterior")
    if exterior_elem is None:
        exterior = Exterior([(0.0, 10.0)], [(0.0, 6.0)])
    else:
        t_series: list[tuple[float, float]] = []
        x_series: list[tuple[float, float]] = []
        for point in exterior_elem.findall("point"):
            t_s = _float(point, "time_h") * 3600.0
            t_series.append((t_s, _float(point, "temp_c")))
            x_series.append((t_s, _float(point, "x_g_per_kg")))
        if not t_series:
            raise ValueError(
                "<exterior>: at least one <point> is required"
            )
        exterior = Exterior(t_series=t_series, x_series=x_series)

    return Building(
        volumes=volumes,
        interfaces=interfaces,
        apertures=apertures,
        heaters=heaters,
        sensors=sensors,
        thermostats=thermostats,
        events=events,
        moisture_sources=moisture,
        exterior=exterior,
        latitude_deg=_float(root, "latitude", 48.8),
        day_of_year=int(_float(root, "day_of_year", 355)),
        clearness=_float(root, "clearness", 1.0),
        label=root.get("label"),
    )


def import_dpe_xml(path: str | Path) -> tuple[Building, list[str]]:
    """Best-effort single-volume aggregation of a DPE audit file.

    Returns (building, warnings). The warnings list every assumption
    the aggregation made; it is never empty.
    """
    tree = ET.parse(str(path))
    root = tree.getroot()
    warnings: list[str] = [
        "dpe import is a best-effort aggregation, not a conformance"
        " claim against any audit standard",
    ]

    ua_total = 0.0
    apertures: list[Aperture] = []
    envelope_surface = 0.0
    for elem in root.iter():
        if elem.tag in ("logement", "dpe"):
            continue
        surface = elem.get("surface")
        u_value = elem.get("u_value")
        if surface is None or u_value is None:
            continue
        s = float(surface)
        u = float(u_value)
        if s <= 0.0 or u < 0.0:
            warnings.append(
                f"<{elem.tag}>: ignored non-physical surface/u_value"
                f" ({surface!r}, {u_value!r})"
            )
            continue
        ua_total += u * s
        envelope_surface += s
        orientation = elem.get("orientation")
        if orientation is not None:
            azimuth = DPE_ORIENTATIONS.get(orientation.strip())
            if azimuth is None:
                warnings.append(
                    f"<{elem.tag}>: orientation {orientation!r} not in"
                    " the 1..8 N..NW clockwise mapping, aperture skipped"
                )
                continue
            warnings.append(
                f"<{elem.tag}>: orientation {orientation} assumed as"
                f" azimuth {azimuth:g} deg (1..8 = N..NW clockwise)"
            )
            if elem.tag not in ("baie", "baie_vitree", "fenetre"):
                continue  # opaque element: no solar aperture
            apertures.append(Aperture(
                id=f"baie_{len(apertures) + 1}",
                volume="logement",
                azimuth_deg=azimuth,
                surface_m2=s,
                g_value=_float(elem, "sw", DPE_DEFAULT_G_VALUE),
            ))
            if elem.get("sw") is None:
                warnings.append(
                    f"<{elem.tag}>: no sw attribute, g_value defaulted"
                    f" to {DPE_DEFAULT_G_VALUE}"
                )

    logement = root.find(".//logement")
    habitable = None
    if logement is not None and logement.get("surface_habitable"):
        habitable = float(logement.get("surface_habitable"))
    if habitable is not None:
        capacity_m2 = habitable
        warnings.append(
            f"capacity: {DPE_DEFAULT_CAPACITY_KJ_PER_M2:g} kJ/K/m2 on"
            f" the habitable surface ({habitable:g} m2)"
        )
    else:
        capacity_m2 = envelope_surface
        warnings.append(
            "no <logement surface_habitable>: capacity computed on the"
            f" envelope surface ({envelope_surface:g} m2)"
        )
    c_j_per_k = DPE_DEFAULT_CAPACITY_KJ_PER_M2 * 1000.0 * capacity_m2
    air_volume_m3 = 2.5 * (habitable if habitable is not None
                           else envelope_surface / 6.0)

    building = Building(
        volumes=[Volume(
            id="logement",
            c_j_per_k=c_j_per_k,
            air_volume_m3=air_volume_m3,
            t_init_c=19.0,
            x_init_g_per_kg=8.0,
        )],
        interfaces=[Interface(
            id="enveloppe",
            volume_a="logement",
            volume_b=None,
            g_closed_w_per_k=ua_total,
            g_open_w_per_k=ua_total,
            q_closed_m3_per_h=0.3 * air_volume_m3,
            q_open_m3_per_h=0.3 * air_volume_m3,
        )],
        apertures=apertures,
        exterior=Exterior([(0.0, 7.0)], [(0.0, 6.0)]),
        label="dpe import (best effort)",
    )
    warnings.append(
        "exterior defaulted to a constant 7 C / 6 g/kg series;"
        " no heater, sensor or thermostat is created"
    )
    return building, warnings


def building_from_dict(data: dict) -> Building:
    """Build a Building from the JSON scenario dictionary shape."""
    for key in ("volumes", "interfaces", "apertures", "heaters",
                "sensors", "thermostats"):
        if key in data and not isinstance(data[key], list):
            raise ValueError(f"{key!r} must be a list")
    volumes = [
        Volume(
            id=v["id"],
            c_j_per_k=float(v["c_j_per_k"]),
            air_volume_m3=float(v["air_volume_m3"]),
            t_init_c=float(v["t_init_c"]),
            x_init_g_per_kg=float(v["x_init_g_per_kg"]),
        )
        for v in data.get("volumes", [])
    ]
    if not volumes:
        raise ValueError("scenario: at least one volume is required")
    interfaces = [
        Interface(
            id=i["id"],
            volume_a=i["volume_a"],
            volume_b=i.get("volume_b"),
            g_closed_w_per_k=float(i["g_closed_w_per_k"]),
            g_open_w_per_k=float(i["g_open_w_per_k"]),
            q_closed_m3_per_h=float(i.get("q_closed_m3_per_h", 0.0)),
            q_open_m3_per_h=float(i.get("q_open_m3_per_h", 0.0)),
            state=float(i.get("state", 0.0)),
        )
        for i in data.get("interfaces", [])
    ]
    apertures = [
        Aperture(
            id=a["id"],
            volume=a["volume"],
            azimuth_deg=float(a["azimuth_deg"]),
            surface_m2=float(a["surface_m2"]),
            g_value=float(a.get("g_value", 0.7)),
            state=a.get("state", "open"),
        )
        for a in data.get("apertures", [])
    ]
    heaters = [
        Heater(
            id=h["id"],
            volume=h["volume"],
            power_w=float(h["power_w"]),
        )
        for h in data.get("heaters", [])
    ]
    sensors = [
        Sensor(
            id=s["id"],
            volume=s["volume"],
            interval_s=float(s["interval_s"]),
            quantity=s.get("quantity", "temperature"),
        )
        for s in data.get("sensors", [])
    ]
    thermostats = [
        Thermostat(
            id=t["id"],
            sensor_id=t["sensor_id"],
            heater_id=t["heater_id"],
            setpoint_c=float(t["setpoint_c"]),
            hysteresis_k=float(t.get("hysteresis_k", 1.0)),
            schedule=[tuple(row) for row in t.get("schedule", [])],
        )
        for t in data.get("thermostats", [])
    ]
    events = [
        Event(
            t_s=float(e["t_s"]),
            kind=e["kind"],
            target=e["target"],
            value=e["value"],
        )
        for e in data.get("events", [])
    ]
    ext = data.get("exterior") or {}
    exterior = Exterior(
        t_series=[tuple(row) for row in ext.get(
            "t_series", [[0.0, 10.0]])],
        x_series=[tuple(row) for row in ext.get(
            "x_series", [[0.0, 6.0]])],
    )
    return Building(
        volumes=volumes,
        interfaces=interfaces,
        apertures=apertures,
        heaters=heaters,
        sensors=sensors,
        thermostats=thermostats,
        events=events,
        moisture_sources=[
            (str(v), float(r)) for v, r in data.get("moisture_sources", [])
        ],
        exterior=exterior,
        latitude_deg=float(data.get("latitude_deg", 48.8)),
        day_of_year=int(data.get("day_of_year", 355)),
        clearness=float(data.get("clearness", 1.0)),
        label=data.get("label"),
    )


def load_json_scenario(path: str | Path) -> Building:
    """Load a JSON scenario file (see scenarios/two_rooms.json)."""
    with open(str(path), encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("scenario json: top level must be an object")
    return building_from_dict(data)
