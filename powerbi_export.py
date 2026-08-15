"""
Builds a Power BI-ready Excel workbook (.xlsx) from an auto-generated
dashboard's summary + chart data (the same structure rendered in the chat UI).

Why .xlsx and not .pbix:
Power BI's native .pbix format is a closed, undocumented binary container -
its compiled data model uses Microsoft's proprietary VertiPaq/xVelocity
columnar store, which no open-source or third-party tool (including this
app) can legitimately write. There is no way to generate a real .pbix
without Power BI Desktop itself. What *is* fully open and Power BI-ready is
a well-structured Excel workbook: every data range below is written as a
real Excel Table (not just a formatted range), which is exactly what
Power BI's "Get Data -> Excel Workbook" recognizes and imports cleanly in
one click, with column types and headers already correct. Each sheet also
gets a native Excel chart so the file is a complete, readable report on its
own even before anyone opens Power BI at all.
"""

import re
from io import BytesIO

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

# Brand palette (matches the app's dark blue -> pink theme)
BRAND_BLUE = "4C7DFF"
BRAND_PINK = "FF3D9A"
INK_DARK = "14152A"
HEADER_FONT_COLOR = "FFFFFF"

FONT_NAME = "Calibri"


def _safe_sheet_name(name, used_names, max_len=31):
    """Excel sheet names: <=31 chars, no []:*?/\\, and must be unique."""
    cleaned = re.sub(r'[\[\]:*?/\\]', "", name or "Chart").strip() or "Chart"
    base = cleaned[:max_len]
    candidate = base
    n = 2
    while candidate.lower() in used_names:
        suffix = f" ({n})"
        candidate = base[: max_len - len(suffix)] + suffix
        n += 1
    used_names.add(candidate.lower())
    return candidate


def _style_header_row(ws, row_idx, num_cols, fill_hex):
    fill = PatternFill(start_color=fill_hex, end_color=fill_hex, fill_type="solid")
    for col in range(1, num_cols + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.font = Font(name=FONT_NAME, bold=True, color=HEADER_FONT_COLOR)
        cell.fill = fill
        cell.alignment = Alignment(horizontal="left", vertical="center")


def _autosize_columns(ws, min_width=10, max_width=48):
    widths = {}
    for row in ws.iter_rows():
        for cell in row:
            if cell.value is None:
                continue
            col = cell.column_letter
            length = len(str(cell.value))
            widths[col] = max(widths.get(col, 0), length)
    for col, width in widths.items():
        ws.column_dimensions[col].width = max(min_width, min(width + 4, max_width))


def _add_table(ws, top_left_row, headers, rows, table_name, style="TableStyleMedium9"):
    """Write headers+rows starting at (top_left_row, col 1) and wrap them in a
    real Excel Table object so Power BI's Excel connector treats this as a
    clean, typed data range rather than a freeform block of cells."""
    ws.cell(row=top_left_row, column=1)
    for c_idx, header in enumerate(headers, start=1):
        ws.cell(row=top_left_row, column=c_idx, value=header)
    for r_offset, row_values in enumerate(rows, start=1):
        for c_idx, value in enumerate(row_values, start=1):
            ws.cell(row=top_left_row + r_offset, column=c_idx, value=value)

    _style_header_row(ws, top_left_row, len(headers), BRAND_BLUE)

    last_row = top_left_row + len(rows)
    last_col_letter = get_column_letter(len(headers))
    first_col_letter = get_column_letter(1)
    ref = f"{first_col_letter}{top_left_row}:{last_col_letter}{last_row}"

    table = Table(displayName=table_name, ref=ref)
    table.tableStyleInfo = TableStyleInfo(
        name=style, showRowStripes=True, showFirstColumn=False,
        showLastColumn=False, showColumnStripes=False,
    )
    ws.add_table(table)
    return last_row


def _add_native_chart(ws, chart_type, title, cat_ref, data_ref, anchor_cell, y_title=None):
    if chart_type == "pie":
        chart = PieChart()
    elif chart_type == "line":
        chart = LineChart()
    else:
        chart = BarChart()
        chart.type = "col"
        chart.style = 10

    chart.title = title
    chart.height = 8
    chart.width = 16
    if hasattr(chart, "y_axis") and y_title:
        chart.y_axis.title = y_title

    chart.add_data(data_ref, titles_from_data=True)
    chart.set_categories(cat_ref)
    ws.add_chart(chart, anchor_cell)


def build_powerbi_workbook(dashboard, report_title="DashGen BI - Auto-Generated Report"):
    """dashboard: the same dict rendered in the chat UI, i.e.
       {"summary": {...}, "charts": [{"type","title","labels","data","label"}, ...]}
    Returns a BytesIO buffer positioned at 0, ready for send_file().
    """
    wb = Workbook()
    used_names = set()

    # ---- Summary sheet ----
    ws_summary = wb.active
    ws_summary.title = _safe_sheet_name("Summary", used_names)
    ws_summary["A1"] = report_title
    ws_summary["A1"].font = Font(name=FONT_NAME, bold=True, size=14, color=INK_DARK)
    ws_summary["A2"] = "Auto-generated by DashGen BI - open with Power BI Desktop via Get Data > Excel Workbook"
    ws_summary["A2"].font = Font(name=FONT_NAME, italic=True, size=9, color="666666")

    summary = (dashboard or {}).get("summary") or {}
    metric_rows = [
        ("Rows", summary.get("rows", "-")),
        ("Columns", summary.get("columns", "-")),
        ("Numeric columns", summary.get("numeric_columns", "-")),
        ("Categorical columns", summary.get("categorical_columns", "-")),
        ("Missing values (%)", summary.get("missing_values_pct", 0)),
    ]
    _add_table(ws_summary, top_left_row=4, headers=["Metric", "Value"], rows=metric_rows, table_name="tbl_Summary")
    _autosize_columns(ws_summary)

    # ---- One sheet per chart ----
    charts = (dashboard or {}).get("charts") or []
    for idx, chart in enumerate(charts, start=1):
        title = chart.get("title") or f"Chart {idx}"
        sheet_name = _safe_sheet_name(title, used_names)
        ws = wb.create_sheet(sheet_name)

        labels = chart.get("labels") or []
        data = chart.get("data") or []
        value_header = chart.get("label") or "Value"

        rows = list(zip(labels, data))
        table_name = f"tbl_Chart{idx}"
        last_row = _add_table(ws, top_left_row=1, headers=["Category", value_header], rows=rows, table_name=table_name)
        _autosize_columns(ws)

        if rows:
            cat_ref = Reference(ws, min_col=1, min_row=2, max_row=last_row)
            data_ref = Reference(ws, min_col=2, min_row=1, max_row=last_row)
            anchor_col = get_column_letter(4)
            _add_native_chart(
                ws, chart.get("type", "bar"), title, cat_ref, data_ref,
                anchor_cell=f"{anchor_col}2", y_title=value_header,
            )

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
