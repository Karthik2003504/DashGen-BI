"""
Turns an uploaded CSV/XLSX file into:
  1) a short text summary (fed to the AI model as context), and
  2) a set of auto-generated chart specs the frontend renders with Chart.js.

This is intentionally simple pattern-matching (no ML) - it looks at column
dtypes to pick a handful of sensible default charts, which is what makes the
"automated" part of automated BI dashboard development actually automated.
"""

import warnings

import pandas as pd


def read_dataframe(filepath, ext):
    if ext == "csv":
        return pd.read_csv(filepath)
    if ext == "xlsx":
        return pd.read_excel(filepath)
    raise ValueError(f"Unsupported tabular format: .{ext}")


def _detect_date_columns(df, sample_size=20):
    """Columns that are already datetime64, or whose values mostly parse as dates.

    Deliberately avoids gating on `dtype == object`: modern pandas (3.x+) can
    represent text columns as a dedicated StringDtype rather than plain
    `object`, so we instead skip only numeric/boolean columns and try to
    parse everything else.
    """
    date_cols = []
    for col in df.columns:
        series = df[col]
        if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            continue
        if pd.api.types.is_datetime64_any_dtype(series):
            date_cols.append(col)
            continue
        sample = series.dropna().head(sample_size)
        if sample.empty:
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            parsed = pd.to_datetime(sample, errors="coerce")
        if parsed.notna().mean() > 0.8:
            date_cols.append(col)
    return date_cols


def build_text_summary(df, max_rows=5, max_chars=3500):
    """Compact text description of the dataframe, used as AI prompt context."""
    lines = [f"Rows: {len(df)} | Columns: {len(df.columns)}"]
    lines.append("Columns: " + ", ".join(f"{c} ({df[c].dtype})" for c in df.columns))

    numeric_cols = df.select_dtypes(include="number").columns.tolist()
    if numeric_cols:
        desc = df[numeric_cols].describe().round(2)
        lines.append("Numeric summary:\n" + desc.to_string())

    lines.append(f"Sample rows:\n{df.head(max_rows).to_string(index=False)}")
    text = "\n\n".join(lines)
    return text[:max_chars]


def build_auto_dashboard(df):
    """Return {summary: {...}, charts: [...]} describing an automatic dashboard."""
    if df.empty:
        return {
            "summary": {"rows": 0, "columns": int(len(df.columns))},
            "charts": [],
            "note": "The file has no data rows.",
        }

    numeric_cols = df.select_dtypes(include="number").columns.tolist()
    date_cols = _detect_date_columns(df)
    # Everything that's neither numeric nor a date is treated as categorical -
    # a complement-based check rather than an explicit dtype allowlist, so it
    # keeps working regardless of which string dtype pandas uses under the hood.
    cat_cols = [c for c in df.columns if c not in numeric_cols and c not in date_cols]

    summary = {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "numeric_columns": len(numeric_cols),
        "categorical_columns": len(cat_cols),
        "missing_values_pct": round(float(df.isna().mean().mean()) * 100, 2),
    }

    charts = []

    # 1) Trend line if we have a date column + a numeric column
    if date_cols and numeric_cols:
        dcol, ncol = date_cols[0], numeric_cols[0]
        tmp = df[[dcol, ncol]].copy()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            tmp[dcol] = pd.to_datetime(tmp[dcol], errors="coerce")
        tmp = tmp.dropna(subset=[dcol]).sort_values(dcol)
        if not tmp.empty:
            series = tmp.set_index(dcol)[ncol].resample("MS").sum().tail(24)
            if len(series) > 1:
                charts.append({
                    "type": "line",
                    "title": f"{ncol} over time",
                    "labels": [d.strftime("%b %Y") for d in series.index],
                    "data": [round(float(v), 2) for v in series.values],
                    "label": ncol,
                })

    # 2) Record count by top category
    if cat_cols:
        c = cat_cols[0]
        counts = df[c].astype(str).value_counts().nlargest(8)
        charts.append({
            "type": "bar",
            "title": f"Record count by {c}",
            "labels": counts.index.tolist(),
            "data": [int(v) for v in counts.values],
            "label": "Count",
        })

    # 3) Numeric total grouped by category
    if cat_cols and numeric_cols:
        c, n = cat_cols[0], numeric_cols[0]
        grouped = df.groupby(df[c].astype(str))[n].sum().nlargest(8)
        charts.append({
            "type": "bar",
            "title": f"Total {n} by {c}",
            "labels": grouped.index.tolist(),
            "data": [round(float(v), 2) for v in grouped.values],
            "label": n,
        })

    # 4) Distribution pie for a second categorical column (or the first, if only one)
    if cat_cols:
        c2 = cat_cols[1] if len(cat_cols) > 1 else cat_cols[0]
        counts = df[c2].astype(str).value_counts().nlargest(5)
        charts.append({
            "type": "pie",
            "title": f"{c2} distribution",
            "labels": counts.index.tolist(),
            "data": [int(v) for v in counts.values],
        })

    # 5) Fallback: histogram-style bucket chart of a numeric column if nothing else applied
    if numeric_cols and not charts:
        n = numeric_cols[0]
        series = df[n].dropna()
        if not series.empty:
            bins = pd.cut(series, bins=min(8, series.nunique()) or 1)
            counts = bins.value_counts().sort_index()
            charts.append({
                "type": "bar",
                "title": f"Distribution of {n}",
                "labels": [str(i) for i in counts.index],
                "data": [int(v) for v in counts.values],
                "label": n,
            })

    return {"summary": summary, "charts": charts[:4]}
