"""building-thermal-sim: multi-volume building thermal simulator.

Stdlib-only package: volumes, variable interfaces, solar gains with
shade states, discrete sensors, on/off heaters, moisture sources,
scenario builders and XML/JSON importers. See docs/SPECIFICATION.md
for the numbered requirements.
"""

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
from .simulate import Result, Simulation

__all__ = [
    "Aperture",
    "Building",
    "Event",
    "Exterior",
    "Heater",
    "Interface",
    "Result",
    "Sensor",
    "Simulation",
    "Thermostat",
    "Volume",
]
