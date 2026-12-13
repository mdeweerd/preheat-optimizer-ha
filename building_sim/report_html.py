"""Self-contained HTML report of the auto-calibration cycles (FR-19).

render_learning_html() runs the ten-cycle learning simulation of
the three default rooms and builds one HTML page with inline SVG
charts. Per traced day (the first day on the typical model, the
last day on the learned model) each chart shows:

  - the desired temperature (the daily schedule),
  - the effective setpoint (comfort held from the start of the
    preheat window and during the hold segments, the reduced
    daytime setpoint, no setpoint overnight),
  - the measured room temperature,
  - the exterior temperature for context,

plus the preheat windows as amber bands and the two target hours
as vertical markers. Everything is inline (styles and data): the
file opens standalone in any browser, and CI regenerates it and
checks it byte for byte against the committed copy, so the page
always matches the simulations.

    python3 -m building_sim.run --preheat-report [path]
"""

from __future__ import annotations

import math

from .preheat_learning import (
    EVENING_H,
    EVENING_MIN,
    MORNING_H,
    MORNING_MIN,
    default_learning_configs,
    run_cycles_traced,
)

DEFAULT_REPORT_PATH = "docs/preheat_learning_results.html"

CASE_LABELS = {
    "office_like": "bureau",
    "small_shop": "petite boutique",
    "big_hall": "grande salle",
}

COL_DESIRED = "#1d4ed8"
COL_EFFECTIVE = "#047857"
COL_MEASURED = "#dc2626"
COL_EXTERIOR = "#64748b"
COL_WINDOW = "#f59e0b"
COL_TARGET = "#6b7280"
COL_GRID = "#e2e8f0"
COL_TEXT = "#475569"

CHART_W = 1600
CHART_H = 380
PAD_L = 64
PAD_R = 18
PAD_T = 20
PAD_B = 36
INNER_W = CHART_W - PAD_L - PAD_R
INNER_H = CHART_H - PAD_T - PAD_B
MINUTES = 1440


def _fr(value: float, digits: int) -> str:
    """French number formatting: comma as decimal separator
    (and no negative zero)."""
    if round(value, digits) == 0.0:
        value = 0.0
    return f"{value:.{digits}f}".replace(".", ",")


def _hhmm(minute: int | None) -> str:
    if minute is None:
        return "non atteint"
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _x(minute: int) -> int:
    return round(PAD_L + minute * INNER_W / MINUTES)


def _y(value: float, lo: float, hi: float) -> int:
    return round(PAD_T + (hi - value) * INNER_H / (hi - lo))


def _step_segments(
    values: list[float | None],
) -> list[tuple[int, int, float]]:
    """Constant-value runs of a per-minute step series:
    [(minute_start, minute_end_exclusive, value)]."""
    segments: list[tuple[int, int, float]] = []
    start = 0
    value = values[0]
    for minute in range(1, len(values)):
        if values[minute] != value:
            if value is not None:
                segments.append((start, minute, value))
            start = minute
            value = values[minute]
    if value is not None:
        segments.append((start, len(values), value))
    return segments


def _step_path(
    values: list[float | None], lo: float, hi: float
) -> str:
    """SVG path of a step series: horizontal runs, vertical
    risers between consecutive runs, breaks at the gaps."""
    parts: list[str] = []
    previous_end: int | None = None
    for start, end, value in _step_segments(values):
        y = _y(value, lo, hi)
        if parts and previous_end == start:
            parts.append(f"V{y}")
        else:
            parts.append(f"M{_x(start)} {y}")
        parts.append(f"H{_x(end)}")
        previous_end = end
    return " ".join(parts)


def _line_path(
    points: list[tuple[int, float]], lo: float, hi: float
) -> str:
    """SVG path through (minute, value) points."""
    parts = []
    for minute, value in points:
        x = _x(minute)
        y = _y(value, lo, hi)
        parts.append(f"{x} {y}")
    return "M" + " L".join(parts)


def _window_bands(in_window: list[bool]) -> list[str]:
    """One rect per run of consecutive preheat-window minutes."""
    rects: list[str] = []
    start: int | None = None
    for minute in range(MINUTES + 1):
        active = minute < MINUTES and in_window[minute]
        if active and start is None:
            start = minute
        elif not active and start is not None:
            rects.append(
                f'<rect x="{_x(start)}" y="{PAD_T}"'
                f' width="{_x(minute) - _x(start)}"'
                f' height="{INNER_H}" fill="{COL_WINDOW}"'
                ' opacity="0.13"/>'
            )
            start = None
    return rects


