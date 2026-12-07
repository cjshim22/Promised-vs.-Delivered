"""Build a ready-to-open Power BI Project (PBIP) for the Promised vs. Delivered dashboard.

Why this exists: building the dashboard by hand in Power BI Desktop takes 2-3 hours of clicking
(docs/POWER_BI_GUIDE.md). This script writes the same thing as plain text files that Power BI
Desktop opens directly: the data model (column types, % formats, relationships, measures) in
TMDL, and the 5 report pages in PBIR JSON. Nothing here calls the Claude API.

Run:  python -m src.build_powerbi_project [--data-folder "C:\\path\\to\\data"]
Out:  powerbi/SaidVsDelivered/   (open SaidVsDelivered.pbip)
      powerbi/SaidVsDelivered.zip
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPORTS = ROOT / "data" / "exports" / "powerbi"
OUT_PARENT = ROOT / "powerbi"
NAME = "SaidVsDelivered"
THEME_SRC = Path(__file__).resolve().parent / "pbip_assets" / "CY24SU10.json"

SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"
VC_SCHEMA = f"{SCHEMA}/visualContainer/2.4.0/schema.json"

TABLES = [
    "companies", "releases", "headline_results", "primary_differences", "group_summary",
    "company_scorecard", "guidance", "deepdive_context", "leadership_events",
    "leadership_timeline", "leadership_changes", "data_dictionary",
    "exploratory_checks", "prices",
]

DISCLAIMER = ("Research tool, not investment advice. \"Beat / met / missed\" is versus each "
              "company's own prior guidance. There are no Wall Street consensus estimates.")

TEAL, GREY, ORANGE, NAVY = "#1A9E8F", "#9AA0A6", "#E8853D", "#1F3A5F"
INK, MUTED, LINE, CANVAS = "#1F2937", "#6B7280", "#E5E7EB", "#F4F6F9"
CARD, BAND, ACCENT, BANNER, BANNER_INK, TITLE, HEAD, HEAD_INK, BAR, RADIUS = (
    "#FFFFFF", "#F3F6FA", "#9FD8CF", NAVY, "#FFFFFF", NAVY, NAVY, "#FFFFFF", NAVY, 10)
SIDEBAR, SIDE, SIDE_INK, SIDE_W = False, "#0F1E3D", "#C9D3E8", 216

STYLES = {
    "A": {},  # navy & teal (defaults above)
    "B": dict(TEAL="#2563EB", GREY="#CBD5E1", ORANGE="#F97316", INK="#0F172A", MUTED="#64748B", LINE="#E2E8F0",
              CANVAS="#FFFFFF", CARD="#FFFFFF", BAND="#F8FAFC", ACCENT="#2563EB", BANNER="#FFFFFF",
              BANNER_INK="#0F172A", TITLE="#0F172A", HEAD="#F1F5F9", HEAD_INK="#0F172A", BAR="#2563EB", RADIUS=4),
    "D": dict(TEAL="#14A38B", GREY="#A3A9B4", ORANGE="#F08A3C", NAVY="#2F5BEA", INK="#111827", MUTED="#6B7280",
              LINE="#EDF0F5", CANVAS="#F4F6FB", CARD="#FFFFFF", BAND="#F7F9FD", ACCENT="#2F5BEA",
              BANNER="#F4F6FB", BANNER_INK="#111827", TITLE="#111827", HEAD="#F7F9FD", HEAD_INK="#6B7280",
              BAR="#2F5BEA", RADIUS=14, SIDEBAR=True),
    "C": dict(TEAL="#2DD4BF", GREY="#64748B", ORANGE="#FBBF24", INK="#E2E8F0", MUTED="#94A3B8", LINE="#334155",
              CANVAS="#0F172A", CARD="#1E293B", BAND="#243247", ACCENT="#2DD4BF", BANNER="#1E293B",
              BANNER_INK="#F8FAFC", TITLE="#F8FAFC", HEAD="#334155", HEAD_INK="#F8FAFC", BAR="#2DD4BF", RADIUS=8),
}


def apply_style(key: str) -> None:
    globals().update(STYLES[key])

PRETTY = {"n": "n", "n_beat": "n beat", "n_met_or_missed": "n met or missed", "n_companies": "Companies",
          "interval_excludes_zero": "Excludes 0", "published_in_quarter": "Published in",
          "actual_value": "Actual", "low": "Low", "high": "High", "before_beat": "Beat before",
          "before_met": "Met before", "before_missed": "Missed before", "after_beat": "Beat after",
          "after_met": "Met after", "after_missed": "Missed after", "before_tone": "Tone before",
          "after_tone": "Tone after", "filing_date": "Filed", "volume_ratio": "Volume vs. normal",
          "total_d1_SMH": "Total day 1 vs SMH", "tradeable_d1_SMH": "Tradeable day 1 vs SMH",
          "gap_d1_SMH": "Opening gap vs SMH"}


def pretty(c: str) -> str:
    if c in PRETTY:
        return PRETTY[c]
    t = c.replace("_", " ")
    return t[:1].upper() + t[1:]


def theme() -> dict:
    solid = lambda c: {"solid": {"color": c}}
    return {
        "name": "SaidVsDelivered",
        "dataColors": [TEAL, GREY, ORANGE, BAR, "#4C78A8", "#72B7B2", "#B279A2", "#F2CF5B"],
        "foreground": INK, "foregroundNeutralSecondary": MUTED, "foregroundNeutralTertiary": "#9CA3AF",
        "background": CARD, "backgroundLight": "#F3F4F6", "backgroundNeutral": "#D1D5DB",
        "tableAccent": HEAD, "good": TEAL, "neutral": GREY, "bad": ORANGE,
        "maximum": TEAL, "center": "#F3F4F6", "minimum": ORANGE, "null": "#D1D5DB",
        "hyperlink": "#1F6FB2", "visitedHyperlink": "#1F6FB2",
        "textClasses": {
            "callout": {"fontSize": 26, "fontFace": "Segoe UI Semibold", "color": TITLE},
            "title": {"fontSize": 12, "fontFace": "Segoe UI Semibold", "color": TITLE},
            "header": {"fontSize": 11, "fontFace": "Segoe UI Semibold", "color": INK},
            "label": {"fontSize": 10, "fontFace": "Segoe UI", "color": INK},
        },
        "visualStyles": {
            "*": {"*": {
                "background": [{"show": True, "color": solid(CARD), "transparency": 0}],
                "border": [{"show": True, "color": solid(LINE), "radius": RADIUS, "width": 1}],
                "dropShadow": [{"show": True, "color": solid("#1F2937"), "transparency": 90,
                                "position": "Outer", "preset": "BottomRight"}],
                "padding": [{"top": 10, "bottom": 10, "left": 14, "right": 14}],
                "title": [{"show": True, "fontColor": solid(TITLE), "fontSize": 12,
                           "fontFamily": "Segoe UI Semibold", "titleWrap": True}],
                "categoryAxis": [{"gridlineStyle": "dotted", "labelColor": solid(MUTED)}],
                "valueAxis": [{"gridlineStyle": "dotted", "gridlineColor": solid(LINE), "labelColor": solid(MUTED)}],
                "labels": [{"color": solid(INK), "fontSize": 9}],
                "legend": [{"show": True, "position": "Top", "labelColor": solid(INK)}],
            }},
            "page": {"*": {
                "background": [{"color": solid(CANVAS), "transparency": 0}],
                "outspace": [{"color": solid(CANVAS), "transparency": 0}],
            }},
            "textbox": {"*": {
                "background": [{"show": False}], "border": [{"show": False}],
                "dropShadow": [{"show": False}], "padding": [{"top": 2, "bottom": 2, "left": 4, "right": 4}],
            }},
            "tableEx": {"*": {
                "columnHeaders": [{"fontColor": solid(HEAD_INK), "backColor": solid(HEAD),
                                   "fontFamily": "Segoe UI Semibold", "fontSize": 10, "wordWrap": True}],
                "values": [{"fontColorPrimary": solid(INK), "backColorPrimary": solid(CARD),
                            "fontColorSecondary": solid(INK), "backColorSecondary": solid(BAND),
                            "fontSize": 10, "wordWrap": True}],
                "grid": [{"gridHorizontal": False, "gridVertical": False, "rowPadding": 4,
                          "outlineColor": solid(LINE)}],
            }},
            "card": {"*": {
                "labels": [{"color": solid(TITLE), "fontFamily": "Segoe UI Semibold"}],
                "categoryLabels": [{"show": False}],
            }},
            "multiRowCard": {"*": {
                "dataLabels": [{"color": solid(TITLE), "fontSize": 13}],
                "categoryLabels": [{"color": solid(MUTED), "fontSize": 9}],
                "cardTitle": [{"color": solid(INK)}],
                "card": [{"barShow": True, "barColor": solid(TEAL), "barWeight": 3}],
            }},
            "slicer": {"*": {
                "header": [{"show": False}],
                "items": [{"fontColor": solid(INK), "background": solid(CARD)}],
            }},
            "scatterChart": {"*": {
                "dataPoint": [{"defaultColor": solid(BAR)}],
                "markers": [{"transparency": 40}],
            }},
        },
    }


def stable_id(*parts: str, n: int = 20) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:n]


def stable_uuid(*parts: str) -> str:
    return str(uuid.UUID(hashlib.md5("|".join(parts).encode()).hexdigest()))


# --------------------------------------------------------------------------------------------
# Column typing
# --------------------------------------------------------------------------------------------
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
INT_RE = re.compile(r"^-?\d+$")
NUM_RE = re.compile(r"^-?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$")
TEXT_FORCED = {"ticker", "release_id", "event_id", "accession", "item_id", "question", "n",
               "actual_release_id", "pilot"}


def infer_type(col: str, values: list[str]) -> str:
    vals = [v for v in values if v != ""]
    if col in TEXT_FORCED and col != "n":
        return "string"
    if not vals:
        return "string"
    if all(v in ("True", "False") for v in vals):
        return "boolean"
    if all(DATE_RE.match(v) for v in vals):
        return "date"
    if all(INT_RE.match(v) for v in vals):
        return "int64"
    if all(NUM_RE.match(v) for v in vals):
        return "double"
    return "string"


def is_percent(table: str, col: str) -> bool:
    if table == "releases":
        return col.endswith("_SMH") or col.endswith("_SPY")
    if table == "deepdive_context":
        return col.endswith(("__mean", "__ci_lo", "__ci_hi"))
    if table in ("group_summary",):
        return col in ("mean", "ci95_lo", "ci95_hi")
    if table in ("primary_differences", "headline_results", "exploratory_checks"):
        return col in ("estimate", "difference", "ci95_lo", "ci95_hi")
    if table == "leadership_events":
        return col.startswith("announce_total_")
    if table == "extraction_accuracy":
        return col == "accuracy"
    if table == "company_scorecard":
        return col in ("beat_rate", "met_or_beat_rate")
    return False


def tmdl_name(name: str) -> str:
    if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
        return name
    return "'" + name.replace("'", "''") + "'"


def m_name(name: str) -> str:
    if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
        return name
    return '#"' + name.replace('"', '""') + '"'


CALC_COLUMNS = {
    "headline_results": [("chart_label",
        'VAR r = headline_results[result]\n'
        'RETURN\n'
        '    SWITCH (\n'
        '        TRUE (),\n'
        '        CONTAINSSTRING ( r, "Share of" ), "Share already in the opening price",\n'
        '        CONTAINSSTRING ( r, "Open to day 20" ), "Drift after the open, 20 days",\n'
        '        CONTAINSSTRING ( r, "tradeable day-1" ), "Raised forecast, from the open, day 1",\n'
        '        CONTAINSSTRING ( r, "total day-1" ), "Raised forecast, from last close, day 1",\n'
        '        CONTAINSSTRING ( r, "Beat own" ), "Beat vs. met, 20 days (same company: -1.5%)",\n'
        '        headline_results[question]\n'
        '    )')],
    "guidance": [
        ("surprise_vs_mid",
         'IF (\n'
         '    guidance[metric] = "revenue" && guidance[is_scored] && NOT ISBLANK ( guidance[actual_value] ),\n'
         '    DIVIDE ( guidance[actual_value] - guidance[mid], guidance[mid] )\n'
         ')', "double", "+0.0%;-0.0%;0.0%"),
        ("surprise_bucket",
         'VAR s = guidance[surprise_vs_mid]\n'
         'RETURN IF ( ISBLANK ( s ), BLANK (), MIN ( MAX ( ROUNDDOWN ( s * 100, 0 ), -4 ), 10 ) / 100 )',
         "double", "+0%;-0%;0%"),
    ],
}

M_TYPES = {"string": "type text", "int64": "Int64.Type", "double": "type number",
           "boolean": "type logical", "date": "type date"}
TMDL_TYPES = {"string": "string", "int64": "int64", "double": "double", "boolean": "boolean",
              "date": "dateTime"}


def read_csv(table: str) -> tuple[list[str], list[list[str]]]:
    with open(EXPORTS / f"{table}.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    return rows[0], rows[1:]


def table_tmdl(table: str) -> tuple[str, dict[str, str]]:
    header, rows = read_csv(table)
    types = {c: infer_type(c, [r[i] for r in rows]) for i, c in enumerate(header)}
    L = [f"table {tmdl_name(table)}", f"\tlineageTag: {stable_uuid('t', table)}", ""]
    for c in header:
        t = types[c]
        L.append(f"\tcolumn {tmdl_name(c)}")
        L.append(f"\t\tdataType: {TMDL_TYPES[t]}")
        if t == "date":
            L.append("\t\tformatString: yyyy-mm-dd")
        elif is_percent(table, c):
            L.append("\t\tformatString: 0.0%")
        elif t == "int64":
            L.append("\t\tformatString: 0")
        elif t == "double":
            L.append("\t\tformatString: #,0.00")
        L.append(f"\t\tlineageTag: {stable_uuid('c', table, c)}")
        L.append("\t\tsummarizeBy: none")
        L.append(f"\t\tsourceColumn: {c}")
        if table == "releases" and c == "exhibit_url":
            L.append("\t\tdataCategory: WebUrl")
        L.append("")
        L.append("\t\tannotation SummarizationSetBy = User")
        if t == "date":
            L.append("")
            L.append("\t\tannotation UnderlyingDateTimeDataType = Date")
        L.append("")
    nontext = [c for c in header if types[c] != "string"]
    type_list = ", ".join(f'{{"{c}", {M_TYPES[types[c]]}}}' for c in header)
    m = [
        "let",
        f'    Source = Csv.Document(File.Contents(DataFolder & "\\{table}.csv"), '
        '[Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),',
        "    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),",
    ]
    if nontext:
        cols = ", ".join(f'"{c}"' for c in nontext)
        m.append(f'    Blanks = Table.ReplaceValue(Promoted, "", null, Replacer.ReplaceValue, {{{cols}}}),')
    else:
        m.append("    Blanks = Promoted,")
    m.append(f'    Typed = Table.TransformColumnTypes(Blanks, {{{type_list}}}, "en-US")')
    m.append("in")
    m.append("    Typed")
    for spec in CALC_COLUMNS.get(table, []):
        cname, dax = spec[0], spec[1]
        ctype = spec[2] if len(spec) > 2 else "string"
        cfmt = spec[3] if len(spec) > 3 else None
        L.append(f"\tcolumn {tmdl_name(cname)} =")
        L.extend("\t\t\t" + ln for ln in dax.split("\n"))
        L.append(f"\t\tdataType: {ctype}")
        if cfmt:
            L.append(f"\t\tformatString: {cfmt}")
        L.append(f"\t\tlineageTag: {stable_uuid('c', table, cname)}")
        L.append("\t\tsummarizeBy: none")
        L.append("")
        L.append("\t\tannotation SummarizationSetBy = Automatic")
        L.append("")
    L.append(f"\tpartition {tmdl_name(table)} = m")
    L.append("\t\tmode: import")
    L.append("\t\tsource =")
    L.extend("\t\t\t\t" + line for line in m)
    L.append("")
    L.append("\tannotation PBI_ResultType = Table")
    L.append("")
    return "\n".join(L) + "\n", types


# --------------------------------------------------------------------------------------------
# Measures (from docs/POWER_BI_GUIDE.md Part B, plus a few helpers that never re-average)
# --------------------------------------------------------------------------------------------
PCT_SIGNED = "+0.0%;-0.0%;0.0%"
MEASURES: list[tuple[str, str, str | None, str]] = [
    # name, DAX, formatString, display folder
    ("Releases", "COUNTROWS ( releases )", "0", "1 Counts"),
    ("Releases (default view)", "CALCULATE ( [Releases], releases[in_default_sample] = TRUE () )", "0", "1 Counts"),
    ("Companies", "DISTINCTCOUNT ( releases[ticker] )", "0", "1 Counts"),
    ("Guides scored", 'CALCULATE ( COUNTROWS ( guidance ), guidance[outcome] IN { "beat", "met", "missed" } )', "0", "1 Counts"),
    ("Guides beat", 'CALCULATE ( COUNTROWS ( guidance ), guidance[outcome] = "beat" )', "0", "1 Counts"),
    ("Guides met", 'CALCULATE ( COUNTROWS ( guidance ), guidance[outcome] = "met" )', "0", "1 Counts"),
    ("Guides missed", 'CALCULATE ( COUNTROWS ( guidance ), guidance[outcome] = "missed" )', "0", "1 Counts"),
    ("Revenue guides scored", 'CALCULATE ( [Guides scored], guidance[metric] = "revenue" )', "0", "1 Counts"),
    ("Beat rate (n>=10)", "VAR n = [Guides scored]\nRETURN IF ( n >= 10, DIVIDE ( [Guides beat], n ), BLANK () )", "0%", "1 Counts"),
    ("Beat rate label",
     'VAR n = [Guides scored]\nRETURN\n    IF (\n        n < 10,\n        "not enough data (n=" & n & ")",\n'
     '        FORMAT ( [Beat rate (n>=10)], "0%" ) & " beat (n=" & n & ")"\n    )', None, "1 Counts"),
    ("Revenue beat rate label", 'CALCULATE ( [Beat rate label], guidance[metric] = "revenue" )', None, "1 Counts"),
    ("Scorecard beat", "SUM ( company_scorecard[beat] )", "0", "1 Counts"),
    ("Scorecard met", "SUM ( company_scorecard[met] )", "0", "1 Counts"),
    ("Scorecard missed", "SUM ( company_scorecard[missed] )", "0", "1 Counts"),
    # B2 live averages
    ("n Tradeable d20", "COUNT ( releases[tradeable_d20_SMH] )", "0", "2 Live averages (exploratory)"),
    ("Avg Tradeable d20", "VAR n = [n Tradeable d20]\nRETURN IF ( n >= 10, AVERAGE ( releases[tradeable_d20_SMH] ), BLANK () )", PCT_SIGNED, "2 Live averages (exploratory)"),
    ("n Tradeable d1", "COUNT ( releases[tradeable_d1_SMH] )", "0", "2 Live averages (exploratory)"),
    ("Avg Tradeable d1", "VAR n = [n Tradeable d1]\nRETURN IF ( n >= 10, AVERAGE ( releases[tradeable_d1_SMH] ), BLANK () )", PCT_SIGNED, "2 Live averages (exploratory)"),
    ("n Total d1", "COUNT ( releases[total_d1_SMH] )", "0", "2 Live averages (exploratory)"),
    ("Avg Total d1", "VAR n = [n Total d1]\nRETURN IF ( n >= 10, AVERAGE ( releases[total_d1_SMH] ), BLANK () )", PCT_SIGNED, "2 Live averages (exploratory)"),
    ("Avg Tradeable d20 label",
     'VAR n = [n Tradeable d20]\nRETURN\n    IF (\n        n < 10,\n        "not enough data (n=" & n & ")",\n'
     '        FORMAT ( [Avg Tradeable d20], "+0.0%;-0.0%" ) & " (n=" & n & ")"\n    )', None, "2 Live averages (exploratory)"),
    ("Share priced in (live)",
     "VAR t =\n    FILTER (\n        releases,\n        releases[in_default_sample] = TRUE ()\n"
     "            && NOT ISBLANK ( releases[total_d1_SMH] ) && NOT ISBLANK ( releases[tradeable_d1_SMH] )\n    )\n"
     "VAR n = COUNTROWS ( t )\n"
     "VAR num = SUMX ( t, ( releases[total_d1_SMH] - releases[tradeable_d1_SMH] ) * SIGN ( releases[total_d1_SMH] ) )\n"
     "VAR den = SUMX ( t, ABS ( releases[total_d1_SMH] ) )\n"
     "RETURN IF ( n >= 10, DIVIDE ( num, den ), BLANK () )", "0.0%", "2 Live averages (exploratory)"),
    ("Scatter opening gap",
     "IF ( SELECTEDVALUE ( releases[in_default_sample] ) = TRUE (), SELECTEDVALUE ( releases[gap_d1_SMH] ) )", PCT_SIGNED, "2 Live averages (exploratory)"),
    ("Scatter move after open",
     "IF ( SELECTEDVALUE ( releases[in_default_sample] ) = TRUE (), SELECTEDVALUE ( releases[tradeable_d1_SMH] ) )", PCT_SIGNED, "2 Live averages (exploratory)"),
    # Pre-computed results: picked, never summed
    ("Headline estimate",
     'VAR r = SELECTEDVALUE ( headline_results[result] )\n'
     'RETURN IF ( COUNTROWS ( headline_results ) = 1 && NOT CONTAINSSTRING ( r, "Share of" ), SELECTEDVALUE ( headline_results[estimate] ) )',
     PCT_SIGNED, "3 Pre-computed results"),
    ("Headline 95% low",
     'IF ( COUNTROWS ( headline_results ) = 1, SELECTEDVALUE ( headline_results[ci95_lo] ) )', PCT_SIGNED, "3 Pre-computed results"),
    ("Headline 95% high",
     'IF ( COUNTROWS ( headline_results ) = 1, SELECTEDVALUE ( headline_results[ci95_hi] ) )', PCT_SIGNED, "3 Pre-computed results"),
    ("Already priced in (P3)",
     'CALCULATE (\n    SELECTEDVALUE ( headline_results[display] ),\n'
     '    FILTER ( ALL ( headline_results ), CONTAINSSTRING ( headline_results[result], "Share of" ) )\n)',
     None, "3 Pre-computed results"),
    ("Group mean",
     "IF (\n    COUNTROWS ( group_summary ) = 1 && SELECTEDVALUE ( group_summary[n] ) >= 10,\n"
     "    SELECTEDVALUE ( group_summary[mean] )\n)", PCT_SIGNED, "3 Pre-computed results"),
    ("Group 95% low",
     "IF ( COUNTROWS ( group_summary ) = 1, SELECTEDVALUE ( group_summary[ci95_lo] ) )", PCT_SIGNED, "3 Pre-computed results"),
    ("Group 95% high",
     "IF ( COUNTROWS ( group_summary ) = 1, SELECTEDVALUE ( group_summary[ci95_hi] ) )", PCT_SIGNED, "3 Pre-computed results"),
    ("Group n", "IF ( COUNTROWS ( group_summary ) = 1, SELECTEDVALUE ( group_summary[n] ) )", "0", "3 Pre-computed results"),
    # B3 deep dive
    ("Selected release", 'SELECTEDVALUE ( releases[release_label], "Pick one release in the slicer" )', None, "4 Release deep dive"),
    ("Promised (guide given last quarter)",
     'VAR rid = SELECTEDVALUE ( releases[release_id] )\nVAR g =\n    CALCULATETABLE (\n        guidance,\n'
     '        REMOVEFILTERS ( releases ),\n        guidance[actual_release_id] = rid,\n        guidance[metric] = "revenue"\n    )\n'
     'VAR lo = MAXX ( g, guidance[low] )\nVAR hi = MAXX ( g, guidance[high] )\n'
     'RETURN IF ( ISBLANK ( lo ), "no earlier revenue guide", FORMAT ( lo, "$#,0" ) & "M – " & FORMAT ( hi, "$#,0" ) & "M" )',
     None, "4 Release deep dive"),
    ("Delivered (revenue)",
     'VAR v = SELECTEDVALUE ( releases[revenue_musd] )\nRETURN IF ( ISBLANK ( v ), "n/a", FORMAT ( v, "$#,0" ) & "M" )', None, "4 Release deep dive"),
    ("Result vs guide", 'COALESCE ( SELECTEDVALUE ( releases[rev_outcome] ), "not scored" )', None, "4 Release deep dive"),
    ("Next-quarter guide",
     'VAR lo = SELECTEDVALUE ( releases[next_q_rev_guide_low_musd] )\nVAR hi = SELECTEDVALUE ( releases[next_q_rev_guide_high_musd] )\n'
     'RETURN\n    IF (\n        ISBLANK ( lo ),\n        "none given",\n'
     '        FORMAT ( lo, "$#,0" ) & "M – " & FORMAT ( hi, "$#,0" ) & "M (" & SELECTEDVALUE ( releases[seq_guide_dir] ) & ")"\n    )',
     None, "4 Release deep dive"),
    ("Tone", 'COALESCE ( SELECTEDVALUE ( releases[tone] ), "-" )', None, "4 Release deep dive"),
    ("Tone evidence", 'COALESCE ( SELECTEDVALUE ( releases[tone_evidence] ), "-" )', None, "4 Release deep dive"),
    ("One-off items", 'COALESCE ( SELECTEDVALUE ( releases[one_off_description] ), "none flagged" )', None, "4 Release deep dive"),
    ("Track record going in",
     'VAR n = SELECTEDVALUE ( deepdive_context[prior_guides_scored] )\nRETURN\n'
     '    n & " earlier guides: " & SELECTEDVALUE ( deepdive_context[prior_beat] ) & " beat, "\n'
     '        & SELECTEDVALUE ( deepdive_context[prior_met] ) & " met, "\n'
     '        & SELECTEDVALUE ( deepdive_context[prior_missed] ) & " missed"', None, "4 Release deep dive"),
]

for _key, _label in (("same_rev_outcome", "Similar releases d20 (left out)"), ("all", "All releases d20 (left out)")):
    MEASURES.append((
        _label,
        f"VAR n = SELECTEDVALUE ( deepdive_context[{_key}__tradeable_d20_SMH__n] )\n"
        f"VAR m = SELECTEDVALUE ( deepdive_context[{_key}__tradeable_d20_SMH__mean] )\n"
        f"VAR lo = SELECTEDVALUE ( deepdive_context[{_key}__tradeable_d20_SMH__ci_lo] )\n"
        f"VAR hi = SELECTEDVALUE ( deepdive_context[{_key}__tradeable_d20_SMH__ci_hi] )\n"
        "RETURN\n    IF (\n        ISBLANK ( m ),\n        \"not enough data (n=\" & n & \")\",\n"
        "        FORMAT ( m, \"+0.0%;-0.0%\" ) & \" [\" & FORMAT ( lo, \"+0.0%;-0.0%\" ) & \", \"\n"
        "            & FORMAT ( hi, \"+0.0%;-0.0%\" ) & \"] (n=\" & n & \")\"\n    )",
        None, "4 Release deep dive"))

MEASURES += [
    ("This release d20",
     'VAR v = SELECTEDVALUE ( releases[tradeable_d20_SMH] )\nRETURN IF ( ISBLANK ( v ), "not yet (under 20 trading days)", FORMAT ( v, "+0.0%;-0.0%" ) )',
     None, "4 Release deep dive"),
    # B4 leadership
    # Company track record (one company at a time; no per-company averages, n < 10)
    ("Promised: low end", 'CALCULATE ( MAX ( guidance[low] ), guidance[metric] = "revenue" )', "$#,0", "6 Company track record"),
    ("Promised: high end", 'CALCULATE ( MAX ( guidance[high] ), guidance[metric] = "revenue" )', "$#,0", "6 Company track record"),
    ("Delivered (actual)", 'CALCULATE ( MAX ( guidance[actual_value] ), guidance[metric] = "revenue" )', "$#,0", "6 Company track record"),
    ("Surprise vs midpoint", 'IF ( HASONEVALUE ( guidance[item_id] ), MAX ( guidance[surprise_vs_mid] ) )', PCT_SIGNED, "6 Company track record"),
    ("Company reaction total d1",
     "IF ( HASONEVALUE ( releases[release_id] ), SELECTEDVALUE ( releases[total_d1_SMH] ) )", PCT_SIGNED, "6 Company track record"),
    ("Company reaction tradeable d20",
     "IF ( HASONEVALUE ( releases[release_id] ), SELECTEDVALUE ( releases[tradeable_d20_SMH] ) )", PCT_SIGNED, "6 Company track record"),
    ("Company record label",
     'VAR c = SELECTEDVALUE ( companies[ticker], "pick one company" )\n'
     'VAR rev = FILTER ( guidance, guidance[metric] = "revenue" )\n'
     'VAR b = COUNTROWS ( FILTER ( rev, guidance[outcome] = "beat" ) ) + 0\n'
     'VAR m = COUNTROWS ( FILTER ( rev, guidance[outcome] = "met" ) ) + 0\n'
     'VAR x = COUNTROWS ( FILTER ( rev, guidance[outcome] = "missed" ) ) + 0\n'
     'RETURN c & ": " & b & " beat, " & m & " met, " & x & " missed (n=" & ( b + m + x ) & ")"',
     None, "6 Company track record"),
    ("Median revenue surprise",
     'VAR t = FILTER ( guidance, NOT ISBLANK ( guidance[surprise_vs_mid] ) )\n'
     'RETURN IF ( COUNTROWS ( t ) >= 10, MEDIANX ( t, guidance[surprise_vs_mid] ) )', PCT_SIGNED, "1 Counts"),
    ("Median surprise label",
     'VAR t = FILTER ( guidance, NOT ISBLANK ( guidance[surprise_vs_mid] ) )\n'
     'VAR n = COUNTROWS ( t ) + 0\n'
     'RETURN IF ( n < 10, "not enough data (n=" & n & ")", FORMAT ( [Median revenue surprise], "+0.0%;-0.0%" ) & " above the midpoint (n=" & n & ")" )',
     None, "1 Counts"),
    # Next release (forward-looking; one company at a time, pooled history for context)
    ("Open guide label",
     'VAR t = FILTER ( guidance, guidance[metric] = "revenue" && guidance[outcome] = "pending" )\n'
     'VAR q = MAXX ( t, guidance[target_quarter] )\n'
     'VAR r = FILTER ( t, guidance[target_quarter] = q )\n'
     'VAR lo = MINX ( r, guidance[low] )\nVAR hi = MAXX ( r, guidance[high] )\n'
     'VAR pub = MAXX ( r, guidance[published_in_quarter] )\n'
     'RETURN IF ( NOT HASONEVALUE ( companies[ticker] ), "Pick one company",\n'
     '    IF ( ISBLANK ( q ), "No open revenue guide in the data",\n'
     '        q & ": " & FORMAT ( lo, "$#,0" ) & "M to " & FORMAT ( hi, "$#,0" ) & "M (given with " & pub & " results)" ) )',
     None, "7 Next release"),
    ("Open guide thresholds",
     'VAR t = FILTER ( guidance, guidance[metric] = "revenue" && guidance[outcome] = "pending" )\n'
     'VAR q = MAXX ( t, guidance[target_quarter] )\n'
     'VAR r = FILTER ( t, guidance[target_quarter] = q )\n'
     'VAR l = MINX ( r, guidance[low] )\nVAR h = MAXX ( r, guidance[high] )\n'
     'VAR lo = IF ( l = h, l * 0.995, l )\nVAR hi = IF ( l = h, h * 1.005, h )\n'
     'RETURN IF ( HASONEVALUE ( companies[ticker] ) && NOT ISBLANK ( q ),\n'
     '    "Beat: above " & FORMAT ( hi, "$#,0" ) & "M.   Met: " & FORMAT ( lo, "$#,0" ) & "M to " & FORMAT ( hi, "$#,0" ) & "M.   Missed: below " & FORMAT ( lo, "$#,0" ) & "M." )',
     None, "7 Next release"),
    ("Last release label",
     'VAR last = TOPN ( 1, releases, releases[filing_date], DESC )\n'
     'VAR fp = MAXX ( last, releases[fiscal_period] )\nVAR fd = MAXX ( last, releases[filing_date] )\n'
     'VAR o = MAXX ( last, releases[rev_outcome] )\nVAR d = MAXX ( last, releases[seq_guide_dir] )\nVAR tn = MAXX ( last, releases[tone] )\n'
     'RETURN IF ( HASONEVALUE ( companies[ticker] ),\n'
     '    fp & " (filed " & FORMAT ( fd, "yyyy-mm-dd" ) & "): revenue " & IF ( o = "", "not scored", o ) & " vs. its guide; next-quarter guide "\n'
     '        & IF ( d = "", "n/a", d ) & "; tone " & IF ( tn = "", "n/a", tn ) & "." )',
     None, "7 Next release"),
    ("Revenue guides beat", 'CALCULATE ( COUNTROWS ( guidance ), guidance[metric] = "revenue", guidance[outcome] = "beat" ) + 0', "0", "1 Counts"),
    ("Revenue guides met", 'CALCULATE ( COUNTROWS ( guidance ), guidance[metric] = "revenue", guidance[outcome] = "met" ) + 0', "0", "1 Counts"),
    ("Revenue guides missed", 'CALCULATE ( COUNTROWS ( guidance ), guidance[metric] = "revenue", guidance[outcome] = "missed" ) + 0', "0", "1 Counts"),
    ("Close price", "IF ( HASONEVALUE ( companies[ticker] ), MAX ( prices[close] ) )", "$#,0.00", "6 Company track record"),
    ("Earnings day", "IF ( HASONEVALUE ( companies[ticker] ), MAX ( prices[release_close] ) )", "$#,0.00", "6 Company track record"),
    ("Company (indexed)", "IF ( HASONEVALUE ( companies[ticker] ), MAX ( prices[index_company] ) )", "0", "6 Company track record"),
    ("SMH chip ETF (indexed)", "IF ( HASONEVALUE ( companies[ticker] ), MAX ( prices[index_bench] ) )", "0", "6 Company track record"),
    ("Revenue surprise (quarter)", "MAX ( guidance[surprise_vs_mid] )", PCT_SIGNED, "7 Next release"),
    ("Beat: total day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Revenue vs. prior guide (P1)", group_summary[group] = "beat", group_summary[metric] = "Total day 1 vs SMH" )', None, "7 Next release"),
    ("Beat: tradeable day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Revenue vs. prior guide (P1)", group_summary[group] = "beat", group_summary[metric] = "Tradeable day 1 vs SMH" )', None, "7 Next release"),
    ("Beat: tradeable day 20", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Revenue vs. prior guide (P1)", group_summary[group] = "beat", group_summary[metric] = "Tradeable day 20 vs SMH" )', None, "7 Next release"),
    ("Met: total day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Revenue vs. prior guide (P1)", group_summary[group] = "met", group_summary[metric] = "Total day 1 vs SMH" )', None, "7 Next release"),
    ("Met: tradeable day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Revenue vs. prior guide (P1)", group_summary[group] = "met", group_summary[metric] = "Tradeable day 1 vs SMH" )', None, "7 Next release"),
    ("Met: tradeable day 20", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Revenue vs. prior guide (P1)", group_summary[group] = "met", group_summary[metric] = "Tradeable day 20 vs SMH" )', None, "7 Next release"),
    ("Missed: total day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Revenue vs. prior guide (P1)", group_summary[group] = "missed", group_summary[metric] = "Total day 1 vs SMH" )', None, "7 Next release"),
    ("Missed: tradeable day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Revenue vs. prior guide (P1)", group_summary[group] = "missed", group_summary[metric] = "Tradeable day 1 vs SMH" )', None, "7 Next release"),
    ("Missed: tradeable day 20", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Revenue vs. prior guide (P1)", group_summary[group] = "missed", group_summary[metric] = "Tradeable day 20 vs SMH" )', None, "7 Next release"),
    ("Guide up: total day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Next-quarter guide direction (P2)", group_summary[group] = "up", group_summary[metric] = "Total day 1 vs SMH" )', None, "7 Next release"),
    ("Guide up: tradeable day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Next-quarter guide direction (P2)", group_summary[group] = "up", group_summary[metric] = "Tradeable day 1 vs SMH" )', None, "7 Next release"),
    ("Guide up: tradeable day 20", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Next-quarter guide direction (P2)", group_summary[group] = "up", group_summary[metric] = "Tradeable day 20 vs SMH" )', None, "7 Next release"),
    ("Guide flat: total day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Next-quarter guide direction (P2)", group_summary[group] = "flat", group_summary[metric] = "Total day 1 vs SMH" )', None, "7 Next release"),
    ("Guide flat: tradeable day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Next-quarter guide direction (P2)", group_summary[group] = "flat", group_summary[metric] = "Tradeable day 1 vs SMH" )', None, "7 Next release"),
    ("Guide flat: tradeable day 20", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Next-quarter guide direction (P2)", group_summary[group] = "flat", group_summary[metric] = "Tradeable day 20 vs SMH" )', None, "7 Next release"),
    ("Guide down: total day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Next-quarter guide direction (P2)", group_summary[group] = "down", group_summary[metric] = "Total day 1 vs SMH" )', None, "7 Next release"),
    ("Guide down: tradeable day 1", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Next-quarter guide direction (P2)", group_summary[group] = "down", group_summary[metric] = "Tradeable day 1 vs SMH" )', None, "7 Next release"),
    ("Guide down: tradeable day 20", 'CALCULATE ( MAX ( group_summary[display] ), group_summary[view] = "default (one-offs left out)", group_summary[dimension] = "Next-quarter guide direction (P2)", group_summary[group] = "down", group_summary[metric] = "Tradeable day 20 vs SMH" )', None, "7 Next release"),
    ("Leadership events", "COUNTROWS ( leadership_events )", "0", "5 Leadership"),
    ("CEO/CFO events", 'CALCULATE ( [Leadership events], leadership_events[tier] = "primary" )', "0", "5 Leadership"),
    ("Guides beat before", "SUM ( leadership_events[before_beat] )", "0", "5 Leadership"),
    ("Guides beat after", "SUM ( leadership_events[after_beat] )", "0", "5 Leadership"),
    ("Guides scored before", "SUM ( leadership_events[before_guides_scored] )", "0", "5 Leadership"),
    ("Guides scored after", "SUM ( leadership_events[after_guides_scored] )", "0", "5 Leadership"),
]


def measures_tmdl() -> str:
    L = ["table _Measures", f"\tlineageTag: {stable_uuid('t', '_Measures')}", ""]
    for name, dax, fmt, folder in MEASURES:
        lines = dax.split("\n")
        if len(lines) == 1:
            L.append(f"\tmeasure {tmdl_name(name)} = {lines[0]}")
        else:
            L.append(f"\tmeasure {tmdl_name(name)} =")
            L.extend("\t\t\t" + ln for ln in lines)
        if fmt:
            L.append(f"\t\tformatString: {fmt}")
        L.append(f"\t\tdisplayFolder: {folder}")
        L.append(f"\t\tlineageTag: {stable_uuid('m', name)}")
        L.append("")
    L += [
        "\tcolumn Column1",
        "\t\tdataType: string",
        "\t\tisHidden",
        f"\t\tlineageTag: {stable_uuid('c', '_Measures', 'Column1')}",
        "\t\tsummarizeBy: none",
        "\t\tsourceColumn: Column1",
        "",
        "\t\tannotation SummarizationSetBy = Automatic",
        "",
        "\tpartition _Measures = m",
        "\t\tmode: import",
        "\t\tsource =",
        "\t\t\t\tlet",
        "\t\t\t\t    Source = #table(type table [Column1 = text], {})",
        "\t\t\t\tin",
        "\t\t\t\t    Source",
        "",
        "\tannotation PBI_ResultType = Table",
        "",
    ]
    return "\n".join(L) + "\n"


RELATIONSHIPS = [
    # (many-side table.col, one-side table.col, one_to_one)
    ("releases.ticker", "companies.ticker", False),
    ("company_scorecard.ticker", "companies.ticker", False),
    ("leadership_events.ticker", "companies.ticker", False),
    ("leadership_timeline.ticker", "companies.ticker", False),
    ("leadership_changes.ticker", "companies.ticker", False),
    ("deepdive_context.release_id", "releases.release_id", True),
    ("guidance.release_id", "releases.release_id", False),
    ("prices.ticker", "companies.ticker", False),
]


def relationships_tmdl() -> str:
    L = []
    for frm, to, one in RELATIONSHIPS:
        L.append(f"relationship {stable_uuid('r', frm, to)}")
        if one:
            L.append("\tfromCardinality: one")
            L.append("\tcrossFilteringBehavior: bothDirections")
        L.append(f"\tfromColumn: {frm}")
        L.append(f"\ttoColumn: {to}")
        L.append("")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------------------------
# Report (PBIR) helpers
# --------------------------------------------------------------------------------------------
def lit(v) -> dict:
    if isinstance(v, bool):
        s = "true" if v else "false"
    elif isinstance(v, (int, float)):
        s = f"{v}D"
    else:
        s = "'" + str(v).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": s}}}


def col(table: str, c: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": c}}


def meas(name: str) -> dict:
    return {"Measure": {"Expression": {"SourceRef": {"Entity": "_Measures"}}, "Property": name}}


def proj(field: dict, display: str | None = None) -> dict:
    if "Measure" in field:
        t, p = "_Measures", field["Measure"]["Property"]
    else:
        t, p = field["Column"]["Expression"]["SourceRef"]["Entity"], field["Column"]["Property"]
    out = {"field": field, "queryRef": f"{t}.{p}", "nativeQueryRef": p}
    if display:
        out["displayName"] = display
    return out


def F(spec: str) -> dict:
    """'releases.ticker' -> column, '[Releases]' -> measure."""
    if spec.startswith("["):
        return meas(spec[1:-1])
    t, c = spec.split(".", 1)
    return col(t, c)


class Page:
    def __init__(self, name: str, display: str, height: int):
        self.name, self.display, self.height = name, display, height
        self.visuals: list[dict] = []

    def add(self, vtype: str, x, y, w, h, *, query=None, objects=None, title=None,
            vco=None, sort=None, filters=None) -> dict:
        vid = stable_id(self.name, str(len(self.visuals)))
        visual: dict = {"visualType": vtype}
        if query:
            visual["query"] = {"queryState": query}
            if sort:
                visual["query"]["sortDefinition"] = sort
        if objects:
            visual["objects"] = objects
        containers = dict(vco or {})
        if title:
            containers["title"] = [{"properties": {"show": lit(True), "text": lit(title)}}]
        if containers:
            visual["visualContainerObjects"] = containers
        visual["drillFilterOtherVisuals"] = True
        v = {
            "$schema": VC_SCHEMA,
            "name": vid,
            "position": {"x": x, "y": y, "z": len(self.visuals) * 1000, "height": h, "width": w,
                         "tabOrder": len(self.visuals) * 1000},
            "visual": visual,
        }
        if filters:
            v["filterConfig"] = {"filters": filters}
        self.visuals.append(v)
        return v

    # ---- visual builders ----
    def text(self, x, y, w, h, paragraphs: list, size=10, bold=False, color=INK, bg=None, card=False):
        paras = []
        for p in paragraphs:
            runs = p if isinstance(p, list) else [(p, {})]
            text_runs = []
            for value, style in runs:
                ts = {"fontSize": f"{style.get('size', size)}pt", "color": style.get("color", color)}
                if style.get("bold", bold):
                    ts["fontWeight"] = "bold"
                text_runs.append({"value": value, "textStyle": ts})
            paras.append({"textRuns": text_runs})
        vco = {}
        if bg or card:
            vco["background"] = [{"properties": {"show": lit(True), "color": {"solid": {"color": lit(bg or CARD)}},
                                                 "transparency": lit(0)}}]
        if card:
            vco["border"] = [{"properties": {"show": lit(True), "color": {"solid": {"color": lit(LINE)}},
                                             "radius": lit(RADIUS)}}]
            vco["padding"] = [{"properties": {"top": lit(12), "bottom": lit(12), "left": lit(16), "right": lit(16)}}]
        if bg and not card:
            vco["border"] = [{"properties": {"show": lit(True), "color": {"solid": {"color": lit(bg)}},
                                             "radius": lit(10)}}]
        return self.add("textbox", x, y, w, h,
                        objects={"general": [{"properties": {"paragraphs": paras}}]}, vco=vco)

    def header(self, title: str, subtitle: str | None = None):
        self.text(16, 12, 1248, 56, [[("PROMISED VS. DELIVERED  ·  ", {"size": 11, "bold": True, "color": ACCENT}),
                                      (title, {"size": 20, "bold": True, "color": BANNER_INK})]],
                  bg=BANNER, card=(BANNER == CARD))
        self.text(16, 70, 1248, 26, [[("ⓘ  " + DISCLAIMER, {"size": 9, "color": MUTED})]])
        if subtitle:
            self.text(16, 94, 1248, 32, [[(subtitle, {"size": 11, "color": TITLE})]])

    def card(self, x, y, w, h, measure: str, title: str, font=24):
        return self.add("card", x, y, w, h,
                        query={"Values": {"projections": [proj(meas(measure))]}},
                        objects={"categoryLabels": [{"properties": {"show": lit(False)}}],
                                 "labels": [{"properties": {"fontSize": lit(font)}}]},
                        title=title)

    def multirow(self, x, y, w, h, measures: list[str], title: str):
        return self.add("multiRowCard", x, y, w, h,
                        query={"Values": {"projections": [proj(meas(m)) for m in measures]}},
                        title=title)

    def table(self, x, y, w, h, fields: list, title: str, sort=None, wrap=True, widths: dict | None = None):
        projs = []
        for f in fields:
            spec, disp = (f if isinstance(f, tuple) else (f, None))
            if disp is None and not spec.startswith("["):
                disp = pretty(spec.split(".", 1)[1])
            projs.append(proj(F(spec), disp))
        objects = {}
        if widths:
            objects["columnWidth"] = [
                {"properties": {"value": lit(float(px))},
                 "selector": {"metadata": (f"_Measures.{k[1:-1]}" if k.startswith("[") else k)}}
                for k, px in widths.items()]
        if wrap:
            objects["values"] = [{"properties": {"wordWrap": lit(True)}}]
            objects["columnHeaders"] = [{"properties": {"wordWrap": lit(True)}}]
        return self.add("tableEx", x, y, w, h, query={"Values": {"projections": projs}},
                        objects=objects or None, title=title, sort=sort)

    def slicer(self, x, y, w, h, spec: str, title: str, default: str | None = None,
               single=True, dropdown=True):
        objects = {
            "data": [{"properties": {"mode": lit("Dropdown" if dropdown else "Basic")}}],
            "selection": [{"properties": {"strictSingleSelect": lit(single), "singleSelect": lit(single)}}],
        }
        if default is not None:
            t, c = spec.split(".", 1)
            objects["general"] = [{"properties": {"filter": {"filter": {
                "Version": 2,
                "From": [{"Name": "s", "Entity": t, "Type": 0}],
                "Where": [{"Condition": {"In": {
                    "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "s"}}, "Property": c}}],
                    "Values": [[{"Literal": {"Value": "'" + default.replace("'", "''") + "'"}}]],
                }}}],
            }}}}]
        return self.add("slicer", x, y, w, h,
                        query={"Values": {"projections": [dict(proj(F(spec)), active=True)]}},
                        objects=objects, title=title)

    def bar(self, x, y, w, h, category: str, values: list[str], title: str, vtype="clusteredBarChart",
            tooltips: list[str] | None = None, colors: dict | None = None, sort_by: str | None = None,
            single_color: str | None = None):
        q = {"Category": {"projections": [dict(proj(F(category)), active=True)]},
             "Y": {"projections": [proj(F(v)) for v in values]}}
        if tooltips:
            q["Tooltips"] = {"projections": [proj(F(t)) for t in tooltips]}
        objects = {}
        if colors:
            objects["dataPoint"] = [
                {"properties": {"fill": {"solid": {"color": lit(c)}}},
                 "selector": {"metadata": f"_Measures.{m}"}} for m, c in colors.items()]
        elif single_color:
            objects["dataPoint"] = [{"properties": {"fill": {"solid": {"color": lit(single_color)}}}}]
        objects["labels"] = [{"properties": {"show": lit(True)}}]
        objects["categoryAxis"] = [{"properties": {"showAxisTitle": lit(False)}}]
        objects["valueAxis"] = [{"properties": {"showAxisTitle": lit(False)}}]
        sort = None
        if sort_by:
            sort = {"sort": [{"field": F(sort_by), "direction": "Descending"}], "isDefaultSort": False}
        return self.add(vtype, x, y, w, h, query=q, objects=objects, title=title, sort=sort)


def series_chart(page: "Page", vtype: str, x, y, w, h, category: str, values: list[str], title: str,
                 colors: dict, dashed: tuple = (), sort_category: bool = True, tooltips=None,
                 markers_only: tuple = (), no_markers: tuple = ()):
    q = {"Category": {"projections": [dict(proj(F(category)), active=True)]},
         "Y": {"projections": [proj(F(v)) for v in values]}}
    if tooltips:
        q["Tooltips"] = {"projections": [proj(F(t)) for t in tooltips]}
    objects = {
        "dataPoint": [{"properties": {"fill": {"solid": {"color": lit(c)}}},
                       "selector": {"metadata": f"_Measures.{m}"}} for m, c in colors.items()],
        "categoryAxis": [{"properties": {"showAxisTitle": lit(False)}}],
        "valueAxis": [{"properties": {"showAxisTitle": lit(False)}}],
        "legend": [{"properties": {"show": lit(True), "position": lit("Top")}}],
    }
    if vtype == "lineChart":
        objects["lineStyles"] = [{"properties": {"strokeWidth": lit(0 if m in markers_only else 2 if m in dashed else 3),
                                                 "lineStyle": lit("dashed" if m in dashed else "solid"),
                                                 "showMarker": lit(m not in no_markers),
                                                 **({"markerSize": lit(7)} if m in markers_only else {})},
                                  "selector": {"metadata": f"_Measures.{m}"}} for m in colors]
    else:
        objects["labels"] = [{"properties": {"show": lit(True)}}]
    sort = None
    if sort_category:
        sort = {"sort": [{"field": F(category), "direction": "Ascending"}], "isDefaultSort": False}
    return page.add(vtype, x, y, w, h, query=q, objects=objects, title=title, sort=sort)


# --------------------------------------------------------------------------------------------
# Pages (follow docs/POWER_BI_GUIDE.md Part C)
# --------------------------------------------------------------------------------------------
def md_section(path: Path, start: str, stop_prefix: str = "## ") -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    out, on = [], False
    for ln in lines:
        if ln.strip() == start:
            on = True
            continue
        if on and ln.startswith(stop_prefix):
            break
        if on:
            out.append(ln)
    # join wrapped bullet lines into paragraphs
    paras, cur = [], ""
    for ln in out:
        if not ln.strip():
            if cur:
                paras.append(cur)
            cur = ""
        elif ln.lstrip().startswith("- "):
            if cur:
                paras.append(cur)
            cur = "• " + ln.lstrip()[2:]
        else:
            cur = (cur + " " + ln.strip()) if cur else ln.strip()
    if cur:
        paras.append(cur)
    return [re.sub(r"[*_]{1,2}([^*_]+)[*_]{1,2}", r"\1", p) for p in paras]


def build_pages(default_release: str) -> list[Page]:
    pages = []

    # ---- Page 1
    p = Page("p1_overview", "1 Overview", 2000)
    p.header("An Earnings Guidance Research Tool: what we found", "We compare what companies promised (their own revenue forecast, called guidance) with what they delivered, "
             "then look at how the stock moved. Sample: 25 US-listed semiconductor companies, Sept 2024 to Nov 2026.")
    p.card(16, 136, 300, 110, "Releases", "Earnings reports studied")
    p.card(332, 136, 300, 110, "Companies", "Companies studied")
    p.card(648, 136, 300, 110, "Revenue guides scored", "Revenue promises checked")
    p.card(964, 136, 300, 110, "Already priced in (P3)", "Priced in at the open", font=18)
    p.table(16, 608, 1248, 230, [
        ("headline_results.question", "Question"), ("headline_results.result", "What we measured"),
        ("headline_results.display", "Result [likely range]"),
        ("headline_results.n", "Cases (n)"), ("headline_results.interval_excludes_zero", "Clear result?")],
        "The three questions in detail (a result is clear when its likely range does not include 0%)",
        widths={"headline_results.question": 80, "headline_results.result": 620,
                "headline_results.display": 230, "headline_results.n": 100,
                "headline_results.interval_excludes_zero": 110})
    p.bar(16, 262, 760, 330, "headline_results.chart_label",
          ["[Headline estimate]"], "Main results: return vs. chip stocks (hover for likely range)",
          tooltips=["[Headline 95% low]", "[Headline 95% high]"], single_color=BAR)
    p.table(16, 854, 760, 300, [
        "exploratory_checks.metric", "exploratory_checks.version", "exploratory_checks.companies",
        "exploratory_checks.n_beat", "exploratory_checks.n_met_or_missed",
        ("exploratory_checks.display", "Difference [likely range]")],
        "Extra check: is the \"beat\" result really about the company? (exploratory)",
        widths={"exploratory_checks.metric": 140, "exploratory_checks.version": 190,
                "exploratory_checks.companies": 75, "exploratory_checks.n_beat": 55,
                "exploratory_checks.n_met_or_missed": 75, "exploratory_checks.display": 170})
    p.text(792, 854, 472, 300, [
        [("Key terms", {"bold": True, "size": 12, "color": TITLE})],
        [("Guidance (the promise): ", {"bold": True}), ('the revenue range a company says it expects for next quarter.', {})],
        [("Delivered: ", {"bold": True}), ('the revenue the company actually reported for that quarter.', {})],
        [("Beat / met / missed: ", {"bold": True}), ("delivered above / inside / below the promised range. Compared with the company's own promise, not Wall Street forecasts.", {})],
        [("SMH: ", {"bold": True}), ('a fund that holds the biggest chip stocks. "vs SMH" = how much better or worse a stock did than chip stocks overall.', {})],
        [("Total vs. tradeable: ", {"bold": True}), ('total starts at the last price before the news; tradeable starts at the first price an ordinary investor could actually buy at.', {})],
        [("95% interval (likely range): ", {"bold": True}), ('where the true answer most likely is. If it includes 0%, we can\'t rule out "no effect".', {})],
        [("n: ", {"bold": True}), ('how many cases a number is based on. Averages need at least 10.', {})]], size=9, card=True)
    p.text(16, 1170, 1248, 380, [
        [("What the results mean, in plain words", {"bold": True, "size": 12, "color": TITLE})],
        [("1. Companies usually promise less than they deliver. ", {"bold": True}), ('Of 189 revenue promises, 80 came in above the range, 108 inside it and only 1 below. So "met" is normal, not a letdown.', {})],
        [("2. Beating the promise did not mean a better stock. ", {"bold": True}), ('Over the next 20 trading days, stocks that beat did about 4.6% worse than chip stocks overall compared with those that met (likely range -8.3% to -0.7%). This is mostly because some companies beat every time; within the same company the gap disappears (exploratory check).', {})],
        [("3. A raised forecast moves the stock before the regular session opens. ", {"bold": True}), ("Counted from the previous close, stocks that raised next quarter's forecast did 2.8% better on day 1. Counted from the first price you could buy at, they did 1.9% worse: the jump happens overnight, then partly fades.", {})],
        [("4. Most of the reaction is already in the opening price. ", {"bold": True}), ('About 64% of the day-1 move (likely range 54% to 73%) is there at the open. After the open there is no consistent further drift (+0.3%, likely range -1.1% to +1.6%).', {})],
        [("With three questions, one \"clear\" result could appear by chance, so treat any single result with care. Research tool, not investment advice.", {"size": 9, "color": MUTED})]],
        size=10, card=True)
    limits = md_section(ROOT / "docs" / "METHODOLOGY.md", "## 6. Known limitations (also in README and dashboard)")
    p.text(16, 1566, 1248, 210, [[("Limitations", {"bold": True, "size": 11, "color": TITLE})]] + limits,
           size=9, color=MUTED, card=True)
    p.text(792, 262, 472, 330, [
        [("Three things the data says", {"bold": True, "size": 13, "color": TITLE})],
        [("1. Most of the move happens before the regular session opens. ", {"bold": True}), ("About 64% of the first day's move is already in the opening price.", {})],
        [("2. Companies usually promise less than they deliver. ", {"bold": True}), ('Only 1 of 189 revenue promises was missed; the typical result lands about 2.4% above the middle of the promise.', {})],
        [("3. \"Beat\" mostly tells you which company it is. ", {"bold": True}), ('Stocks that beat did 4.6% worse over 20 days, but within the same company that gap is not clear (exploratory).', {})],
        [("Each bar on the left answers one question decided before looking at the data. Hover for its likely range.",
          {"size": 9, "color": MUTED})]], size=11, card=True)
    p.text(16, 1792, 1248, 190, [
        [("How we got from 224 reports to the main result", {"bold": True, "size": 12, "color": TITLE})],
        [("224  ", {"bold": True, "size": 13, "color": ACCENT}), ("earnings reports found in SEC filings (Sept 2024 to Nov 2026)", {})],
        [("177  ", {"bold": True, "size": 13, "color": ACCENT}), ("after leaving out reports with a major one-off, like a merger or a big charge (written rule)", {})],
        [("152  ", {"bold": True, "size": 13, "color": ACCENT}), ("have a revenue promise from the quarter before to check (beat / met / missed)", {})],
        [("144  ", {"bold": True, "size": 13, "color": ACCENT}), ("also have 20 trading days of prices afterwards (used for the main beat-vs-met result)", {})],
        [("Across all 224 reports, 189 revenue promises could be checked (the 189 figure includes reports with one-offs).", {"size": 9, "color": MUTED})]], size=10, card=True)
    pages.append(p)

    # ---- Company track record (new)
    p = Page("p2a_company", "2 Company track record", 1180)
    p.header("Company track record: what management promised vs. what it delivered",
             "Pick a company. Grey dashed lines are the revenue range it guided to; the teal line is what it "
             "then reported. No company averages: at most 8 scored guides each (n < 10).")
    p.slicer(16, 136, 300, 70, "companies.ticker", "Company", default="NVDA")
    p.card(332, 136, 932, 70, "Company record label", "Revenue guides", font=16)
    series_chart(p, "lineChart", 16, 222, 1248, 400, "guidance.target_quarter",
                 ["[Promised: low end]", "[Promised: high end]", "[Delivered (actual)]"],
                 "Promised vs. delivered revenue, $M: grey dashed lines = the promised range, teal line = what was actually delivered",
                 colors={"Promised: low end": GREY, "Promised: high end": GREY, "Delivered (actual)": TEAL},
                 dashed=("Promised: low end", "Promised: high end"),
                 tooltips=["[Surprise vs midpoint]"])
    series_chart(p, "clusteredColumnChart", 16, 638, 1248, 300, "releases.fiscal_period",
                 ["[Company reaction total d1]", "[Company reaction tradeable d20]"],
                 "How the stock moved after each report, compared with chip stocks overall (SMH): first day, and 20 trading days after the open",
                 colors={"Company reaction total d1": NAVY, "Company reaction tradeable d20": TEAL})
    p.table(16, 954, 1248, 210, [
        ("guidance.target_quarter", "Quarter"), ("guidance.low", "Promised: low ($M)"), ("guidance.high", "Promised: high ($M)"),
        ("guidance.actual_value", "Delivered: actual ($M)"),
        ("guidance.surprise_vs_mid", "Delivered vs. middle of promise"), ("guidance.outcome", "Result")],
        "Promised vs. delivered, side by side, quarter by quarter",
        sort={"sort": [{"field": col("guidance", "target_quarter"), "direction": "Ascending"}]})
    for v in p.visuals:  # make room for the price charts (appended, so visual ids stay stable)
        if v["position"]["y"] >= 222:
            v["position"]["y"] += 672
    p.height += 672
    series_chart(p, "lineChart", 16, 222, 1248, 340, "prices.date", ["[Close price]", "[Earnings day]"],
                 "Daily closing price, $ (dots = earnings release days; hover for the date)",
                 colors={"Close price": NAVY, "Earnings day": ORANGE},
                 markers_only=("Earnings day",), no_markers=("Close price",), sort_category=False)
    series_chart(p, "lineChart", 16, 578, 1248, 300, "prices.date", ["[Company (indexed)]", "[SMH chip ETF (indexed)]"],
                 "Company vs. the SMH chip ETF, both set to 100 on the first day (above SMH = did better than chip stocks overall)",
                 colors={"Company (indexed)": TEAL, "SMH chip ETF (indexed)": GREY},
                 dashed=("SMH chip ETF (indexed)",), no_markers=("Company (indexed)", "SMH chip ETF (indexed)"),
                 sort_category=False)
    pages.append(p)

    # ---- Next release (forward-looking)
    p = Page("p2b_next_release", "3 Next release", 1120)
    p.header("Next release: the open guide and how similar past releases played out",
             "Pick a company. The open guide fills in on its own: rerun the pipeline after the company reports "
             "and re-extract the Power BI folder. History below is all companies pooled (no per-company averages, n < 10).")
    p.slicer(16, 136, 300, 70, "companies.ticker", "Company", default="NVDA")
    p.card(332, 136, 932, 70, "Open guide label", "Open revenue guide (what management promised for the next report)", font=16)
    p.card(16, 222, 1248, 60, "Open guide thresholds", "What would count as beat / met / missed", font=13)
    p.card(16, 298, 616, 70, "Company record label", "Track record so far (revenue guides)", font=13)
    p.card(648, 298, 616, 70, "Last release label", "Last time", font=11)
    series_chart(p, "clusteredColumnChart", 16, 384, 1248, 280, "guidance.target_quarter",
                 ["[Revenue surprise (quarter)]"],
                 "This company's past results vs. the guide midpoint (revenue, each quarter)",
                 colors={"Revenue surprise (quarter)": TEAL})
    p.multirow(16, 680, 408, 200, ["[Beat: total day 1]", "[Beat: tradeable day 1]", "[Beat: tradeable day 20]"],
               "Past releases that beat their guide")
    p.multirow(436, 680, 408, 200, ["[Met: total day 1]", "[Met: tradeable day 1]", "[Met: tradeable day 20]"],
               "Past releases that met their guide")
    p.multirow(856, 680, 408, 200, ["[Missed: total day 1]", "[Missed: tradeable day 1]", "[Missed: tradeable day 20]"],
               "Past releases that missed their guide")
    p.multirow(16, 896, 408, 200, ["[Guide up: total day 1]", "[Guide up: tradeable day 1]", "[Guide up: tradeable day 20]"],
               "Past releases with next guide up")
    p.multirow(436, 896, 408, 200, ["[Guide flat: total day 1]", "[Guide flat: tradeable day 1]", "[Guide flat: tradeable day 20]"],
               "Past releases with next guide flat")
    p.multirow(856, 896, 408, 200, ["[Guide down: total day 1]", "[Guide down: tradeable day 1]", "[Guide down: tradeable day 20]"],
               "Past releases with next guide down")
    pages.append(p)

    # ---- Page 2
    p = Page("p2_said_vs_delivered", "4 All companies", 1640)
    p.header("Promised vs. delivered: guidance credibility by company")
    p.slicer(16, 100, 240, 70, "company_scorecard.metric", "Measure", default="revenue")
    p.slicer(272, 100, 240, 70, "company_scorecard.basis", "Basis", single=False)
    p.slicer(528, 100, 240, 70, "companies.ticker", "Company", single=False)
    p.card(792, 100, 472, 110, "Revenue beat rate label", "All companies, revenue (pooled)", font=20)
    p.bar(16, 186, 760, 560, "company_scorecard.ticker",
          ["[Scorecard beat]", "[Scorecard met]", "[Scorecard missed]"],
          "Guides beat / met / missed, by company (counts)", vtype="barChart",
          colors={"Scorecard beat": TEAL, "Scorecard met": GREY, "Scorecard missed": ORANGE},
          sort_by="[Scorecard beat]")
    p.text(792, 226, 472, 140, [
        "About 2 years of data gives each company at most 8 scored guides per measure, so no "
        "per-company rate is shown (n < 10). Counts only.",
        "Beat = teal, met = grey, missed = orange."], size=10, color=MUTED, card=True)
    p.table(16, 762, 1248, 460, [
        "guidance.ticker", "guidance.published_in_quarter", "guidance.metric", "guidance.basis",
        ("guidance.low", "Promised: low"), ("guidance.high", "Promised: high"), ("guidance.actual_value", "Delivered: actual"),
        ("guidance.surprise_vs_mid", "Delivered vs. middle of promise"), ("guidance.outcome", "Result"), "guidance.note"],
        "Every guide and how it turned out (filtered by the Company slicer)")
    p.visuals[-1]["position"]["y"] = 1162
    series_chart(p, "clusteredColumnChart", 16, 762, 900, 384, "guidance.surprise_bucket",
                 ["[Revenue guides scored]"],
                 "How far above or below the guide midpoint revenue landed (number of guides; 1% buckets, ends capped)",
                 colors={"Revenue guides scored": TEAL})
    p.add("donutChart", 792, 382, 472, 364,
          query={"Y": {"projections": [proj(meas(m)) for m in ("Revenue guides beat", "Revenue guides met", "Revenue guides missed")]}},
          objects={"dataPoint": [{"properties": {"fill": {"solid": {"color": lit(c)}}},
                                  "selector": {"metadata": f"_Measures.{m}"}}
                                 for m, c in (("Revenue guides beat", TEAL), ("Revenue guides met", GREY),
                                              ("Revenue guides missed", ORANGE))],
                   "legend": [{"properties": {"show": lit(True), "position": lit("Right")}}],
                   "labels": [{"properties": {"show": lit(True), "labelStyle": lit("Data value, percent of total")}}]},
          title="Revenue guides: beat / met / missed (all companies)")
    p.card(932, 762, 332, 384, "Median surprise label", "Typical revenue result vs. guide midpoint", font=20)
    pages.append(p)

    # ---- Page 3
    p = Page("p3_market_reaction", "5 Market reaction", 1100)
    p.header("Market reaction: total vs. tradeable moves by group")
    p.slicer(16, 100, 300, 70, "group_summary.view", "View", default="default (one-offs left out)")
    p.slicer(332, 100, 300, 70, "group_summary.metric", "Return measure", default="Tradeable day 20 vs SMH")
    p.slicer(648, 100, 360, 70, "group_summary.dimension", "Grouped by", default="Revenue vs. prior guide (P1)")
    p.bar(16, 186, 600, 380, "group_summary.group", ["[Group mean]"],
          "Average excess return (groups with n < 10 left blank)",
          tooltips=["[Group 95% low]", "[Group 95% high]", "[Group n]"], single_color=BAR)
    p.table(632, 186, 632, 380, [
        "group_summary.dimension", "group_summary.group", "group_summary.kind", "group_summary.n",
        "group_summary.n_companies", ("group_summary.display", "Mean [95% interval] (n)")],
        "Groups with 95% intervals (kind = exploratory rows are not pre-registered)",
        widths={"group_summary.dimension": 150, "group_summary.group": 110, "group_summary.kind": 75,
                "group_summary.n": 45, "group_summary.n_companies": 75, "group_summary.display": 140})
    p.add("scatterChart", 16, 582, 860, 500, query={
        "Category": {"projections": [dict(proj(col("releases", "release_label")), active=True)]},
        "X": {"projections": [proj(meas("Scatter opening gap"))]},
        "Y": {"projections": [proj(meas("Scatter move after open"))]},
    }, title="Opening gap (x) vs. move after the open (y), one dot per release, default sample")
    p.card(892, 582, 372, 150, "Share priced in (live)",
           "Priced in at the open (exploratory)", font=22)
    p.text(892, 748, 372, 200, [
        "The scatter is the picture behind P3. Dots near the horizontal 0 line mean the stock "
        "did little after the open, whatever the opening gap was.",
        "The headline P3 number with its 95% interval is on page 1."], size=10, color=MUTED, card=True)
    pages.append(p)

    # ---- Page 4
    p = Page("p4_release_deep_dive", "6 Release deep dive", 1180)
    p.header("Release deep dive: one release in context")
    p.slicer(16, 100, 420, 70, "releases.release_label", "Pick a release (type to search)",
             default=default_release)
    p.card(452, 100, 812, 70, "Selected release", "Selected release", font=18)
    p.multirow(16, 186, 620, 230, ["Promised (guide given last quarter)", "Delivered (revenue)",
                                   "Result vs guide", "Next-quarter guide"], "Promised vs. delivered")
    p.multirow(652, 186, 612, 230, ["Tone", "Tone evidence", "One-off items"], "Tone and one-offs")
    p.card(16, 432, 620, 100, "Track record going in", "Known before this release", font=14)
    p.table(652, 432, 612, 100, ["[This release d20]", "[Similar releases d20 (left out)]",
                                 "[All releases d20 (left out)]"],
            "Tradeable day-20 vs SMH: this release vs. others (this release left out)")
    p.table(16, 548, 1248, 110, ["releases.session", "releases.total_d1_SMH", "releases.tradeable_d1_SMH",
                                 "releases.gap_d1_SMH", "releases.volume_ratio"], "Day-1 detail")
    p.table(16, 674, 1248, 330, ["guidance.metric", "guidance.basis", "guidance.period", "guidance.low",
                                 "guidance.high", "guidance.outcome", "guidance.note"],
            "Guidance given in this release")
    p.table(16, 1020, 1248, 100, [("releases.exhibit_url", "Source (SEC filing)")], "Source")
    pages.append(p)

    # ---- Page 5
    p = Page("p5_leadership", "7 Leadership changes", 1400)
    p.header("Leadership changes: case studies (exploratory)",
             "27 CEO/CFO events in 2 years. Too few to generalize; each change has its own story.")
    p.slicer(16, 136, 300, 70, "leadership_events.tier", "Tier (primary = CEO/CFO)", single=False)
    p.slicer(332, 136, 300, 70, "companies.ticker", "Company", single=False)
    p.card(648, 136, 300, 100, "CEO/CFO events", "CEO/CFO events")
    p.card(964, 136, 300, 100, "Leadership events", "All leadership events")
    p.table(16, 252, 1248, 330, [
        "leadership_events.ticker", "leadership_events.filing_date", "leadership_events.summary",
        ("leadership_events.announce_total_d0_SMH", "Day 0 vs SMH"),
        ("leadership_events.announce_total_d1_SMH", "Day 1 vs SMH"),
        ("leadership_events.announce_confounded_by_earnings", "Confounded by earnings")],
        "Events (confounded = filed on an earnings day, so the move mixes both)")
    p.table(16, 598, 1248, 330, [
        "leadership_events.ticker", "leadership_events.filing_date",
        "leadership_events.before_beat", "leadership_events.before_met", "leadership_events.before_missed",
        "leadership_events.after_beat", "leadership_events.after_met", "leadership_events.after_missed",
        "leadership_events.before_tone", "leadership_events.after_tone"],
        "Guides before vs. after (same company, up to 4 releases each side; counts, not rates)")
    p.table(16, 944, 1248, 330, ["leadership_timeline.ticker", "leadership_timeline.date",
                                 "leadership_timeline.kind", "leadership_timeline.detail"],
            "Timeline (pick a company above)",
            sort={"sort": [{"field": col("leadership_timeline", "date"), "direction": "Ascending"}]})
    p.text(16, 1290, 1248, 80, [
        "Read with care: with at most 4 guides a side, one quarter changes the picture, and the "
        "industry cycle moves every company at once. Full write-up: docs/LEADERSHIP_CASE_STUDIES.md"],
        size=10, color=MUTED, card=True)
    pages.append(p)
    return pages


def nav_button(p: "Page", x, y, w, h, label: str, target: str, active: bool) -> dict:
    fill = ACCENT if active else SIDE
    v = p.add("actionButton", x, y, w, h, objects={
        "icon": [{"properties": {"shapeType": lit("blank")}, "selector": {"id": "default"}}],
        "outline": [{"properties": {"show": lit(False)}}],
        "fill": [{"properties": {"show": lit(True)}},
                 {"properties": {"fillColor": {"solid": {"color": lit(fill)}}, "transparency": lit(0)},
                  "selector": {"id": "default"}}],
        "text": [{"properties": {"show": lit(True)}},
                 {"properties": {"text": lit(label), "fontColor": {"solid": {"color": lit("#FFFFFF" if active else SIDE_INK)}},
                                 "fontSize": lit(11), "bold": lit(active), "horizontalAlignment": lit("left")},
                  "selector": {"id": "default"}}],
    }, vco={
        "background": [{"properties": {"show": lit(False)}}],
        "border": [{"properties": {"show": lit(False)}}],
        "dropShadow": [{"properties": {"show": lit(False)}}],
        "visualLink": [{"properties": {"show": lit(True), "type": lit("PageNavigation"),
                                       "navigationSection": lit(target)}}],
    })
    v["visual"]["visualContainerObjects"]["title"] = [{"properties": {"show": lit(False)}}]
    v["howCreated"] = "InsertVisualButton"
    return v


def add_sidebar(p: "Page", pages: list) -> None:
    """Dark left sidebar with one button per page. Existing visuals move right; new visuals are
    appended so the ids of the existing ones stay stable."""
    for v in p.visuals:
        v["position"]["x"] += SIDE_W
    p.text(0, 0, SIDE_W - 16, p.height, [
        [("PD  ", {"size": 13, "bold": True, "color": ACCENT}), ("Promised vs. Delivered", {"size": 13, "bold": True, "color": "#FFFFFF"})],
        [("PAGES", {"size": 8, "color": "#7F8BA6"})]], bg=SIDE)
    p.visuals[-1]["visual"]["visualContainerObjects"]["border"] = [{"properties": {"show": lit(False)}}]
    for i, q in enumerate(pages):
        label = re.sub(r"^\d+\s+", "", q.display)
        nav_button(p, 12, 92 + i * 46, SIDE_W - 40, 38, label, q.name, q.name == p.name)
    p.text(12, 92 + len(pages) * 46 + 24, SIDE_W - 40, 120, [
        [("Research tool", {"bold": True, "color": "#FFFFFF"})],
        "Not investment advice. \"Beat\" is versus the company's own guidance; no Wall Street consensus is used."],
        size=9, color="#AEB8CF", bg="#1B2A4A")


# --------------------------------------------------------------------------------------------
# Write everything
# --------------------------------------------------------------------------------------------
def wjson(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def wtext(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # TMDL: UTF-8 without BOM, CRLF is optional; keep LF.
    path.write_text(text, encoding="utf-8")


def build(data_folder: str, out_parent: Path = OUT_PARENT) -> Path:
    out = out_parent / NAME
    if out.exists():
        shutil.rmtree(out)
    sm = out / f"{NAME}.SemanticModel"
    rp = out / f"{NAME}.Report"

    # data copy, so the zip is self-contained
    (out / "data").mkdir(parents=True)
    for t in TABLES:
        shutil.copy2(EXPORTS / f"{t}.csv", out / "data" / f"{t}.csv")

    wjson(out / f"{NAME}.pbip", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
        "settings": {"enableAutoRecovery": True}})
    (out / ".gitignore").write_text("**/.pbi/localSettings.json\n**/.pbi/cache.abf\n", encoding="utf-8")

    # ---- semantic model
    wjson(sm / ".platform", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "SemanticModel", "displayName": NAME},
        "config": {"version": "2.0", "logicalId": stable_uuid("sm", NAME)}})
    wjson(sm / "definition.pbism", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "4.0", "settings": {}})
    wjson(sm / ".pbi" / "editorSettings.json", {
        "version": "1.0", "parallelQueryLoading": True, "typeDetectionEnabled": False,
        "relationshipImportEnabled": False, "shouldNotifyUserOfNameConflictResolution": True})
    d = sm / "definition"
    wtext(d / "database.tmdl", "database\n\tcompatibilityLevel: 1567\n\n")
    all_tables = TABLES + ["_Measures"]
    order = json.dumps(["DataFolder"] + all_tables)
    model = [
        "model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
        "\tsourceQueryCulture: en-US", "\tdataAccessOptions", "\t\tlegacyRedirects",
        "\t\treturnErrorValuesAsNull", "",
        'annotation PBI_ProTooling = ["DevMode"]', "",
        "annotation __PBI_TimeIntelligenceEnabled = 0", "",
        f"annotation PBI_QueryOrder = {order}", "",
    ]
    model += [f"ref table {tmdl_name(t)}" for t in all_tables]
    model += ["", "ref cultureInfo en-US", ""]
    wtext(d / "model.tmdl", "\n".join(model) + "\n")
    folder_literal = data_folder.rstrip("\\/").replace('"', '""')
    wtext(d / "expressions.tmdl",
          f'expression DataFolder = "{folder_literal}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
          f"\tlineageTag: {stable_uuid('e', 'DataFolder')}\n\n"
          "\tannotation PBI_ResultType = Text\n\n"
          "\tannotation PBI_NavigationStepName = Navigation\n\n")
    wtext(d / "cultures" / "en-US.tmdl",
          'cultureInfo en-US\n\n\tlinguisticMetadata =\n\t\t\t{\n\t\t\t  "Version": "1.0.0",\n'
          '\t\t\t  "Language": "en-US"\n\t\t\t}\n\t\tcontentType: json\n\n')
    for t in TABLES:
        text, _ = table_tmdl(t)
        wtext(d / "tables" / f"{t}.tmdl", text)
    wtext(d / "tables" / "_Measures.tmdl", measures_tmdl())
    wtext(d / "relationships.tmdl", relationships_tmdl())

    # ---- report
    wjson(rp / ".platform", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "Report", "displayName": NAME},
        "config": {"version": "2.0", "logicalId": stable_uuid("rp", NAME)}})
    wjson(rp / "definition.pbir", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}})
    rd = rp / "definition"
    wjson(rd / "version.json", {"$schema": f"{SCHEMA}/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    wjson(rd / "report.json", {
        "$schema": f"{SCHEMA}/report/3.0.0/schema.json",
        "themeCollection": {"baseTheme": {"name": "CY24SU10", "reportVersionAtImport": {
            "visual": "1.8.0", "report": "2.0.0", "page": "1.3.0"}, "type": "SharedResources"},
            "customTheme": {"name": "SaidVsDelivered.json", "reportVersionAtImport": {
                "visual": "1.8.0", "report": "2.0.0", "page": "1.3.0"}, "type": "RegisteredResources"}},
        "objects": {"section": [{"properties": {"verticalAlignment": lit("Top")}}]},
        "resourcePackages": [
            {"name": "SharedResources", "type": "SharedResources", "items": [
                {"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]},
            {"name": "RegisteredResources", "type": "RegisteredResources", "items": [
                {"name": "SaidVsDelivered.json", "path": "SaidVsDelivered.json", "type": "CustomTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useDefaultAggregateDisplayName": True},
    })
    theme_dst = rp / "StaticResources" / "SharedResources" / "BaseThemes" / "CY24SU10.json"
    theme_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(THEME_SRC, theme_dst)
    wjson(rp / "StaticResources" / "RegisteredResources" / "SaidVsDelivered.json", theme())

    _, rel_rows = read_csv("releases")
    labels = [r[2] for r in rel_rows]
    default_release = "NVDA FY2026 Q3 (2025-11-19)" if "NVDA FY2026 Q3 (2025-11-19)" in labels else labels[-1]
    pages = build_pages(default_release)
    page_w = 1280
    if SIDEBAR:
        page_w = 1280 + SIDE_W
        for p in pages:
            add_sidebar(p, pages)
    wjson(rd / "pages" / "pages.json", {
        "$schema": f"{SCHEMA}/pagesMetadata/1.0.0/schema.json",
        "pageOrder": [p.name for p in pages], "activePageName": pages[0].name})
    for p in pages:
        wjson(rd / "pages" / p.name / "page.json", {
            "$schema": f"{SCHEMA}/page/2.0.0/schema.json", "name": p.name, "displayName": p.display,
            "displayOption": "FitToWidth", "height": p.height, "width": page_w})
        for v in p.visuals:
            wjson(rd / "pages" / p.name / "visuals" / v["name"] / "visual.json", v)

    # zip
    zip_base = out_parent / NAME
    if Path(str(zip_base) + ".zip").exists():
        Path(str(zip_base) + ".zip").unlink()
    shutil.make_archive(str(zip_base), "zip", root_dir=out_parent, base_dir=NAME)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-folder", default=r"C:\SaidVsDelivered\data",
                    help="Folder on the Windows PC that holds the CSV files")
    ap.add_argument("--out", default=str(OUT_PARENT))
    ap.add_argument("--style", default="D", choices=sorted(STYLES), help="A navy & teal, B minimal light, C dark, D sidebar (default)")
    a = ap.parse_args()
    apply_style(a.style)
    out = build(a.data_folder, Path(a.out))
    print(f"Wrote {out} and {out}.zip (data folder: {a.data_folder})")


if __name__ == "__main__":
    main()
