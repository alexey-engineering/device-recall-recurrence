"""Render the results as a macro-free Excel dashboard with native charts.

Every figure shown is a formula pointing at the "Datos" sheet, so the workbook can be audited.
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell

from .analysis import BANDS, REFERENCE_CAUSE

BLACK, WHITE, GRID = "#000000", "#FFFFFF", "#D4D4D8"
BLUE, CORAL, VIOLET, CYAN = "#2F5BFF", "#FF4D4D", "#7C3AED", "#00B8F0"
DISPLAY, BODY = "Arial Black", "Arial"
PCT = '0 %'
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre")
BAND_STYLE = {"1": ("1.er retiro", CYAN), "2": ("2.º retiro", BLUE),
              "3-4": ("3.º o 4.º", VIOLET), "5+": ("5.º o más", CORAL)}
SPECIALTIES = {
    "Anesthesiology": "Anestesiología", "Cardiovascular": "Cardiovascular",
    "Clinical Chemistry": "Química clínica", "Clinical Toxicology": "Toxicología clínica",
    "Dental": "Odontología", "Ear, Nose, Throat": "Otorrinolaringología",
    "Gastroenterology, Urology": "Gastroenterología y urología",
    "General Hospital": "Hospital general", "General, Plastic Surgery": "Cirugía general y plástica",
    "Hematology": "Hematología", "Immunology": "Inmunología", "Medical Genetics": "Genética médica",
    "Microbiology": "Microbiología", "Neurology": "Neurología",
    "Obstetrics/Gynecology": "Ginecología y obstetricia", "Ophthalmic": "Oftalmología",
    "Orthopedic": "Ortopedia", "Pathology": "Patología", "Physical Medicine": "Medicina física",
    "Radiology": "Radiología", "Unknown": "Sin especialidad asignada",
}


def whole(share: float) -> int:
    """Percentage rounded half up, matching how Excel displays it."""
    return int(share * 100 + 0.5)


def decimal(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


class Book:
    """Thin layer over xlsxwriter: cached formats, hard-shadow panels and linked cells."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        # Text is never promoted to formulas or links, which blocks spreadsheet injection.
        self.wb = xlsxwriter.Workbook(path, {"strings_to_formulas": False, "strings_to_urls": False,
                                             "strings_to_numbers": False})
        self._formats = {}

    def fmt(self, **props):
        props = {"font_name": BODY, "font_size": 11, "valign": "vcenter"} | props
        key = tuple(sorted(props.items()))
        if key not in self._formats:
            self._formats[key] = self.wb.add_format(props)
        return self._formats[key]

    def sheet(self, name: str, columns: list[int], tab: str):
        ws = self.wb.add_worksheet(name)
        ws.hide_gridlines(2)
        ws.set_tab_color(tab)
        for i, width in enumerate(columns):
            ws.set_column_pixels(i, i, width)
        ws.set_landscape()
        ws.set_paper(9)
        ws.fit_to_pages(1, 1)
        ws.set_margins(0.3, 0.3, 0.3, 0.3)
        return ws

    def panel(self, ws, r0: int, c0: int, r1: int, c1: int, fill: str = WHITE) -> None:
        """Thick-bordered block with a flat offset shadow on column c1+1 and row r1+1."""
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                edges = {side: 5 for side, on in (("top", r == r0), ("bottom", r == r1),
                                                  ("left", c == c0), ("right", c == c1)) if on}
                ws.write_blank(r, c, None, self.fmt(bg_color=fill, **edges))
        shadow = self.fmt(bg_color=BLACK)
        for r in range(r0 + 1, r1 + 2):
            ws.write_blank(r, c1 + 1, None, shadow)
        for c in range(c0 + 1, c1 + 2):
            ws.write_blank(r1 + 1, c, None, shadow)

    def put(self, ws, r0: int, c0: int, r1: int, c1: int, value, *, link: tuple | None = None, **props):
        """Write text, or a formula to a Datos cell (link = (formula, cached value)), merging if needed."""
        fmt = self.fmt(**props)
        if (r0, c0) != (r1, c1):
            ws.merge_range(r0, c0, r1, c1, "", fmt)
        if link:
            ws.write_formula(r0, c0, link[0], fmt, link[1])
        elif isinstance(value, str):
            ws.write_string(r0, c0, value, fmt)
        else:
            ws.write_number(r0, c0, value, fmt)