def _grid(
    lo: float, hi: float, target_minutes: tuple[int, ...]
) -> list[str]:
    """Grid lines, tick labels and the target-hour markers."""
    parts: list[str] = []
    for minute in range(0, MINUTES + 1, 120):
        x = _x(minute)
        parts.append(
            f'<line x1="{x}" y1="{PAD_T}" x2="{x}"'
            f' y2="{PAD_T + INNER_H}"'
            f' stroke="{COL_GRID}" stroke-width="1"/>'
        )
        if minute % 240 == 0:
            parts.append(
                f'<text x="{x}" y="{CHART_H - 10}"'
                f' fill="{COL_TEXT}" font-size="22"'
                ' text-anchor="middle">'
                f'{minute // 60:02d}:00</text>'
            )
    value = lo
    while value <= hi:
        y = _y(value, lo, hi)
        parts.append(
            f'<line x1="{PAD_L}" y1="{y}" x2="{PAD_L + INNER_W}"'
            f' y2="{y}" stroke="{COL_GRID}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{PAD_L - 10}" y="{y + 7}"'
            f' fill="{COL_TEXT}" font-size="22"'
            ' text-anchor="end">'
            f'{_fr(value, 0)}</text>'
        )
        value += 2.0
    for minute in target_minutes:
        x = _x(minute)
        parts.append(
            f'<line x1="{x}" y1="{PAD_T}" x2="{x}"'
            f' y2="{PAD_T + INNER_H}"'
            f' stroke="{COL_TARGET}" stroke-width="2"'
            ' stroke-dasharray="10 8"/>'
        )
        parts.append(
            f'<text x="{x}" y="{PAD_T - 4}"'
            f' fill="{COL_TARGET}" font-size="22"'
            ' text-anchor="middle">'
            f'{_hhmm(minute)}</text>'
        )
    parts.append(
        f'<text x="{PAD_L - 10}" y="{PAD_T - 4}"'
        f' fill="{COL_TEXT}" font-size="22"'
        ' text-anchor="end">°C</text>'
    )
    return parts


def _chart(
    trace,
    caption: str,
    target_minutes: tuple[int, ...],
) -> str:
    """One day as an inline SVG chart inside its figure."""
    values = [trace.start_temp_c]
    values += trace.temps
    values += trace.exterior_c
    for series in (trace.desired_c, trace.effective_c):
        values += [v for v in series if v is not None]
    lo = math.floor(min(values)) - 1
    hi = math.ceil(max(values)) + 1

    measured = [(0, trace.start_temp_c)]
    measured += [
        (minute + 1, trace.temps[minute])
        for minute in range(MINUTES)
    ]
    exterior = [
        (minute, trace.exterior_c[minute])
        for minute in range(MINUTES)
    ] + [(MINUTES, trace.exterior_c[-1])]

    svg = [f'<svg viewBox="0 0 {CHART_W} {CHART_H}"'
           ' role="img" aria-label="'
           f'{trace.day}, {trace.comfort_c:g}">']
    svg += _window_bands(trace.in_window)
    svg += _grid(lo, hi, target_minutes)
    svg.append(
        f'<path d="{_line_path(exterior, lo, hi)}"'
        f' fill="none" stroke="{COL_EXTERIOR}"'
        ' stroke-width="2" stroke-dasharray="4 6"/>'
    )
    svg.append(
        f'<path d="{_step_path(trace.desired_c, lo, hi)}"'
        f' fill="none" stroke="{COL_DESIRED}"'
        ' stroke-width="3"/>'
    )
    svg.append(
        f'<path d="{_step_path(trace.effective_c, lo, hi)}"'
        f' fill="none" stroke="{COL_EFFECTIVE}"'
        ' stroke-width="3"/>'
    )
    svg.append(
        f'<path d="{_line_path(measured, lo, hi)}"'
        f' fill="none" stroke="{COL_MEASURED}"'
        ' stroke-width="3"/>'
    )
    svg.append("</svg>")
    return (
        "<figure>\n"
        + "\n".join(svg)
        + f"\n<figcaption>{caption}</figcaption>\n"
        "</figure>\n"
    )


