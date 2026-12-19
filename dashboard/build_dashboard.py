"""Build the reworked Dashboard_MetroPT from the original export and kql/03_dashboard.kql.

    python dashboard/build_dashboard.py

Keeps the original's identity (id, data source, page, refresh settings) and replaces its tiles
with the ones in kql/03_dashboard.kql, laid out in three bands: state, why, history. The
original stays untouched in dashboard/original-Dashboard_MetroPT.json; to restore it, upload
that file with Manage > Replace with file.
"""

from __future__ import annotations

import copy
import json
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE / "original-Dashboard_MetroPT.json"
OUT = HERE / "Dashboard_MetroPT.json"
QUERIES = HERE.parent / "kql" / "03_dashboard.kql"
NS = uuid.UUID("6f1d3c2a-8a51-4d0e-9a57-0c1e2b3d4f50")


def uid(name: str) -> str:
    return str(uuid.uuid5(NS, name))


def tile_queries() -> dict[str, str]:
    """'1a' -> query text, from the '// --- 1a "title" ...' blocks."""
    out = {}
    for block in QUERIES.read_text(encoding="utf-8").split("// --- ")[1:]:
        head, body = block.split("\n", 1)
        out[head.split()[0]] = body.strip() + "\n"
    return out


def line_options(y_label: str, y_min=None, y_max=None) -> dict:
    return {
        "multipleYAxes": {
            "base": {"id": "-1", "label": y_label, "columns": [], "yAxisMaximumValue": y_max,
                     "yAxisMinimumValue": y_min, "yAxisScale": "linear", "horizontalLines": []},
            "additional": [], "showMultiplePanels": False},
        "seriesColors": {}, "hideLegend": False, "legendLocation": "bottom", "xColumnTitle": "",
        "xColumn": None, "yColumns": None, "seriesColumns": None, "xAxisScale": "linear",
        "verticalLine": "", "crossFilterDisabled": False, "drillthroughDisabled": False,
        "forceAxisTicks": False, "crossFilter": [], "drillthrough": []}


def card_options() -> dict:
    return {"multiStat__textSize": "auto", "multiStat__valueColumn": None,
            "colorRulesDisabled": True, "colorRules": []}


def table_options() -> dict:
    return {"table__enableRenderLinks": True, "colorRulesDisabled": True, "crossFilterDisabled": False,
            "drillthroughDisabled": False, "crossFilter": [], "drillthrough": [],
            "table__renderLinks": [], "colorRules": []}


def kpi_options(template: dict) -> dict:
    o = copy.deepcopy(template)
    o["kpi__valueFormat"] = {"format": "full", "maxDecimalPlaces": 1, "showUnitLabel": True, "unit": "%"}
    zones = [([0, 70], "Normal"), ([70, 90], "À surveiller"), ([90, 100], "Fuite probable")]
    o["kpi__conditionalFormatting"] = {
        "showBadges": True, "showZoneMarks": True,
        **{f"zone{i + 1}": {"range": r, "indicator": {"icon": "recommended", "label": lab}}
           for i, (r, lab) in enumerate(zones)}}
    o["kpi__conditionalFormatting_V2"] = {
        "showBadges": True, "showZoneMarks": True,
        "ranges": [{"range": r, "label": lab, "labelIcon": "recommended"} for r, lab in zones]}
    return o


def main() -> None:
    d = json.loads(ORIGINAL.read_text(encoding="utf-8"))
    page = d["pages"][0]["id"]
    source = d["dataSources"][0]["id"]
    kpi_template = next(t["visualOptions"] for t in d["tiles"] if t["visualType"] == "kpi")
    raw_table = next(t for t in d["tiles"] if t["visualType"] == "table")  # her raw-data table, kept
    raw_query = next(q for q in d["queries"] if q["id"] == raw_table["queryRef"]["queryId"])
    q = tile_queries()

    # key, title, visual, layout (x, y, w, h), options
    layout = [
        ("1a", "1 · État du compresseur", "table", (0, 0, 24, 3), table_options()),
        ("1b", "Charge du compresseur, 30 dernières minutes", "kpi", (0, 3, 8, 4), kpi_options(kpi_template)),
        ("1c", "Température d'huile, moyenne 30 minutes (°C)", "card", (8, 3, 8, 4), card_options()),
        ("1d", "Dernière mesure reçue", "card", (16, 3, 8, 4), card_options()),
        ("2a", "2 · Pourquoi : temps en charge et seuil d'alerte (%, 6 dernières heures)", "line", (0, 7, 24, 9),
         line_options("% du temps en charge", 0, 100)),
        ("2b", "Courant moteur (A) : en charge au-dessus de 5 A", "line", (0, 16, 8, 8), line_options("A")),
        ("2c", "Température d'huile (°C)", "line", (8, 16, 8, 8), line_options("°C")),
        ("2d", "Pressions (bar)", "line", (16, 16, 8, 8), line_options("bar")),
        ("3a", "3 · Fuites d'air détectées", "table", (0, 24, 24, 7), table_options()),
    ]
    tiles, queries = [], []
    for key, title, visual, (x, y, w, h), options in layout:
        qid = uid("query-" + key)
        queries.append({"dataSource": {"kind": "inline", "dataSourceId": source},
                        "text": q[key], "id": qid, "usedVariables": []})
        tiles.append({"id": uid("tile-" + key), "title": title, "visualType": visual, "pageId": page,
                      "layout": {"x": x, "y": y, "width": w, "height": h},
                      "queryRef": {"kind": "query", "queryId": qid}, "visualOptions": options})

    raw_table = copy.deepcopy(raw_table)
    raw_table["title"] = "Données brutes : 100 dernières mesures"
    raw_table["layout"] = {"x": 0, "y": 31, "width": 24, "height": 8}
    tiles.append(raw_table)
    queries.append(raw_query)

    d["tiles"] = tiles
    d["queries"] = queries
    d["parameters"] = []  # the "last 1 hour" filter filtered nothing: the data is from 2020
    OUT.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{OUT.name}: {len(tiles)} tiles")


if __name__ == "__main__":
    main()