class DataSheet:
    """The single place where numbers are stored; everything else links here."""

    def __init__(self, book: Book):
        self.book, self.row, self.cells, self.ranges = book, 0, {}, {}
        self.ws = None

    def create(self) -> None:
        self.ws = self.book.sheet("Datos", [300] + [120] * 10, BLACK)
        self.book.put(self.ws, 0, 0, 0, 9, "Datos que alimentan el dashboard. Porcentajes guardados como fracciones.",
                      bold=True, font_size=12)
        self.row = 2

    def table(self, name: str, headers: list[str], rows: list[list]) -> None:
        head = self.book.fmt(bold=True, font_color=WHITE, bg_color=BLACK, border=1, text_wrap=True)
        for c, text in enumerate(headers):
            self.ws.write_string(self.row, c, text, head)
        first = self.row + 1
        for r, row in enumerate(rows, start=first):
            for c, value in enumerate(row):
                number = isinstance(value, (int, float))
                cell = self.book.fmt(border=1, num_format="0.0000" if isinstance(value, float) else "#,##0")
                (self.ws.write_number if number else self.ws.write_string)(r, c, value, cell)
                self.cells[name, row[0], c] = (f"=Datos!{xl_rowcol_to_cell(r, c, True, True)}", value)
        self.ranges[name] = (first, first + len(rows) - 1)
        self.row = first + len(rows) + 1

    def link(self, name: str, key, column: int) -> tuple:
        return self.cells[name, key, column]

    def ref(self, name: str, column: int, first: int | None = None, last: int | None = None) -> list:
        start, end = self.ranges[name]
        return ["Datos", start if first is None else start + first, column,
                end if last is None else start + last, column]


def group_rows(groups: dict[str, dict], label=lambda k: k) -> list[list]:
    ordered = sorted(groups.items(), key=lambda kv: -kv[1]["y5"])
    return [[label(k), g["recalls"], g["manufacturers"], g["y1"], g["y3"], g["y5"],
             g["y5_low"], g["y5_high"], g["y5"] - g["y5_low"],
             g["y5_high"] - g["y5"]] for k, g in ordered]


GROUP_HEADERS = ["Grupo", "Retiros cerrados", "Fabricantes", "1 año", "3 años", "5 años",
                 "IC 95 % inf.", "IC 95 % sup.", "Error inf.", "Error sup."]


def bar_chart(book: Book, data: DataSheet, name: str, rows: list[list], color: str, size: tuple[int, int]):
    """Horizontal bars with 95% intervals; only the leading category carries color."""
    chart = book.wb.add_chart({"type": "bar"})
    labels = [{"font": {"name": BODY, "size": 11, "bold": True,
                        "color": WHITE if i == 0 and color == VIOLET else BLACK}} for i in range(len(rows))]
    chart.add_series({
        "name": "Reincidencia a 5 años", "categories": data.ref(name, 0), "values": data.ref(name, 5),
        "fill": {"color": WHITE}, "border": {"color": BLACK, "width": 2.25}, "gap": 45,
        "points": [{"fill": {"color": color if i == 0 else WHITE}, "border": {"color": BLACK, "width": 2.25}}
                   for i in range(len(rows))],
        "data_labels": {"value": True, "position": "inside_base", "num_format": PCT, "custom": labels,
                        "font": {"name": BODY, "size": 11, "bold": True}},
        "x_error_bars": {"type": "custom", "end_style": 0, "line": {"color": BLACK, "width": 2.5},
                         "plus_values": [r[9] for r in rows], "minus_values": [r[8] for r in rows]},
    })
    chart.set_y_axis({"reverse": True, "num_font": {"name": BODY, "size": 11, "bold": True, "color": BLACK},
                      "line": {"color": BLACK, "width": 2.5}, "major_tick_mark": "none"})
    chart.set_x_axis({"min": 0, "max": 1, "major_unit": 0.25, "num_format": PCT, "label_position": "high",
                      "num_font": {"name": BODY, "size": 10, "color": BLACK},
                      "major_gridlines": {"visible": True, "line": {"color": GRID, "width": 0.75}},
                      "line": {"none": True}, "major_tick_mark": "none"})
    chart.set_legend({"none": True})
    finish(chart, size)
    return chart