def _caption(report, day: int) -> str:
    """French caption of one traced day, from its DayReport."""
    model = "typique" if day == 1 else "appris"
    return (
        f"Jour {day} : modèle {model}"
        f" C = {_fr(report.c_used / 1000.0, 0)} kJ/K,"
        f" G = {_fr(report.g_used, 0)} W/K,"
        f" erreur de préavis"
        f" {_fr(report.lead_err_used_pct, 1)} % ;"
        f" confort atteint à {_hhmm(report.morning_cross_min)}"
        f" et {_hhmm(report.evening_cross_min)} ;"
        f" {_fr(report.energy_kwh, 2)} kWh."
    )


def _summary_row(config, reports) -> str:
    """Convergence row of one case for the summary table."""
    exact = next(
        r.day for r in reports
        if abs(r.lead_err_learned_pct) < 0.5
    )
    strict = next(
        r.day for r in reports
        if abs(r.lead_err_used_pct) < 0.5
    )
    last = reports[-1]
    ext_values = [v for _, v in config.ext_day_series]
    return (
        "<tr>"
        f"<td>{config.id}<br><span"
        f" class=\"muted\">{CASE_LABELS.get(config.id, '')}</span></td>"
        f"<td>{_fr(config.comfort_c, 0)} °C</td>"
        f"<td>{_fr(config.c_j_per_k / 1000.0, 0)} kJ/K,"
        f" {_fr(config.g_w_per_k, 0)} W/K,"
        f" {_fr(config.power_w, 0)} W</td>"
        f"<td>{exact}</td>"
        f"<td>{strict}</td>"
        f"<td>{_hhmm(last.morning_cross_min)} /"
        f" {_hhmm(last.evening_cross_min)}</td>"
        f"<td>{_fr(reports[0].energy_kwh, 2)} ->"
        f" {_fr(last.energy_kwh, 2)} kWh</td>"
        f"<td>{_fr(min(ext_values), 0)} à"
        f" {_fr(max(ext_values), 0)} °C</td>"
        "</tr>\n"
    )


_CSS = """
body { font-family: system-ui, -apple-system, "Segoe UI", Roboto,
       "Helvetica Neue", Arial, sans-serif;
       margin: 0; background: #f1f5f9; color: #0f172a; }
main { max-width: 1080px; margin: 0 auto; padding: 24px 16px
       48px 16px; }
h1 { font-size: 1.6rem; margin-bottom: 2px; }
h2 { font-size: 1.2rem; margin: 0 0 8px 0; }
.subtitle { color: #475569; margin-top: 0; }
p { line-height: 1.5; }
.legend { list-style: none; display: flex; flex-wrap: wrap;
          gap: 8px 22px; padding: 0; margin: 12px 0 18px 0;
          font-size: 0.95rem; }
.legend li { display: flex; align-items: center; gap: 8px; }
.sw { display: inline-block; width: 34px; height: 0;
      border-top: 4px solid; }
.sw-desired { border-color: #1d4ed8; }
.sw-effective { border-color: #047857; }
.sw-measured { border-color: #dc2626; }
.sw-exterior { border-color: #64748b; border-top-style: dashed; }
.sw-window { background: #f59e0b; opacity: 0.35; height: 14px;
             border: none; }
.sw-target { border: none; height: 14px;
             border-left: 3px dashed #6b7280; width: 22px;
             background: none; }
table { border-collapse: collapse; width: 100%;
        background: #ffffff; font-size: 0.92rem; }
th, td { border: 1px solid #cbd5e1; padding: 6px 8px;
         text-align: left; vertical-align: top; }
th { background: #f8fafc; }
td:nth-child(n+4), th:nth-child(n+4) { text-align: center; }
.case { background: #ffffff; border: 1px solid #e2e8f0;
        border-radius: 8px; padding: 16px 18px; margin: 22px 0; }
.case-info { color: #475569; font-size: 0.95rem;
             margin: 0 0 10px 0; }
figure { margin: 0; }
figcaption { color: #334155; font-size: 0.95rem;
             margin-top: 8px; line-height: 1.45; }
svg { display: block; width: 100%; height: auto; }
.muted { color: #64748b; font-size: 0.85rem; }
footer { color: #64748b; font-size: 0.88rem; margin-top: 30px; }
"""


