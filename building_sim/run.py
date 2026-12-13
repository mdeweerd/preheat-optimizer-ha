"""CLI: run a scenario or an imported building (FR-9).

    python3 -m building_sim.run --list
    python3 -m building_sim.run --scenario office_fixed_start
    python3 -m building_sim.run --json scenarios/two_rooms.json
    python3 -m building_sim.run --custom-xml building.xml --duration 86400
    python3 -m building_sim.run --dpe-xml audit.xml --duration 86400
    python3 -m building_sim.run --scenario solar_shutters_day --csv out.csv
    python3 -m building_sim.run --preheat-matrix
    python3 -m building_sim.run --preheat-matrix --csv matrix.csv
    python3 -m building_sim.run --preheat-learn
    python3 -m building_sim.run --preheat-report results.html
"""

from __future__ import annotations

import argparse
import csv
import sys

from .audit_import import import_custom_xml, import_dpe_xml, load_json_scenario
from .model import Building
from .preheat_learning import default_learning_configs, run_cycles
from .preheat_matrix import matrix_csv, run_matrix
from .report_html import DEFAULT_REPORT_PATH, render_learning_html
from .scenarios import SCENARIOS
from .simulate import Simulation

DAY_DEFAULT = 86_400.0


def _print_result(result, building: Building, dt_s: float,
                  steps: int) -> None:
    print(f"building: {building.label or '(unlabeled)'}")
    print(f"simulated {result.times[-1] / 3600.0:.2f} h in dt={dt_s:g}s"
          f" steps ({steps} steps), volumes: {len(building.volumes)}")
    for volume in building.volumes:
        stats = result.summary(volume.id)
        rh = result.humidity_rh[volume.id]
        print(f"  {volume.id}: T min/mean/max = "
              f"{stats['t_min_c']:.2f}/{stats['t_mean_c']:.2f}/"
              f"{stats['t_max_c']:.2f} C, RH {min(rh):.0f}-{max(rh):.0f} %,"
              f" solar {result.solar_kwh[volume.id]:.2f} kWh")
    for heater in building.heaters:
        print(f"  heater {heater.id} ({heater.volume},"
              f" {heater.power_w:g} W):"
              f" {result.energy_kwh[heater.id]:.2f} kWh")
    for sensor in building.sensors:
        print(f"  sensor {sensor.id} ({sensor.quantity}):"
              f" {len(result.samples[sensor.id])} samples of"
              f" {sensor.interval_s:g} s")


def _csv(result, building: Building, path: str) -> None:
    fields = ["time_s"]
    for volume in building.volumes:
        fields += [f"T_{volume.id}_C", f"RH_{volume.id}_pct"]
    for heater in building.heaters:
        fields.append(f"on_{heater.id}")
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        for index, t in enumerate(result.times):
            row = [f"{t:.0f}"]
            for volume in building.volumes:
                row += [
                    f"{result.temps[volume.id][index]:.3f}",
                    f"{result.humidity_rh[volume.id][index]:.2f}",
                ]
            for heater in building.heaters:
                row.append("1" if result.heater_on[heater.id][index]
                           else "0")
            writer.writerow(row)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Multi-volume building thermal simulator")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--list", action="store_true",
                        help="list the available scenarios")
    source.add_argument("--scenario",
                        help="run a named scenario (see --list)")
    source.add_argument("--json", metavar="PATH",
                        help="run a JSON scenario file")
    source.add_argument("--custom-xml", metavar="PATH",
                        help="run a custom XML building file")
    source.add_argument("--dpe-xml", metavar="PATH",
                        help="run a DPE audit XML file (best effort)")
    source.add_argument("--preheat-matrix", action="store_true",
                        help="run the ten-configuration preheat"
                             " validation matrix (FR-17)")
    source.add_argument("--preheat-learn", action="store_true",
                        help="run the auto-calibration cycles:"
                             " twenty closed-loop days per case"
                             " over ten rooms, from typical"
                             " values, with the maintained"
                             " night setback (FR-18, FR-20,"
                             " FR-21)")
    source.add_argument("--preheat-report", nargs="?",
                        const=DEFAULT_REPORT_PATH, metavar="PATH",
                        help="write the self-contained HTML report"
                             " of the learning simulations"
                             " (default: "
                             + DEFAULT_REPORT_PATH + ") (FR-19)")
    parser.add_argument("--duration", type=float, default=None,
                        help=f"simulation duration in s (scenario"
                             f" default otherwise, else {DAY_DEFAULT:.0f})")
    parser.add_argument("--dt", type=float, default=60.0,
                        help="time step in s (default: 60)")
    parser.add_argument("--csv", metavar="PATH",
                        help="write the full history to a CSV file")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    if args.list:
        for name, (_builder, description, duration_s, dt_s) in (
                SCENARIOS.items()):
            print(f"{name}: {description}"
                  f" (default {duration_s / 3600.0:g} h,"
                  f" dt {dt_s:g} s)")
        return 0
    if args.preheat_matrix:
        results = run_matrix()
        for result in results:
            print(result.summary_line())
        if args.csv:
            matrix_csv(results, args.csv)
        return 0
    if args.preheat_learn:
        for config in default_learning_configs():
            print(f"[learn] {config.id}: comfort"
                  f" {config.comfort_c:g} C, true"
                  f" C={config.c_j_per_k / 1000.0:g} kJ/K"
                  f" G={config.g_w_per_k:g} W/K,"
                  f" starts from C=600 kJ/K G=15 W/K")
            for report in run_cycles(config):
                print(f"[learn] {report.summary_line()}")
        return 0
    if args.preheat_report is not None:
        html = render_learning_html()
        with open(args.preheat_report, "w",
                  encoding="utf-8") as handle:
            handle.write(html)
        print(f"[report] wrote {len(html)} bytes to"
              f" {args.preheat_report}")
        return 0

    building: Building
    duration = args.duration
    dt = args.dt
    if args.scenario is not None:
        if args.scenario not in SCENARIOS:
            print(f"unknown scenario {args.scenario!r};"
                  f" known: {sorted(SCENARIOS)}", file=sys.stderr)
            return 2
        _, _, duration_s, dt_s = SCENARIOS[args.scenario]
        building = SCENARIOS[args.scenario][0]()
        if duration is None:
            duration = duration_s
    elif args.json is not None:
        building = load_json_scenario(args.json)
    elif args.custom_xml is not None:
        building = import_custom_xml(args.custom_xml)
    else:  # --dpe-xml
        building, warnings = import_dpe_xml(args.dpe_xml)
        for warning in warnings:
            print(f"dpe: {warning}")
    if duration is None:
        duration = DAY_DEFAULT

    simulation = Simulation(building, dt_s=dt, duration_s=duration)
    result = simulation.run()
    _print_result(result, building, dt, steps=len(result.times))
    if args.csv:
        _csv(result, building, args.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