def finish(chart, size: tuple[int, int]) -> None:
    chart.set_chartarea({"border": {"none": True}, "fill": {"color": WHITE}})
    chart.set_plotarea({"fill": {"none": True}})
    chart.set_size({"width": size[0], "height": size[1]})


def curve_chart(book: Book, data: DataSheet, curves: dict[str, list[float]], size: tuple[int, int]):
    chart = book.wb.add_chart({"type": "scatter", "subtype": "straight"})
    for i, key in enumerate(BANDS, start=1):
        name, color = BAND_STYLE[key]
        last = len(curves[key]) - 1
        chart.add_series({
            "name": name, "categories": data.ref("curvas", 0), "values": data.ref("curvas", i),
            "line": {"color": color, "width": 3.5},
            "data_labels": {"value": True, "position": "right",
                            "font": {"name": BODY, "size": 11, "bold": True},
                            "custom": [{"delete": True}] * last
                            + [{"value": f"{name}: {whole(curves[key][-1])} %"}]},
        })
    chart.set_x_axis({"min": 0, "max": 5, "major_unit": 1, "name": "Años desde el cierre del retiro",
                      "name_font": {"name": BODY, "size": 11, "bold": False},
                      "num_font": {"name": BODY, "size": 11}, "num_format": "0",
                      "major_gridlines": {"visible": False}, "line": {"color": BLACK, "width": 2.5}})
    chart.set_y_axis({"min": 0, "max": 1, "major_unit": 0.25, "num_format": PCT,
                      "num_font": {"name": BODY, "size": 11}, "line": {"none": True},
                      "major_gridlines": {"visible": True, "line": {"color": GRID, "width": 0.75}},
                      "major_tick_mark": "none"})
    chart.set_legend({"none": True})
    finish(chart, size)
    chart.set_plotarea({"layout": {"x": 0.07, "y": 0.04, "width": 0.73, "height": 0.78}})
    return chart


def fill_data(data: DataSheet, res: dict) -> dict[str, list[list]]:
    data.create()
    overall, sens, cov = res["overall"], res["sensitivity"], res["coverage"]
    data.table("indicadores", ["Indicador", "Valor"], [
        ["Reincidencia a 5 años", overall["y5"]],
        ["Reincidencia a 5 años, IC 95 % inferior", overall["y5_low"]],
        ["Reincidencia a 5 años, IC 95 % superior", overall["y5_high"]],
        ["Reincidencia a 1 año", overall["y1"]],
        ["Mediana de días abierto", res["median_days_open"]],
        ["Reincide antes del cierre", res["overlap_share"]],
        ["Registros de la FDA", cov["records"]], ["Eventos de retiro", cov["events"]],
        ["Pares fabricante y dispositivo", cov["chains"]],
        ["Retiros cerrados analizados", cov["cohort"]],
        ["Misma categoría de causa, 5 años", sens["same_cause"]["y5"]],
        ["Contando desde el inicio, 5 años", sens["from_initiation"]["y5"]],
        ["Solo iniciados antes de 2020, 5 años", sens["initiated_before_2020"]["y5"]],
        ["Software fuera de radiología, 5 años", sens["software_outside_radiology"]["y5"]],
    ])
    data.table("curvas", ["Años desde el cierre", *(BAND_STYLE[b][0] for b in BANDS)],
               [[m / 4, *(res["curves"][b][m] for b in BANDS)] for m in range(len(res["curves"]["1"]))])
    tables = {
        "causas": group_rows(res["by_cause"]),
        "especialidades": group_rows({k: v for k, v in res["by_specialty"].items() if k != "Unknown"},
                                     lambda k: SPECIALTIES.get(k, k)),
    }
    top_bottom = tables["especialidades"]
    tables["extremos"] = top_bottom if len(top_bottom) <= 8 else top_bottom[:4] + top_bottom[-4:]
    for name, rows in tables.items():
        data.table(name, GROUP_HEADERS, rows)
    tables["modelo"] = [[k if k != "year" else "Año de cierre (por año)", v["hr"], v["low"], v["high"]]
                        for k, v in sorted(res["model"].items(), key=lambda kv: (kv[0] == "year", -kv[1]["hr"]))]
    data.table("modelo", ["Término del modelo", "Razón de riesgos", "IC 95 % inf.", "IC 95 % sup."],
               tables["modelo"])
    tables["abiertos"] = [[str(r["year"]), r["recalls"], r["open_share"]] for r in res["open_by_year"]]
    data.table("abiertos", ["Año de inicio", "Retiros", "Siguen abiertos"], tables["abiertos"])
    return tables