def render_learning_html() -> str:
    """Run the learning simulations and build the report page."""
    target_minutes = (
        MORNING_H * 60 + MORNING_MIN,
        EVENING_H * 60 + EVENING_MIN,
    )
    rows = []
    sections = []
    for config in default_learning_configs():
        reports, traces = run_cycles_traced(
            config, (1, config.days)
        )
        rows.append(_summary_row(config, reports))
        ext_values = [v for _, v in config.ext_day_series]
        charts = []
        for day in (1, config.days):
            charts.append(
                _chart(
                    traces[day],
                    _caption(reports[day - 1], day),
                    target_minutes,
                )
            )
        sections.append(
            "<section class=\"case\">\n"
            f"<h2>{config.id} : "
            f"{CASE_LABELS.get(config.id, config.id)}</h2>\n"
            "<p class=\"case-info\">"
            f"Pièce réelle : C = "
            f"{_fr(config.c_j_per_k / 1000.0, 0)} kJ/K,"
            f" G = {_fr(config.g_w_per_k, 0)} W/K,"
            f" radiateur {_fr(config.power_w, 0)} W."
            f" Consigne de confort {_fr(config.comfort_c, 0)} °C,"
            f" marge {_fr(config.margin_min, 0)} min,"
            " extérieur de "
            f"{_fr(min(ext_values), 0)} à"
            f" {_fr(max(ext_values), 0)} °C.</p>\n"
            + "\n".join(charts)
            + "</section>\n"
        )

    return (
        "<!DOCTYPE html>\n"
        '<html lang="fr">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,'
        ' initial-scale=1">\n'
        "<title>Préchauffage : résultats de"
        " l'auto-calibrage</title>\n"
        f"<style>{_CSS}</style>\n"
        "</head>\n<body>\n<main>\n"
        "<h1>Préchauffage : résultats de l'auto-calibrage</h1>\n"
        '<p class="subtitle">Dix cycles simulés par pièce, boucle'
        " fermée au pas d'une minute, recalibrage du modèle chaque"
        " nuit (FR-18). Page de résultats autonome"
        " (FR-19).</p>\n"
        "<p>Chaque graphique montre une journée simulée : la"
        " <strong>température souhaitée</strong> (le planning), la"
        " <strong>consigne effective</strong> suivie par"
        " l'optimiseur (le confort dès l'ouverture de la fenêtre de"
        " préchauffage et pendant les maintenances, la consigne"
        " réduite en journée, aucune consigne la nuit) et la"
        " <strong>température mesurée</strong> dans la pièce, avec"
        " la température extérieure en repère. Le premier jour part"
        " du modèle typique (C = 600 kJ/K, G = 15 W/K) : le"
        " préchauffage se trompe et la maintenance rattrape."
        " Le dixième jour, le modèle appris place la fenêtre pour"
        " croiser le confort pile à l'heure cible.</p>\n"
        "<p>Planning quotidien : confort à 07:30 maintenu jusqu'à"
        " 08:15, consigne réduite à confort - 2 K de 08:15 à"
        " 18:30, confort à nouveau à 18:30 maintenu jusqu'à 22:00,"
        " décroissance libre la nuit. Les heures cibles sont"
        " marquées par des traits verticaux.</p>\n"
        '<ul class="legend">\n'
        '<li><span class="sw sw-desired"></span>température'
        " souhaitée (planning)</li>\n"
        '<li><span class="sw sw-effective"></span>consigne'
        " effective (préchauffage)</li>\n"
        '<li><span class="sw sw-measured"></span>température'
        " mesurée</li>\n"
        '<li><span class="sw sw-exterior"></span>température'
        " extérieure</li>\n"
        '<li><span class="sw sw-window"></span>fenêtre de'
        " préchauffage</li>\n"
        '<li><span class="sw sw-target"></span>heure cible'
        " (07:30, 18:30)</li>\n"
        "</ul>\n"
        "<table>\n<tr><th>Pièce</th><th>Confort</th><th>Pièce"
        " réelle (C, G, radiateur)</th><th>Nuits"
        " d'apprentissage</th><th>Démarrages jusqu'au strict"
        " (&lt; 0,5 %)</th><th>Croisements jour 10"
        " (matin / soir)</th><th>Énergie jour 1 -> jour 10</th>"
        "<th>Extérieur</th></tr>\n"
        + "".join(rows)
        + "</table>\n"
        + "\n".join(sections)
        + "<footer>Page autonome : styles et données inclus,"
        " aucune ressource externe. Générée par"
        " building_sim/report_html.py :"
        " <code>python3 -m building_sim.run --preheat-report"
        " [fichier]</code>. La CI régénère la page et vérifie"
        " qu'elle est identique octet par octet au fichier"
        " versionné.</footer>\n"
        "</main>\n</body>\n</html>\n"
    )
