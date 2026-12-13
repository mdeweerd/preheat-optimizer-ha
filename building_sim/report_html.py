"""Self-contained HTML report of the auto-calibration cycles
(FR-19) over the twenty-day stress suite (FR-20).

render_learning_html() runs the learning simulation of the ten
default rooms (twenty days each, the exterior drifting
progressively from day 11 on) and builds one HTML page with one
inline SVG chart per room: every simulated day on the same
timeline, showing

  - the desired temperature (the daily schedule),
  - the effective setpoint (comfort held from the start of the
    preheat window and during the hold segments, the reduced
    day and night setpoint at comfort - 2 K the rest of the
    time, FR-21),
  - the measured room temperature,
  - the exterior temperature for context,

plus the preheat windows as amber bands, the two target hours of
every day as vertical markers and one round marker on each exact
comfort crossing. The measured and exterior curves are sampled
at the chart resolution; the crossing markers stay exact.

Everything is inline (styles and data): the file opens
standalone in any browser, and CI regenerates it and checks it
byte for byte against the committed copy, so the page always
matches the simulations.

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
    "office_water": "bureau, radiateur à eau",
    "shop_water_slow": "petite boutique, eau lent",
    "hall_water_slow": "grande salle, eau lent",
    "slow_start_flat": "appartement, démarrage très lent",
    "insulated_flat": "appartement isolé",
    "leaky_workshop": "atelier perméable",
    "glass_veranda": "véranda",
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
MINUTES_PER_DAY = 1440
SAMPLE_MIN = 30
Y_TICK_K = 2.0

TARGET_MINUTES = (
    MORNING_H * 60 + MORNING_MIN,
    EVENING_H * 60 + EVENING_MIN,
)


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


def _x(minute: int, total: int) -> int:
    return round(PAD_L + minute * INNER_W / total)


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
    values: list[float | None], lo: float, hi: float, total: int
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
            parts.append(f"M{_x(start, total)} {y}")
        parts.append(f"H{_x(end, total)}")
        previous_end = end
    return " ".join(parts)


def _line_path(
    points: list[tuple[int, float]], lo: float, hi: float,
    total: int,
) -> str:
    """SVG path through (minute, value) points."""
    parts = []
    for minute, value in points:
        x = _x(minute, total)
        y = _y(value, lo, hi)
        parts.append(f"{x} {y}")
    return "M" + " L".join(parts)


def _window_bands(in_window: list[bool],
                  total: int) -> list[str]:
    """One compact path of rects, one per run of consecutive
    preheat-window minutes."""
    if not any(in_window):
        return []
    parts: list[str] = []
    start: int | None = None
    for minute in range(len(in_window) + 1):
        active = minute < len(in_window) and in_window[minute]
        if active and start is None:
            start = minute
        elif not active and start is not None:
            x = _x(start, total)
            parts.append(
                f"M{x} {PAD_T}h{_x(minute, total) - x}"
                f"v{INNER_H}h{_x(start, total) - x}z"
            )
            start = None
    return [
        f'<path d="{" ".join(parts)}" fill="{COL_WINDOW}"'
        ' opacity="0.13"/>'
    ]


def _grid(
    lo: float, hi: float, total: int, days: int
) -> list[str]:
    """Grid lines, tick labels and the target-hour markers of
    every day."""
    parts: list[str] = []
    for day in range(days + 1):
        x = _x(day * MINUTES_PER_DAY, total)
        parts.append(
            f'<line x1="{x}" y1="{PAD_T}" x2="{x}"'
            f' y2="{PAD_T + INNER_H}"'
            f' stroke="{COL_GRID}" stroke-width="1"/>'
        )
        if day < days:
            parts.append(
                f'<text x="{x}" y="{CHART_H - 10}"'
                f' fill="{COL_TEXT}" font-size="22"'
                ' text-anchor="middle">'
                f'J{day + 1}</text>'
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
        value += Y_TICK_K
    targets: list[str] = []
    for day in range(days):
        for offset in TARGET_MINUTES:
            targets.append(
                f"M{_x(day * MINUTES_PER_DAY + offset, total)}"
                f" {PAD_T}V{PAD_T + INNER_H}"
            )
    parts.append(
        f'<path d="{" ".join(targets)}"'
        f' stroke="{COL_TARGET}" stroke-width="1"'
        ' stroke-dasharray="8 10" opacity="0.55"/>'
    )
    for offset in TARGET_MINUTES:
        x = _x(offset, total)
        parts.append(
            f'<text x="{x}" y="{PAD_T - 4}"'
            f' fill="{COL_TARGET}" font-size="22"'
            ' text-anchor="middle">'
            f'{_hhmm(offset)}</text>'
        )
    parts.append(
        f'<text x="{PAD_L - 10}" y="{PAD_T - 4}"'
        f' fill="{COL_TEXT}" font-size="22"'
        ' text-anchor="end">°C</text>'
    )
    return parts


def _crossing_markers(
    reports, comfort_c: float, lo: float, hi: float, total: int
) -> list[str]:
    """One round marker on every exact comfort crossing, in one
    styled group."""
    circles: list[str] = []
    for report in reports:
        for cross in (report.morning_cross_min,
                      report.evening_cross_min):
            if cross is None:
                continue
            x = _x(
                (report.day - 1) * MINUTES_PER_DAY + cross, total
            )
            y = _y(comfort_c, lo, hi)
            circles.append(f'<circle cx="{x}" cy="{y}" r="5"/>')
    if not circles:
        return []
    return [
        f'<g fill="#ffffff" stroke="{COL_MEASURED}"'
        ' stroke-width="2">'
        + "".join(circles)
        + "</g>"
    ]


def _concat(traces, field: str) -> list:
    """The per-minute arrays of every traced day, concatenated
    into one horizon-long array."""
    out = []
    for day in range(1, len(traces) + 1):
        out.extend(getattr(traces[day], field))
    return out


def _measured_points(traces) -> list[tuple[int, float]]:
    """The measured curve sampled at the chart resolution."""
    days = len(traces)
    points = [(0, traces[1].start_temp_c)]
    for day in range(1, days + 1):
        temps = traces[day].temps
        for minute in range(MINUTES_PER_DAY):
            global_minute = (
                (day - 1) * MINUTES_PER_DAY + minute + 1
            )
            if global_minute % SAMPLE_MIN == 0:
                points.append((global_minute, temps[minute]))
    return points


def _exterior_points(traces) -> list[tuple[int, float]]:
    """The exterior curve sampled at the chart resolution."""
    days = len(traces)
    total = days * MINUTES_PER_DAY
    points = []
    for day in range(1, days + 1):
        exterior = traces[day].exterior_c
        for minute in range(MINUTES_PER_DAY):
            global_minute = (day - 1) * MINUTES_PER_DAY + minute
            if global_minute % SAMPLE_MIN == 0:
                points.append((global_minute, exterior[minute]))
    points.append((total, traces[days].exterior_c[-1]))
    return points


def _chart(
    traces,
    reports,
    comfort_c: float,
    label: str,
) -> str:
    """One case as an inline SVG chart inside its figure: every
    simulated day on the same timeline."""
    days = len(traces)
    total = days * MINUTES_PER_DAY
    measured = _measured_points(traces)
    exterior = _exterior_points(traces)
    desired = _concat(traces, "desired_c")
    effective = _concat(traces, "effective_c")
    in_window = _concat(traces, "in_window")

    values = [value for _, value in measured]
    values += [value for _, value in exterior]
    for series in (desired, effective):
        values += [v for v in series if v is not None]
    values.append(comfort_c)
    lo = math.floor(min(values)) - 1
    hi = math.ceil(max(values)) + 1

    svg = [f'<svg viewBox="0 0 {CHART_W} {CHART_H}"'
           ' role="img" aria-label="'
           f'{label}, {days} jours, {comfort_c:g}">']
    svg += _window_bands(in_window, total)
    svg += _grid(lo, hi, total, days)
    svg.append(
        f'<path d="{_line_path(exterior, lo, hi, total)}"'
        f' fill="none" stroke="{COL_EXTERIOR}"'
        ' stroke-width="2" stroke-dasharray="4 6"/>'
    )
    svg.append(
        f'<path d="{_step_path(desired, lo, hi, total)}"'
        f' fill="none" stroke="{COL_DESIRED}"'
        ' stroke-width="3"/>'
    )
    svg.append(
        f'<path d="{_step_path(effective, lo, hi, total)}"'
        f' fill="none" stroke="{COL_EFFECTIVE}"'
        ' stroke-width="3"/>'
    )
    svg.append(
        f'<path d="{_line_path(measured, lo, hi, total)}"'
        f' fill="none" stroke="{COL_MEASURED}"'
        ' stroke-width="3"/>'
    )
    svg += _crossing_markers(reports, comfort_c, lo, hi, total)
    svg.append("</svg>")
    return "\n".join(svg)


def _heater_text(config) -> str:
    """French description of the heater delivery dynamics."""
    spec = config.heater
    if spec.tau_warm_s <= 0.0 and spec.delay_s <= 0.0:
        return (
            f"{spec.label} {_fr(config.power_w, 0)} W :"
            " puissance nominale dès la première minute"
        )
    delay = ""
    if spec.delay_s > 0.0:
        delay = (
            ", démarrage différé de"
            f" {_fr(spec.delay_s / 60.0, 0)} min"
        )
    return (
        f"{spec.label} {_fr(config.power_w, 0)} W : montée en"
        " puissance avec une constante de"
        f" {_fr(spec.tau_warm_s / 60.0, 0)} min,"
        " refroidissement en"
        f" {_fr(spec.tau_cool_s / 60.0, 0)} min"
        f"{delay}"
    )


def _first_day(reports, predicate) -> int | None:
    for report in reports:
        if predicate(report):
            return report.day
    return None


def _caption(config, reports) -> str:
    """French caption of one case, from its reports."""
    exact = _first_day(
        reports,
        lambda r: abs(r.lead_err_learned_pct) < 0.5,
    )
    strict = _first_day(
        reports,
        lambda r: abs(r.lead_err_used_pct) < 0.5,
    )
    last = reports[-1]
    return (
        f"Modèle typique le jour 1 (C = 600 kJ/K, G = 15 W/K),"
        f" modèle exact dès la nuit"
        f" {exact if exact is not None else '-'}"
        f" (erreur de préavis sous 0,5 %), strict dès le"
        f" démarrage"
        f" {strict if strict is not None else '-'} ;"
        f" au jour 20 le préavis en cours est erroné de"
        f" {_fr(last.lead_err_used_pct, 1)} % et le confort est"
        f" atteint à {_hhmm(last.morning_cross_min)}"
        f" et {_hhmm(last.evening_cross_min)}"
        f" (cibles 07:30 et 18:30) ;"
        f" {_fr(reports[0].energy_kwh, 2)} kWh le jour 1,"
        f" {_fr(last.energy_kwh, 2)} kWh le jour 20."
    )


def _summary_row(config, reports, ext_lo: float,
                 ext_hi: float) -> str:
    """Convergence row of one case for the summary table."""
    exact = _first_day(
        reports,
        lambda r: abs(r.lead_err_learned_pct) < 0.5,
    )
    strict = _first_day(
        reports,
        lambda r: abs(r.lead_err_used_pct) < 0.5,
    )
    last = reports[-1]
    return (
        "<tr>"
        f"<td>{config.id}<br><span"
        f' class="muted">{CASE_LABELS.get(config.id, "")}'
        "</span></td>"
        f"<td>{_fr(config.comfort_c, 0)} °C</td>"
        f"<td>{_fr(config.c_j_per_k / 1000.0, 0)} kJ/K,"
        f" {_fr(config.g_w_per_k, 0)} W/K</td>"
        f"<td>{config.heater.label}<br><span"
        ' class="muted">montée'
        f" {_fr(config.heater.tau_warm_s / 60.0, 0)} min,"
        f" refroidissement"
        f" {_fr(config.heater.tau_cool_s / 60.0, 0)} min,"
        f" délai {_fr(config.heater.delay_s / 60.0, 0)}"
        " min</span></td>"
        f"<td>{_fr(config.margin_min, 0)}</td>"
        f"<td>{exact if exact is not None else '-'}</td>"
        f"<td>{strict if strict is not None else '-'}</td>"
        f"<td>{_hhmm(last.morning_cross_min)} /"
        f" {_hhmm(last.evening_cross_min)}</td>"
        f"<td>{_fr(reports[0].energy_kwh, 2)} ->"
        f" {_fr(last.energy_kwh, 2)} kWh</td>"
        f"<td>{_fr(ext_lo, 0)} à {_fr(ext_hi, 0)} °C</td>"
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
.sw-cross { display: inline-block; width: 12px; height: 12px;
            border: 2px solid #dc2626; border-radius: 50%;
            background: #ffffff; }
table { border-collapse: collapse; width: 100%;
        background: #ffffff; font-size: 0.92rem; }
th, td { border: 1px solid #cbd5e1; padding: 6px 8px;
         text-align: left; vertical-align: top; }
th { background: #f8fafc; }
td:nth-child(n+5), th:nth-child(n+5) { text-align: center; }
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
    rows = []
    sections = []
    for config in default_learning_configs():
        reports, traces = run_cycles_traced(
            config, tuple(range(1, config.days + 1))
        )
        ext_values = [
            value for _, value in config.exterior_series()
        ]
        ext_lo = min(ext_values)
        ext_hi = max(ext_values)
        rows.append(
            _summary_row(config, reports, ext_lo, ext_hi)
        )
        sections.append(
            '<section class="case">\n'
            f"<h2>{config.id} : "
            f"{CASE_LABELS.get(config.id, config.id)}</h2>\n"
            '<p class="case-info">'
            "Pièce réelle : C = "
            f"{_fr(config.c_j_per_k / 1000.0, 0)} kJ/K,"
            f" G = {_fr(config.g_w_per_k, 0)} W/K."
            f" {_heater_text(config)}."
            f" Consigne de confort {_fr(config.comfort_c, 0)}"
            " °C, marge "
            f"{_fr(config.margin_min, 0)} min, extérieur de"
            f" {_fr(ext_lo, 0)} à {_fr(ext_hi, 0)} °C sur les"
            " 20 jours.</p>\n"
            + _chart(
                traces,
                reports,
                config.comfort_c,
                CASE_LABELS.get(config.id, config.id),
            )
            + f"\n<figcaption>{_caption(config, reports)}"
            "</figcaption>\n"
            "</section>\n"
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
        '<p class="subtitle">Vingt jours simulés par pièce, dix'
        " pièces, boucle fermée au pas d'une minute, recalibrage"
        " du modèle chaque nuit (FR-18), suite de stress thermique"
        " et radiateurs à eau (FR-20). Page de résultats autonome"
        " (FR-19).</p>\n"
        "<p>Chaque graphique porte les vingt jours de sa pièce"
        " sur la même ligne de temps : la <strong>température"
        " souhaitée</strong> (le planning), la <strong>consigne"
        " effective</strong> suivie par l'optimiseur (le confort"
        " dès l'ouverture de la fenêtre de préchauffage et"
        " pendant les maintenances, la consigne réduite à"
        " confort - 2 K le reste du temps, nuit comprise) et"
        " la"
        " <strong>température mesurée</strong> dans la pièce,"
        " avec la température extérieure en repère. Le jour 1"
        " part du modèle typique (C = 600 kJ/K, G = 15 W/K)."
        " Les jours 1 à 10 répètent le profil extérieur de"
        " base ; les jours 11 à 20 le dérivent progressivement"
        " (interpolation en cosinus, sans palier) : la nuit"
        " descend à -10 °C au jour 15 puis remonte à +10 °C au"
        " jour 20. Les courbes mesurée et extérieure sont"
        " échantillonnées à la résolution du graphique"
        f" ({SAMPLE_MIN} min) ; les marqueurs ronds placent"
        " chaque franchissement exact du confort, compté"
        " uniquement quand la consigne effective est le"
        " confort.</p>\n"
        "<p>Planning quotidien : confort à 07:30 maintenu jusqu'à"
        " 08:15, consigne réduite à confort - 2 K de 08:15 à"
        " 18:30, confort à nouveau à 18:30 maintenu jusqu'à 22:00,"
        " puis consigne réduite à confort - 2 K toute la nuit,"
        " maintenue : la pièce ne décroît jamais librement, la"
        " nuit est régulée comme le reste du jour (FR-21)."
        " Une fenêtre de préchauffage démarrée va jusqu'à son"
        " heure cible : le recalibrage ne peut pas fermer une"
        " fenêtre en cours. Les heures cibles sont"
        " marquées par des traits verticaux, un jour sur la"
        " grille.</p>\n"
        "<p>Dix pièces, des radiateurs électriques (pleine"
        " puissance dès la première minute) et des radiateurs à"
        " eau (montée en puissance progressive, chaleur"
        " résiduelle après l'extinction, démarrage parfois"
        " différé) : l'historique n'enregistre que l'état"
        " commandé, la calibration doit donc absorber la rampe."
        " Les pièces électriques convergent vers le modèle"
        " exact ; les pièces à eau vivent avec un modèle biaisé"
        " qui les fait démarrer trop tôt les nuits les plus"
        " froides, et la chaleur stockée d'un radiateur à eau"
        " lent dépasse le confort après un démarrage avancé ;"
        " les jours les plus doux, ces mêmes radiateurs"
        " franchissent le confort avec quelques minutes de"
        " retard, le préavis appris étant calé sur un régime"
        " plus froid.</p>\n"
        '<ul class="legend">\n'
        '<li><span class="sw sw-desired"></span>température'
        " souhaitée (planning)</li>\n"
        '<li><span class="sw sw-effective"></span>consigne'
        " effective (préchauffage)</li>\n"
        '<li><span class="sw sw-measured"></span>température'
        " mesurée (échantillonnée)</li>\n"
        '<li><span class="sw sw-exterior"></span>température'
        " extérieure</li>\n"
        '<li><span class="sw sw-window"></span>fenêtre de'
        " préchauffage</li>\n"
        '<li><span class="sw sw-target"></span>heures cibles'
        " (07:30, 18:30)</li>\n"
        '<li><span class="sw sw-cross"></span>franchissement'
        " exact du confort</li>\n"
        "</ul>\n"
        "<table>\n<tr><th>Pièce</th><th>Confort</th><th>Pièce"
        " réelle (C, G)</th><th>Chauffage</th><th>Marge"
        " (min)</th><th>Nuit du modèle exact"
        " (&lt; 0,5 %)</th><th>Démarrage strict"
        " (&lt; 0,5 %)</th><th>Croisements jour 20"
        " (matin / soir)</th><th>Énergie jour 1 -> jour"
        " 20</th><th>Extérieur (20 jours)</th></tr>\n"
        + "".join(rows)
        + "</table>\n"
        + "".join(sections)
        + "<footer>Page autonome : styles et données inclus,"
        " aucune ressource externe. Générée par"
        " building_sim/report_html.py :"
        " <code>python3 -m building_sim.run --preheat-report"
        " [fichier]</code>. La CI régénère la page et vérifie"
        " qu'elle est identique octet par octet au fichier"
        " versionné.</footer>\n"
        "</main>\n</body>\n</html>\n"
    )