def header(book: Book, ws, c1: int, title: str, text: str) -> None:
    for row, height in enumerate((18, 14, 54, 50, 14, 26)):
        ws.set_row_pixels(row, height)
    for r in (1, 4):
        book.put(ws, r, 1, r, c1, "", bg_color=BLACK)
    for r in (2, 3):
        ws.write_blank(r, 1, None, book.fmt(bg_color=BLACK))
    book.put(ws, 2, 2, 2, c1, title, font_name=DISPLAY, font_size=26, font_color=WHITE, bg_color=BLACK)
    book.put(ws, 3, 2, 3, c1, text, font_size=12, font_color=WHITE, bg_color=BLACK, text_wrap=True,
             valign="top")


def summary_sheet(book: Book, ws, data: DataSheet, res: dict, tables: dict) -> None:
    last = 22
    cut = date.fromisoformat(res["cutoff"])
    header(book, ws, last, "¿Corregir evita que vuelva a fallar?",
           "Probabilidad de que un fabricante vuelva a retirar el mismo tipo de dispositivo médico después de "
           f"cerrar un retiro.\nDatos de la FDA, cierres desde 2005, corte al {cut.day} de "
           f"{MONTHS[cut.month - 1]} de {cut.year}.")
    overall, sens = res["overall"], res["sensitivity"]
    cards = [
        (BLUE, WHITE, "Vuelve a retirarse en 5 años", "Reincidencia a 5 años", PCT,
         f"Tras el cierre. IC 95 %: {whole(overall['y5_low'])} a {whole(overall['y5_high'])} %"),
        (CORAL, BLACK, "Vuelve en el primer año", "Reincidencia a 1 año", PCT,
         f"Es el {whole(overall['y1'] / overall['y5'])} % de la reincidencia a 5 años"),
        (VIOLET, WHITE, "Dura abierto un retiro", "Mediana de días abierto", '0" días"',
         "Mediana entre inicio y cierre"),
        (CYAN, BLACK, "Reincide antes del cierre", "Reincide antes del cierre", PCT,
         "Hubo otro retiro con el primero aún abierto"),
    ]
    for row, height in zip(range(6, 13), (10, 26, 62, 40, 10, 10, 24), strict=True):
        ws.set_row_pixels(row, height)
    for i, (fill, ink, label, key, number, note) in enumerate(cards):
        c0 = 1 + 6 * i
        book.panel(ws, 6, c0, 10, c0 + 3, fill)
        style = {"font_color": ink, "bg_color": fill, "right": 5}
        book.put(ws, 7, c0 + 1, 7, c0 + 3, label, bold=True, font_size=12, **style)
        book.put(ws, 8, c0 + 1, 8, c0 + 3, None, link=data.link("indicadores", key, 1),
                 num_format=number, font_name=DISPLAY, font_size=34, align="left", **style)
        book.put(ws, 9, c0 + 1, 9, c0 + 3, note, text_wrap=True, valign="top", **style)

    # Recurrence by recall order, plus how to read it.
    for row, height in zip(range(13, 31), (10, 36, 24, *[27] * 12, 10, 10, 24), strict=True):
        ws.set_row_pixels(row, height)
    book.panel(ws, 13, 1, 28, 16)
    book.put(ws, 14, 2, 14, 16, "A más retiros previos, más reincidencia", font_name=DISPLAY, font_size=16, right=5)
    book.put(ws, 15, 2, 15, 16, "Reincidencia acumulada según el número de retiro", right=5)
    ws.insert_chart(16, 2, curve_chart(book, data, res["curves"], (850, 322)), {
        "object_position": 1, "description": "Reincidencia acumulada a 5 años: " + ", ".join(
            f"{BAND_STYLE[b][0]} {whole(res['curves'][b][-1])} %" for b in BANDS)})
    first, final = (res["curves"][b][-1] for b in ("1", "5+"))
    book.panel(ws, 13, 19, 28, 22, BLUE)
    style = {"font_color": WHITE, "bg_color": BLUE, "right": 5}
    end = data.ranges["curvas"][1]
    for rows, column, value in (((16, 17), 1, first), ((19, 20), 4, final)):
        book.put(ws, rows[0], 20, rows[1], 22, None, num_format=PCT, font_name=DISPLAY, font_size=34,
                 align="left", link=(f"=Datos!{xl_rowcol_to_cell(end, column, True, True)}", value), **style)
    book.put(ws, 14, 20, 15, 22, "Cómo leerlo", font_name=DISPLAY, font_size=16, **style)
    book.put(ws, 18, 20, 18, 22, "tras el primer retiro; sube a", font_size=12, **style)
    book.put(ws, 21, 20, 21, 22, "a partir del quinto retiro.", font_size=12, **style)
    book.put(ws, 22, 20, 27, 22,
             "Señala dónde vigilar, no prueba que las correcciones fallen: un fabricante con más productos "
             "en uso puede acumular más retiros.\nCon la misma categoría de causa, la cifra global baja de "
             f"{whole(overall['y5'])} a {whole(sens['same_cause']['y5'])} %.",
             text_wrap=True, valign="top", **style)

    # Causes and specialties.
    for row, height in zip(range(31, 48), (10, 36, 24, *[32] * 10, 46, 10, 10, 24), strict=True):
        ws.set_row_pixels(row, height)
    cause, top = tables["causas"][0][0], tables["extremos"][0][0]
    adjusted = res["model"].get(cause)
    cause_note = (f"Ajustado por especialidad, historial y año, el riesgo es {decimal(adjusted['hr'])} veces el de "
                  f"«{REFERENCE_CAUSE}» (IC 95 %: {decimal(adjusted['low'])} a {decimal(adjusted['high'])})."
                  if adjusted else "")
    count = len(tables["especialidades"])
    shown = "Las 4 más altas y las 4 más bajas" if count > 8 else "Todas"
    blocks = [
        (1, f"{cause}: la causa que más reincide", "Reincidencia a 5 años según la causa inicial. Línea: IC 95 %",
         "causas", CORAL, cause_note),
        (13, f"{top} encabeza las especialidades", f"{shown} de {count}, a 5 años. Línea: IC 95 %",
         "extremos", VIOLET, "Se muestran especialidades con al menos 200 retiros cerrados. "
                             "La lista completa está en la hoja Especialidades."),
    ]
    for c0, title, subtitle, name, color, note in blocks:
        book.panel(ws, 31, c0, 45, c0 + 9)
        book.put(ws, 32, c0 + 1, 32, c0 + 9, title, font_name=DISPLAY, font_size=16, right=5)
        book.put(ws, 33, c0 + 1, 33, c0 + 9, subtitle, right=5)
        book.put(ws, 44, c0 + 1, 44, c0 + 9, note, text_wrap=True, right=5)
        ws.insert_chart(34, c0 + 1, bar_chart(book, data, name, tables[name], color, (555, 318)), {
            "object_position": 1, "description": f"{title}: " + ", ".join(
                f"{r[0]} {whole(r[5])} %" for r in tables[name])})

    # Coverage strip, source and navigation.
    for row, height in zip(range(48, 55), (12, 38, 22, 18, 24, 12, 40), strict=True):
        ws.set_row_pixels(row, height)
    for c in range(1, last + 1):
        ws.write_blank(48, c, None, book.fmt(top=5))
    strip = [("Registros de la FDA", "registros de la FDA"), ("Eventos de retiro", "eventos de retiro"),
             ("Pares fabricante y dispositivo", "pares fabricante y dispositivo"),
             ("Retiros cerrados analizados", "retiros cerrados analizados")]
    for i, (key, label) in enumerate(strip):
        c0 = 1 + 6 * i
        book.put(ws, 49, c0, 49, c0 + 3, None, link=data.link("indicadores", key, 1), num_format="#,##0",
                 font_name=DISPLAY, font_size=18, align="left")
        book.put(ws, 50, c0, 50, c0 + 3, label, font_size=12)
    book.put(ws, 52, 1, 52, last, "Fuente: openFDA (CC0). Un retiro no equivale a daño al paciente. "
             "No es consejo clínico ni un producto oficial de la FDA.", font_size=10)
    for i, name in enumerate(("Causas", "Especialidades", "Calidad de datos", "Datos")):
        c0 = 1 + 6 * i
        fmt = book.fmt(bold=True, font_size=12, border=5, align="center", font_color=BLACK, underline=0)
        ws.merge_range(54, c0, 54, c0 + 3, "", fmt)
        ws.write_url(54, c0, f"internal:'{name}'!A1", fmt, f"Ver {name}")


DETAIL_COLUMNS = [28, 12, 250, *[104] * 7, 12, 10]


def detail_table(book: Book, ws, data: DataSheet, name: str, rows: list[list], row: int, first_header: str) -> int:
    """Linked table inside a shadow panel; returns the first free row below it."""
    end = row + len(rows) + 2
    book.panel(ws, row, 1, end, 10)
    ws.set_row_pixels(row, 10)
    ws.set_row_pixels(row + 1, 40)
    for c, text in enumerate([first_header, *GROUP_HEADERS[1:8]]):
        book.put(ws, row + 1, 2 + c, row + 1, 2 + c, text, bold=True, text_wrap=True, bottom=5,
                 align="left" if c == 0 else "right")
    for i, values in enumerate(rows):
        ws.set_row_pixels(row + 2 + i, 26)
        for c in range(8):
            book.put(ws, row + 2 + i, 2 + c, row + 2 + i, 2 + c, None, link=data.link(name, values[0], c),
                     num_format="@" if c == 0 else "#,##0" if c < 3 else PCT, bold=c in (0, 5),
                     align="left" if c == 0 else "right", bottom=1 if i < len(rows) - 1 else 0)
    ws.set_row_pixels(end, 10)
    ws.set_row_pixels(end + 1, 10)
    ws.set_row_pixels(end + 2, 22)
    return end + 3


def causes_sheet(book: Book, ws, data: DataSheet, tables: dict) -> None:
    header(book, ws, 10, "Causas", "Probabilidad de un nuevo retiro del mismo fabricante y tipo de dispositivo, "
           "según la causa raíz que la FDA asignó al retiro inicial.")
    row = detail_table(book, ws, data, "causas", tables["causas"], 6, "Causa raíz")
    rows = tables["modelo"]
    end = row + len(rows) + 5
    book.panel(ws, row, 1, end, 10)
    ws.set_row_pixels(row, 10)
    ws.set_row_pixels(row + 1, 36)
    ws.set_row_pixels(row + 2, 44)
    book.put(ws, row + 1, 2, row + 1, 10, "Efecto ajustado", font_name=DISPLAY, font_size=16, right=5)
    book.put(ws, row + 2, 2, row + 2, 10, f"Modelo de Cox para eventos recurrentes. Referencia: «{REFERENCE_CAUSE}». "
             "Por encima de 1 reincide antes; si el intervalo incluye 1, no hay diferencia clara.",
             text_wrap=True, right=5, valign="top")
    for c, text in enumerate(("Término", "Razón de riesgos", "IC 95 % inf.", "IC 95 % sup.")):
        book.put(ws, row + 3, 2 + c, row + 3, 2 + c, text, bold=True, text_wrap=True, bottom=5,
                 align="left" if c == 0 else "right")
    ws.set_row_pixels(row + 3, 40)
    for i, values in enumerate(rows):
        clear = values[2] > 1 or values[3] < 1
        ws.set_row_pixels(row + 4 + i, 26)
        for c in range(4):
            book.put(ws, row + 4 + i, 2 + c, row + 4 + i, 2 + c, None, link=data.link("modelo", values[0], c),
                     num_format="@" if c == 0 else "0.00", bold=clear, align="left" if c == 0 else "right", bottom=1)
    ws.set_row_pixels(end, 10)
    ws.set_row_pixels(end + 1, 10)


def specialties_sheet(book: Book, ws, data: DataSheet, tables: dict) -> None:
    header(book, ws, 10, "Especialidades", "Reincidencia por especialidad médica del dispositivo, en las que tienen "
           "al menos 200 retiros cerrados.")
    rows = tables["especialidades"]
    row = detail_table(book, ws, data, "especialidades", rows, 6, "Especialidad")
    book.panel(ws, row, 1, row + 21, 10)
    book.put(ws, row + 1, 2, row + 1, 10, "Reincidencia a 5 años, con IC 95 %", font_name=DISPLAY,
             font_size=16, right=5)
    ws.set_row_pixels(row + 1, 36)
    for r in range(row + 2, row + 21):
        ws.set_row_pixels(r, 28)
    ws.insert_chart(row + 2, 2, bar_chart(book, data, "especialidades", rows, VIOLET, (970, 525)),
                    {"object_position": 1, "description": "Reincidencia a 5 años por especialidad"})
    ws.set_row_pixels(row + 22, 10)


def quality_sheet(book: Book, ws, data: DataSheet, tables: dict) -> None:
    header(book, ws, 10, "Calidad de datos", "Qué cubre la fuente, qué falta y cuánto cambian los resultados "
           "con otras definiciones.")
    book.panel(ws, 6, 1, 22, 10)
    ws.set_row_pixels(6, 10)
    ws.set_row_pixels(7, 36)
    ws.set_row_pixels(8, 40)
    book.put(ws, 7, 2, 7, 10, "Los retiros recientes casi no se han cerrado", font_name=DISPLAY, font_size=16, right=5)
    book.put(ws, 8, 2, 8, 10, "Porcentaje de retiros que sigue abierto, por año de inicio. Como el análisis empieza en "
             "el cierre, los años recientes casi no aportan.", text_wrap=True, right=5, valign="top")
    for r in range(9, 22):
        ws.set_row_pixels(r, 25)
    chart = book.wb.add_chart({"type": "column"})
    chart.add_series({"name": "Siguen abiertos", "categories": data.ref("abiertos", 0),
                      "values": data.ref("abiertos", 2), "gap": 30, "fill": {"color": CYAN},
                      "border": {"color": BLACK, "width": 2}})
    chart.set_x_axis({"num_font": {"name": BODY, "size": 10}, "line": {"color": BLACK, "width": 2.5},
                      "major_tick_mark": "none"})
    chart.set_y_axis({"min": 0, "max": 1, "major_unit": 0.25, "num_format": PCT, "line": {"none": True},
                      "num_font": {"name": BODY, "size": 10}, "major_tick_mark": "none",
                      "major_gridlines": {"visible": True, "line": {"color": GRID, "width": 0.75}}})
    chart.set_legend({"none": True})
    finish(chart, (970, 318))
    ws.insert_chart(9, 2, chart, {"object_position": 1,
                                  "description": "Porcentaje de retiros que sigue abierto por año de inicio"})
    ws.set_row_pixels(22, 10)
    ws.set_row_pixels(23, 10)
    checks = [
        ("Reincidencia a 5 años", "Resultado principal: desde el cierre, cualquier causa"),
        ("Solo iniciados antes de 2020, 5 años", "Excluye los años con muchos retiros abiertos"),
        ("Contando desde el inicio, 5 años", "Incluye los retiros que siguen abiertos"),
        ("Misma categoría de causa, 5 años", "Exige que se repita la categoría de causa"),
    ]
    book.panel(ws, 25, 1, 32, 10)
    ws.set_row_pixels(25, 10)
    ws.set_row_pixels(26, 36)
    book.put(ws, 26, 2, 26, 10, "Sensibilidad a la definición", font_name=DISPLAY, font_size=16, right=5)
    for i, (key, text) in enumerate(checks):
        ws.set_row_pixels(27 + i, 30)
        book.put(ws, 27 + i, 2, 27 + i, 2, None, link=data.link("indicadores", key, 1), num_format=PCT,
                 font_name=DISPLAY, font_size=16, align="left")
        book.put(ws, 27 + i, 3, 27 + i, 10, text, font_size=12, right=5)
    ws.set_row_pixels(32, 10)
    ws.set_row_pixels(33, 10)


def build(results: dict, path: Path) -> None:
    book = Book(path)
    grid = [28] + [12, 88, 88, 88, 10, 18] * 4
    summary = book.sheet("Resumen", grid, BLUE)
    causes = book.sheet("Causas", DETAIL_COLUMNS, CORAL)
    specialties = book.sheet("Especialidades", DETAIL_COLUMNS, VIOLET)
    quality = book.sheet("Calidad de datos", DETAIL_COLUMNS, CYAN)
    data = DataSheet(book)
    tables = fill_data(data, results)
    summary_sheet(book, summary, data, results, tables)
    causes_sheet(book, causes, data, tables)
    specialties_sheet(book, specialties, data, tables)
    quality_sheet(book, quality, data, tables)
    book.wb.set_properties({"title": "Recurrencia de retiros de dispositivos médicos",
                            "subject": "Datos de openFDA", "author": "", "company": "",
                            "created": datetime.fromisoformat(results["cutoff"])})
    summary.activate()
    book.wb.close()
