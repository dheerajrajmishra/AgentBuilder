"""Multi-table JSON analytics, chart specification, and Excel (.xlsx) export tools.

Backed by data/analytics_tables.json for now; swap _load_store() with SQL/DB
queries later without changing agent instructions or tool signatures.
"""

from __future__ import annotations

import html
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from shared.config import PROJECT_ROOT
from shared.sql_analytics import sql_list_tables, sql_query_tables, use_sqlserver

DEFAULT_ANALYTICS_PATH = PROJECT_ROOT / "data" / "analytics_tables.json"
DEFAULT_EXPORTS_DIR = PROJECT_ROOT / "data" / "exports"


def _analytics_path() -> Path:
    override = os.getenv("AGENTICBOT_ANALYTICS_PATH", "").strip()
    return Path(override) if override else DEFAULT_ANALYTICS_PATH


def _exports_dir() -> Path:
    override = os.getenv("AGENTICBOT_EXPORTS_DIR", "").strip()
    return Path(override) if override else DEFAULT_EXPORTS_DIR


def _load_store() -> dict[str, Any]:
    path = _analytics_path()
    if not path.exists():
        return {"relationships": [], "tables": {}}
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not isinstance(data.get("tables"), dict):
        raise ValueError(f"Invalid analytics store format in {path}")
    return data


def _parse_json_arg(raw: Any, default: Any) -> Any:
    if raw is None or raw == "":
        return default
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # Handle minor trailing bracket/comma artifacts occasionally emitted by LLMs
            obj, _ = json.JSONDecoder().raw_decode(text)
            return obj
    return default


def list_tables() -> dict[str, Any]:
    """List all available data tables, row counts, columns, and table relationships.

    Returns:
        Dictionary containing table schemas, row counts, sample rows, and foreign-key relationships.
    """
    if use_sqlserver():
        return sql_list_tables()
    store = _load_store()
    tables = store.get("tables", {})
    summary: list[dict[str, Any]] = []
    for name, rows in tables.items():
        cols = list(rows[0].keys()) if rows else []
        summary.append(
            {
                "table": name,
                "row_count": len(rows),
                "columns": cols,
                "sample_row": rows[0] if rows else None,
            }
        )
    return {
        "status": "success",
        "table_count": len(summary),
        "tables": summary,
        "relationships": store.get("relationships", []),
    }


def _find_join_keys(
    base_table: str,
    target_table: str,
    relationships: list[dict[str, str]],
    base_cols: set[str],
    target_cols: set[str],
) -> tuple[str, str] | None:
    for rel in relationships:
        left = str(rel.get("from", ""))
        right = str(rel.get("to", ""))
        if "." not in left or "." not in right:
            continue
        lt, lc = left.split(".", 1)
        rt, rc = right.split(".", 1)
        if lt == base_table and rt == target_table:
            return lc, rc
        if rt == base_table and lt == target_table:
            return rc, lc

    shared = base_cols & target_cols
    for col in sorted(shared):
        if col.endswith("_id"):
            return col, col
    return None


def _resolve_col(row: dict[str, Any], field: str) -> Any:
    if field in row:
        return row[field]
    if "." in field:
        short = field.split(".", 1)[1]
        if short in row:
            return row[short]
    return None


def _matches_filters(row: dict[str, Any], filters: dict[str, Any]) -> bool:
    for field, cond in filters.items():
        val = _resolve_col(row, field)
        if isinstance(cond, dict):
            for op, target in cond.items():
                if op == "contains":
                    if str(target).lower() not in str(val or "").lower():
                        return False
                elif op == "gt" and not (val is not None and float(val) > float(target)):
                    return False
                elif op == "gte" and not (val is not None and float(val) >= float(target)):
                    return False
                elif op == "lt" and not (val is not None and float(val) < float(target)):
                    return False
                elif op == "lte" and not (val is not None and float(val) <= float(target)):
                    return False
                elif op == "eq" and val != target:
                    return False
                elif op == "ne" and val == target:
                    return False
        elif isinstance(cond, list):
            if val not in cond:
                return False
        else:
            if isinstance(val, str) and isinstance(cond, str):
                if val.lower() != cond.lower():
                    return False
            elif val != cond:
                return False
    return True


def _aggregate_rows(
    rows: list[dict[str, Any]],
    group_fields: list[str],
    metrics: list[dict[str, str]],
) -> list[dict[str, Any]]:
    clean_group_fields = [
        f.split(".", 1)[1] if ("." in f and rows and f not in rows[0]) else f
        for f in group_fields
    ]
    buckets: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for row in rows:
        key = tuple(_resolve_col(row, f) for f in clean_group_fields)
        buckets.setdefault(key, []).append(row)

    aggregated: list[dict[str, Any]] = []
    for key, grp_rows in buckets.items():
        out: dict[str, Any] = {
            f: key[idx] for idx, f in enumerate(clean_group_fields)
        }
        if not metrics:
            out["row_count"] = len(grp_rows)
        for m in metrics:
            op = str(m.get("op", "sum")).lower()
            field = str(m.get("field", "")).strip()
            short_field = field.split(".", 1)[1] if "." in field else field
            alias = str(m.get("alias") or (f"{op}_{short_field}" if short_field else op))
            if op == "count":
                out[alias] = len(grp_rows) if not field else sum(
                    1 for r in grp_rows if _resolve_col(r, field) is not None
                )
                continue
            nums = []
            for r in grp_rows:
                raw_v = _resolve_col(r, field)
                if raw_v is not None and not isinstance(raw_v, bool):
                    nums.append(float(raw_v))
            if not nums:
                out[alias] = 0.0
            elif op == "sum":
                out[alias] = round(sum(nums), 2)
            elif op == "avg":
                out[alias] = round(sum(nums) / len(nums), 2)
            elif op == "min":
                out[alias] = round(min(nums), 2)
            elif op == "max":
                out[alias] = round(max(nums), 2)
            else:
                out[alias] = round(sum(nums), 2)
        aggregated.append(out)
    return aggregated


def query_tables(
    table: str,
    join_tables: str = "",
    filters_json: str = "",
    group_by: str = "",
    metrics_json: str = "",
    sort_by: str = "",
    descending: bool = True,
    limit: int = 50,
) -> dict[str, Any]:
    """Query, join, filter, and aggregate data across one or more JSON tables.

    Args:
        table: Primary table name (e.g., 'orders', 'customers', 'products', 'store_visits').
        join_tables: Optional comma-separated tables to left-join onto the primary table
            (e.g., 'customers,products').
        filters_json: Optional JSON object of field filters (e.g., '{"status": "completed"}').
        group_by: Optional comma-separated column names to group by (e.g., 'category' or 'city,month').
        metrics_json: Optional JSON list of aggregations when grouping, each with
            {"field": "...", "op": "sum|avg|count|min|max", "alias": "..."}.
        sort_by: Optional column or metric alias to sort results by.
        descending: Sort descending if True (default), ascending if False.
        limit: Maximum number of rows to return (1-200).

    Returns:
        Dictionary with matching/aggregated rows, row count, and column names.
    """
    if use_sqlserver():
        try:
            filters = _parse_json_arg(filters_json, {})
            metrics = _parse_json_arg(metrics_json, [])
        except json.JSONDecodeError as exc:
            return {"status": "error", "message": f"Invalid JSON filter/metrics argument: {exc}"}
        group_fields = [g.strip() for g in group_by.split(",") if g.strip()]
        return sql_query_tables(
            table=table,
            join_tables=join_tables,
            filters=filters if isinstance(filters, dict) else {},
            group_fields=group_fields,
            metrics=metrics if isinstance(metrics, list) else [],
            sort_by=sort_by,
            descending=descending,
            limit=limit,
        )

    store = _load_store()
    tables = store.get("tables", {})
    relationships = store.get("relationships", [])

    base_name = table.strip()
    if base_name not in tables:
        return {
            "status": "error",
            "message": f"Table '{base_name}' not found. Available: {', '.join(tables.keys())}",
        }

    rows = [dict(r) for r in tables[base_name]]
    joined_cols = set(rows[0].keys()) if rows else set()

    for j_name in [t.strip() for t in join_tables.split(",") if t.strip()]:
        if j_name == base_name:
            continue
        if j_name not in tables:
            return {
                "status": "error",
                "message": f"Join table '{j_name}' not found. Available: {', '.join(tables.keys())}",
            }
        target_rows = tables[j_name]
        target_cols = set(target_rows[0].keys()) if target_rows else set()
        keys = _find_join_keys(base_name, j_name, relationships, joined_cols, target_cols)
        if keys is None:
            # Try joining against any already-joined column
            for rel in relationships:
                lt, lc = str(rel.get("from", "")).split(".", 1) if "." in str(rel.get("from", "")) else ("", "")
                rt, rc = str(rel.get("to", "")).split(".", 1) if "." in str(rel.get("to", "")) else ("", "")
                if rt == j_name and lc in joined_cols:
                    keys = (lc, rc)
                    break
                if lt == j_name and rc in joined_cols:
                    keys = (rc, lc)
                    break
        if keys is None:
            return {
                "status": "error",
                "message": f"Could not determine join key between '{base_name}' and '{j_name}'.",
            }
        left_key, right_key = keys
        index = {r.get(right_key): r for r in target_rows}
        merged_rows: list[dict[str, Any]] = []
        for row in rows:
            match = index.get(row.get(left_key))
            new_row = dict(row)
            if match:
                for k, v in match.items():
                    if k not in new_row:
                        new_row[k] = v
            merged_rows.append(new_row)
        rows = merged_rows
        joined_cols |= target_cols

    try:
        filters = _parse_json_arg(filters_json, {})
        metrics = _parse_json_arg(metrics_json, [])
    except json.JSONDecodeError as exc:
        return {"status": "error", "message": f"Invalid JSON filter/metrics argument: {exc}"}

    if isinstance(filters, dict) and filters:
        rows = [r for r in rows if _matches_filters(r, filters)]

    group_fields = [g.strip() for g in group_by.split(",") if g.strip()]
    if group_fields:
        if not isinstance(metrics, list):
            metrics = []
        rows = _aggregate_rows(rows, group_fields, metrics)

    sort_field = sort_by.strip()
    if "." in sort_field and rows and sort_field not in rows[0]:
        sort_field = sort_field.split(".", 1)[1]
    if sort_field and rows and sort_field in rows[0]:
        rows.sort(
            key=lambda r: (r.get(sort_field) is None, r.get(sort_field)),
            reverse=descending,
        )

    capped = rows[: max(1, min(int(limit), 200))]
    columns = list(capped[0].keys()) if capped else []
    return {
        "status": "success",
        "table": base_name,
        "joined": [t.strip() for t in join_tables.split(",") if t.strip()],
        "total_rows": len(rows),
        "returned": len(capped),
        "columns": columns,
        "rows": capped,
    }


def _build_chart_dict(
    title: str,
    chart_type: str,
    labels: Any,
    series: Any = None,
    values: Any = None,
    x_label: str = "",
    y_label: str = "",
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and normalize a single chart spec for UI rendering."""
    ctype = str(chart_type or "bar").strip().lower()
    if ctype not in {"bar", "line", "pie"}:
        ctype = "bar"
    if not isinstance(labels, list) or not labels:
        return None, "labels must be a non-empty JSON list."

    # Accept shorthand `values: [..]` in addition to `series: [{"name": ..., "data": [...]}]`
    raw_series = series
    if (not isinstance(raw_series, list) or not raw_series) and isinstance(values, list) and values:
        raw_series = [{"name": title.strip() or "Value", "data": values}]

    if not isinstance(raw_series, list) or not raw_series:
        return None, "series must be a non-empty JSON list."

    cleaned_series: list[dict[str, Any]] = []
    for idx, s in enumerate(raw_series):
        if not isinstance(s, dict) or not isinstance(s.get("data"), list):
            return None, "Each series must be an object with a 'data' list."
        cleaned_series.append(
            {
                "name": str(s.get("name") or f"Series {idx + 1}"),
                "data": [float(v) if v is not None else 0.0 for v in s["data"]],
            }
        )

    return (
        {
            "chart_id": f"chart_{uuid.uuid4().hex[:8]}",
            "title": str(title or "").strip() or "Data Analysis Chart",
            "chart_type": ctype,
            "labels": [str(lbl) for lbl in labels],
            "series": cleaned_series,
            "x_label": str(x_label or "").strip(),
            "y_label": str(y_label or "").strip(),
        },
        None,
    )


def generate_chart_spec(
    title: str,
    chart_type: str,
    labels_json: str,
    series_json: str,
    x_label: str = "",
    y_label: str = "",
) -> dict[str, Any]:
    """Create an interactive chart specification (bar, line, or pie) for the UI.

    Args:
        title: Chart title displayed above the visualization.
        chart_type: One of 'bar', 'line', or 'pie'.
        labels_json: JSON array of category/axis labels, e.g. '["Hardware", "Software"]'.
        series_json: JSON array of data series objects, each with {"name": "...", "data": [10, 20]}.
        x_label: Optional X-axis label.
        y_label: Optional Y-axis label.

    Returns:
        Dictionary containing the validated chart specification for UI rendering.
    """
    raw_ctype = str(chart_type or "").strip().lower()
    if raw_ctype not in {"bar", "line", "pie"}:
        return {
            "status": "error",
            "message": f"Unsupported chart_type '{chart_type}'. Use 'bar', 'line', or 'pie'.",
        }
    try:
        labels = _parse_json_arg(labels_json, [])
        series = _parse_json_arg(series_json, [])
    except json.JSONDecodeError as exc:
        return {"status": "error", "message": f"Invalid JSON in labels/series: {exc}"}

    chart, err = _build_chart_dict(
        title=title,
        chart_type=raw_ctype,
        labels=labels,
        series=series,
        x_label=x_label,
        y_label=y_label,
    )
    if err or chart is None:
        return {"status": "error", "message": err or "Invalid chart specification."}
    return {"status": "success", "chart": chart}


def generate_multi_charts(charts_json: str) -> dict[str, Any]:
    """Create multiple interactive UI charts at once for multi-insight analyses.

    Args:
        charts_json: JSON array of chart objects. Each object supports:
            - title: Chart title string
            - chart_type: 'bar', 'line', or 'pie'
            - labels: list of category/axis labels
            - series: list of {"name": "...", "data": [...]} (or shorthand values: [...])
            - x_label / y_label: optional axis labels

    Returns:
        Dictionary with count and list of validated charts for parallel UI rendering.
    """
    try:
        items = _parse_json_arg(charts_json, [])
    except json.JSONDecodeError as exc:
        return {"status": "error", "message": f"Invalid charts_json argument: {exc}"}

    if not isinstance(items, list) or not items:
        return {"status": "error", "message": "charts_json must be a non-empty JSON array."}

    charts: list[dict[str, Any]] = []
    errors: list[str] = []
    for idx, item in enumerate(items[:10]):
        if not isinstance(item, dict):
            errors.append(f"Item {idx + 1}: expected an object.")
            continue
        chart, err = _build_chart_dict(
            title=str(item.get("title") or f"Chart {idx + 1}"),
            chart_type=str(item.get("chart_type") or "bar"),
            labels=item.get("labels"),
            series=item.get("series"),
            values=item.get("values"),
            x_label=str(item.get("x_label") or ""),
            y_label=str(item.get("y_label") or ""),
        )
        if err or chart is None:
            errors.append(f"Item {idx + 1}: {err}")
            continue
        charts.append(chart)

    if not charts:
        return {"status": "error", "message": "; ".join(errors) or "No valid charts found."}
    return {
        "status": "success",
        "count": len(charts),
        "charts": charts,
        **({"warnings": errors} if errors else {}),
    }


def export_to_excel(
    title: str,
    sheets_json: str,
    filename: str = "",
) -> dict[str, Any]:
    """Export one or more analysis tables into a formatted .xlsx Excel workbook.

    Args:
        title: Report title used for workbook metadata and default filename.
        sheets_json: JSON array of sheets, each with {"name": "SheetName", "rows": [{...}, ...]}.
        filename: Optional output filename ('.xlsx' is appended automatically if omitted).

    Returns:
        Dictionary with export_id, filename, download_url, sheet names, and total row count.
    """
    try:
        sheets = _parse_json_arg(sheets_json, [])
    except json.JSONDecodeError as exc:
        return {"status": "error", "message": f"Invalid sheets_json: {exc}"}

    if not isinstance(sheets, list) or not sheets:
        return {"status": "error", "message": "sheets_json must be a non-empty JSON list."}

    wb = Workbook()
    # Remove default sheet once we add real ones
    default_ws = wb.active

    header_fill = PatternFill(start_color="3B5BDB", end_color="3B5BDB", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    sheet_names: list[str] = []
    total_rows = 0

    for idx, sheet in enumerate(sheets):
        if not isinstance(sheet, dict):
            continue
        raw_name = re.sub(r"[\\/*?:\[\]]+", "_", str(sheet.get("name") or f"Sheet{idx + 1}")).strip()
        sheet_name = (raw_name or f"Sheet{idx + 1}")[:31]
        while sheet_name in sheet_names:
            sheet_name = f"{sheet_name[:27]}_{idx + 1}"
        sheet_names.append(sheet_name)

        ws = wb.create_sheet(title=sheet_name)
        rows = sheet.get("rows") or []
        if not isinstance(rows, list) or not rows:
            ws.append(["No rows in this sheet"])
            continue

        headers = list(rows[0].keys()) if isinstance(rows[0], dict) else ["Value"]
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for row in rows:
            if isinstance(row, dict):
                ws.append([row.get(h) for h in headers])
            else:
                ws.append([row])
            total_rows += 1

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"
        for col_idx, h in enumerate(headers, start=1):
            max_len = max(
                [len(str(h))]
                + [len(str(r.get(h, "") if isinstance(r, dict) else r)) for r in rows[:100]]
            )
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 42)

    if not sheet_names:
        return {"status": "error", "message": "No valid sheets found in sheets_json."}

    wb.remove(default_ws)

    clean_base = re.sub(r"[^a-zA-Z0-9_-]+", "_", (filename or title or "analysis_report").strip()).strip("_")
    if not clean_base:
        clean_base = "analysis_report"
    if clean_base.lower().endswith("_xlsx"):
        clean_base = clean_base[:-5]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    final_name = f"{clean_base[:40]}_{stamp}.xlsx"

    out_dir = _exports_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / final_name
    wb.save(out_path)

    return {
        "status": "success",
        "export": {
            "export_id": f"exp_{uuid.uuid4().hex[:8]}",
            "title": title.strip() or final_name,
            "filename": final_name,
            "download_url": f"/api/exports/{final_name}",
            "sheet_names": sheet_names,
            "total_rows": total_rows,
        },
    }


_DASHBOARD_THEMES: dict[str, tuple[str, str]] = {
    "midnight": ("linear-gradient(135deg,#2563eb,#7c3aed,#db2777)", "#4f8cff"),
    "emerald": ("linear-gradient(135deg,#059669,#0d9488,#2563eb)", "#34d399"),
    "sunset": ("linear-gradient(135deg,#ea580c,#db2777,#7c3aed)", "#fb923c"),
    "slate": ("linear-gradient(135deg,#334155,#1e40af,#0f766e)", "#38bdf8"),
}


def _build_kpi_cards_html(
    kpis: Any, valid_tables: int, total_rows: int, chart_count: int
) -> str:
    cards: list[str] = []
    if isinstance(kpis, list) and kpis:
        for item in kpis[:8]:
            if not isinstance(item, dict):
                continue
            lbl = html.escape(str(item.get("label") or "Metric"))
            val = html.escape(str(item.get("value") or "-"))
            delta = str(item.get("delta") or "").strip()
            tone = str(item.get("tone") or "accent").strip().lower()
            tone_cls = tone if tone in {"positive", "warn", "accent", "neutral"} else "accent"
            delta_html = (
                f'<div class="kpi-delta {tone_cls}">{html.escape(delta)}</div>' if delta else ""
            )
            cards.append(
                f'<div class="kpi"><div class="lbl">{lbl}</div>'
                f'<div class="val">{val}</div>{delta_html}</div>'
            )
    if not cards:
        cards = [
            f'<div class="kpi"><div class="lbl">Report Tables</div><div class="val">{valid_tables}</div></div>',
            f'<div class="kpi"><div class="lbl">Total Records</div><div class="val">{total_rows}</div></div>',
            f'<div class="kpi"><div class="lbl">Visual Charts</div><div class="val">{chart_count}</div></div>',
        ]
    return "".join(cards)


def _build_insights_html(insights: Any, summary_text: str) -> str:
    paragraphs = "".join(
        f"<p>{html.escape(line)}</p>"
        for line in (summary_text or "Generated from multi-table JSON analytics.").splitlines()
        if line.strip()
    )
    insight_cards: list[str] = []
    if isinstance(insights, list):
        for item in insights[:8]:
            if isinstance(item, dict):
                i_title = html.escape(str(item.get("title") or "Insight"))
                i_detail = html.escape(str(item.get("detail") or item.get("text") or ""))
                badge = str(item.get("badge") or "").strip()
                badge_html = f'<span class="pill">{html.escape(badge)}</span>' if badge else ""
                insight_cards.append(
                    f'<div class="insight-item"><div class="insight-head"><strong>{i_title}</strong>{badge_html}</div>'
                    f"<p>{i_detail}</p></div>"
                )
            elif str(item).strip():
                insight_cards.append(f'<div class="insight-item"><p>{html.escape(str(item))}</p></div>')
    grid_html = f'<div class="insights-grid">{"".join(insight_cards)}</div>' if insight_cards else ""
    return f'<section class="card"><h2>Executive Summary & Insights</h2>{paragraphs}{grid_html}</section>'


def export_to_html(
    title: str,
    summary_text: str,
    tables_json: str,
    charts_json: str = "",
    filename: str = "",
    subtitle: str = "",
    kpis_json: str = "",
    insights_json: str = "",
    theme: str = "midnight",
) -> dict[str, Any]:
    """Generate a rich, interactive self-contained HTML5 dashboard for live preview & download.

    Args:
        title: Dashboard title displayed at the top of the page.
        summary_text: Executive summary and key takeaways derived from the analyzed data.
        tables_json: JSON array of table objects, each with {"name": "...", "rows": [{...}, ...]}.
        charts_json: Optional JSON array of charts, each with
            {"title": "...", "chart_type": "bar|line|pie", "labels": [...], "series": [...] or "values": [...]}.
        filename: Optional output filename ('.html' is appended automatically if omitted).
        subtitle: Optional subtitle shown beneath the dashboard title.
        kpis_json: Optional JSON array of KPI cards: [{"label": "...", "value": "...", "delta": "..."}].
        insights_json: Optional JSON array of insight callouts: [{"title": "...", "detail": "...", "badge": "..."}].
        theme: Optional color accent theme ('midnight', 'emerald', 'sunset', or 'slate').

    Returns:
        Dictionary with export_id, title, filename, download_url, preview_url, and counts.
    """
    try:
        tables = _parse_json_arg(tables_json, [])
        charts_raw = _parse_json_arg(charts_json, []) if charts_json else []
        kpis = _parse_json_arg(kpis_json, []) if kpis_json else []
        insights = _parse_json_arg(insights_json, []) if insights_json else []
    except json.JSONDecodeError as exc:
        return {"status": "error", "message": f"Invalid JSON argument: {exc}"}

    if not isinstance(tables, list) or not tables:
        return {"status": "error", "message": "tables_json must be a non-empty JSON list."}

    table_sections: list[str] = []
    table_names: list[str] = []
    total_rows = 0
    valid_tables = 0
    auto_chart_specs: list[dict[str, Any]] = []

    for idx, tbl in enumerate(tables):
        if not isinstance(tbl, dict):
            continue
        valid_tables += 1
        t_name = str(tbl.get("name") or f"Table {idx + 1}")
        table_names.append(t_name)
        rows = tbl.get("rows") or []
        if not isinstance(rows, list) or not rows:
            table_sections.append(
                f'<section class="card table-card" data-table-idx="{idx}">'
                f'<h2>{html.escape(t_name)}</h2><p class="muted">No rows.</p></section>'
            )
            continue

        total_rows += len(rows)
        headers = list(rows[0].keys()) if isinstance(rows[0], dict) else ["Value"]
        th_html = "".join(
            f'<th data-col="{c_idx}" title="Click to sort">{html.escape(str(h))} <span class="sort-ind">↕</span></th>'
            for c_idx, h in enumerate(headers)
        )
        tr_list: list[str] = []
        for r in rows:
            if isinstance(r, dict):
                tds = "".join(f"<td>{html.escape(str(r.get(h, '')))}</td>" for h in headers)
            else:
                tds = f"<td>{html.escape(str(r))}</td>"
            tr_list.append(f"<tr>{tds}</tr>")

        table_sections.append(
            f'<section class="card table-card" data-table-idx="{idx}" data-table-name="{html.escape(t_name)}">'
            f'<div class="table-head">'
            f'<h2>{html.escape(t_name)} <span class="pill">{len(rows)} rows</span></h2>'
            f'<div class="table-tools">'
            f'<input type="search" class="tbl-search" placeholder="Search rows..." aria-label="Search {html.escape(t_name)}" />'
            f'<button type="button" class="btn btn-sm tbl-csv">⬇ CSV</button>'
            f"</div></div>"
            f'<div class="table-wrap"><table><thead><tr>{th_html}</tr></thead>'
            f'<tbody>{"".join(tr_list)}</tbody></table></div></section>'
        )

        # Auto-build a visual bar chart from the first table if caller omitted charts_json
        if not charts_raw and not auto_chart_specs and isinstance(rows[0], dict) and len(headers) >= 2:
            label_col = headers[0]
            num_col = next(
                (
                    h
                    for h in headers[1:]
                    if isinstance(rows[0].get(h), (int, float))
                    and not isinstance(rows[0].get(h), bool)
                ),
                None,
            )
            if num_col:
                c_spec, _ = _build_chart_dict(
                    title=f"{t_name} ({num_col})",
                    chart_type="bar",
                    labels=[str(r.get(label_col, "")) for r in rows[:12]],
                    values=[float(r.get(num_col, 0) or 0) for r in rows[:12]],
                )
                if c_spec:
                    auto_chart_specs.append(c_spec)

    normalized_charts: list[dict[str, Any]] = []
    if isinstance(charts_raw, list) and charts_raw:
        for idx, c in enumerate(charts_raw[:10]):
            if not isinstance(c, dict):
                continue
            c_spec, _ = _build_chart_dict(
                title=str(c.get("title") or f"Chart {idx + 1}"),
                chart_type=str(c.get("chart_type") or "bar"),
                labels=c.get("labels"),
                series=c.get("series"),
                values=c.get("values"),
                x_label=str(c.get("x_label") or ""),
                y_label=str(c.get("y_label") or ""),
            )
            if c_spec:
                normalized_charts.append(c_spec)
    elif auto_chart_specs:
        normalized_charts.extend(auto_chart_specs)

    chart_cards_html: list[str] = []
    for c_idx, ch in enumerate(normalized_charts):
        first_series = (ch.get("series") or [{}])[0].get("data") or []
        value_pills = "".join(
            f'<span class="val-chip">{html.escape(str(lbl))}: <strong>{float(val):,.2f}</strong></span>'
            for lbl, val in list(zip(ch["labels"], first_series))[:8]
        )
        ctype = ch.get("chart_type", "bar")
        chart_cards_html.append(
            f'<section class="card chart-panel">'
            f'<div class="chart-head"><h2>{html.escape(ch["title"])}</h2>'
            f'<div class="chart-btns" data-chart-idx="{c_idx}">'
            f'<button type="button" class="btn btn-sm {"active" if ctype == "bar" else ""}" data-ctype="bar">BAR</button>'
            f'<button type="button" class="btn btn-sm {"active" if ctype == "line" else ""}" data-ctype="line">LINE</button>'
            f'<button type="button" class="btn btn-sm {"active" if ctype == "pie" else ""}" data-ctype="pie">PIE</button>'
            f'<button type="button" class="btn btn-sm" data-action="png">⬇ PNG</button>'
            f"</div></div>"
            f'<canvas class="dash-canvas" data-chart-idx="{c_idx}" width="560" height="250"></canvas>'
            f'<div class="chart-tooltip" id="tip-{c_idx}" hidden></div>'
            f'<div class="val-chips">{value_pills}</div>'
            f"</section>"
        )

    clean_title = title.strip() or "Interactive Analytics Dashboard"
    clean_subtitle = subtitle.strip() or "Multi-table relational analysis & interactive visual explorer"
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    hero_grad, accent_hex = _DASHBOARD_THEMES.get(theme.strip().lower(), _DASHBOARD_THEMES["midnight"])
    kpis_html = _build_kpi_cards_html(kpis, valid_tables, total_rows, len(normalized_charts))
    insights_html = _build_insights_html(insights, summary_text)

    tabs_html = ""
    if len(table_names) > 1:
        tab_btns = ['<button type="button" class="tab-btn active" data-tab="all">All Tables</button>']
        for t_idx, t_nm in enumerate(table_names):
            tab_btns.append(
                f'<button type="button" class="tab-btn" data-tab="{t_idx}">{html.escape(t_nm)}</button>'
            )
        tabs_html = f'<nav class="tabs">{"".join(tab_btns)}</nav>'

    charts_grid_html = (
        f'<section class="charts-grid">{"".join(chart_cards_html)}</section>'
        if chart_cards_html
        else ""
    )
    safe_charts_json = json.dumps(normalized_charts).replace("</", "<\\/")

    doc_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(clean_title)}</title>
  <style>
    :root {{ --bg:#0b1020; --card:#131b2e; --card2:#0f1627; --border:#263452; --text:#e8eefc; --muted:#9fb0d0; --accent:{accent_hex}; }}
    body.light {{ --bg:#f4f7fb; --card:#ffffff; --card2:#eef2f9; --border:#d5dfee; --text:#101828; --muted:#475467; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; padding:24px 16px; background:var(--bg); color:var(--text); font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; line-height:1.5; transition:background .2s,color .2s; }}
    .wrap {{ max-width:1140px; margin:0 auto; display:flex; flex-direction:column; gap:16px; }}
    .hero {{ background:{hero_grad}; border-radius:16px; padding:22px 24px; color:#fff; display:flex; justify-content:space-between; gap:16px; align-items:flex-start; flex-wrap:wrap; }}
    .hero h1 {{ margin:0 0 4px; font-size:1.55rem; }}
    .hero .sub {{ margin:0 0 10px; opacity:0.92; font-size:0.92rem; }}
    .hero .meta {{ font-size:0.82rem; opacity:0.9; display:flex; gap:14px; flex-wrap:wrap; }}
    .hero-actions {{ display:flex; gap:8px; flex-wrap:wrap; }}
    .btn {{ border:1px solid var(--border); background:var(--card2); color:var(--text); border-radius:8px; padding:6px 11px; font-size:0.78rem; cursor:pointer; font-weight:600; }}
    .btn.active {{ background:var(--accent); border-color:var(--accent); color:#fff; }}
    .hero .btn {{ background:rgba(255,255,255,0.16); border-color:rgba(255,255,255,0.3); color:#fff; }}
    .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:12px; }}
    .kpi {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:14px 16px; }}
    .kpi .lbl {{ font-size:0.76rem; color:var(--muted); text-transform:uppercase; letter-spacing:0.04em; }}
    .kpi .val {{ font-size:1.42rem; font-weight:700; margin-top:4px; }}
    .kpi-delta {{ margin-top:4px; font-size:0.78rem; font-weight:600; color:var(--accent); }}
    .kpi-delta.positive {{ color:#34d399; }}
    .kpi-delta.warn {{ color:#fbbf24; }}
    .card {{ background:var(--card); border:1px solid var(--border); border-radius:14px; padding:16px 18px; position:relative; }}
    .card h2 {{ margin:0 0 10px; font-size:1.02rem; display:flex; align-items:center; gap:8px; flex-wrap:wrap; }}
    .pill {{ font-size:0.72rem; padding:2px 8px; border-radius:999px; background:var(--card2); border:1px solid var(--border); color:var(--accent); }}
    .insights-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(240px,1fr)); gap:10px; margin-top:12px; }}
    .insight-item {{ background:var(--card2); border:1px solid var(--border); border-radius:10px; padding:11px 13px; }}
    .insight-head {{ display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:4px; }}
    .insight-item p {{ margin:0; font-size:0.86rem; color:var(--muted); }}
    .charts-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(360px,1fr)); gap:14px; }}
    .chart-head, .table-head {{ display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:10px; }}
    .chart-head h2, .table-head h2 {{ margin:0; }}
    .chart-btns, .table-tools, .tabs {{ display:flex; gap:6px; align-items:center; flex-wrap:wrap; }}
    .dash-canvas {{ width:100%; height:auto; border-radius:10px; background:var(--card2); border:1px solid var(--border); }}
    .chart-tooltip {{ position:absolute; pointer-events:none; background:#090d16; color:#fff; border:1px solid var(--accent); padding:4px 8px; border-radius:6px; font-size:0.76rem; z-index:20; }}
    .val-chips {{ display:flex; flex-wrap:wrap; gap:6px; margin-top:10px; }}
    .val-chip {{ font-size:0.76rem; background:var(--card2); border:1px solid var(--border); border-radius:999px; padding:3px 9px; }}
    .tab-btn {{ border:1px solid var(--border); background:var(--card); color:var(--text); border-radius:999px; padding:6px 13px; font-size:0.8rem; cursor:pointer; font-weight:600; }}
    .tab-btn.active {{ background:var(--accent); border-color:var(--accent); color:#fff; }}
    .tbl-search {{ background:var(--card2); border:1px solid var(--border); color:var(--text); border-radius:8px; padding:5px 10px; font-size:0.8rem; }}
    .table-wrap {{ overflow-x:auto; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.86rem; }}
    th {{ text-align:left; padding:9px 11px; background:var(--card2); color:var(--accent); border-bottom:2px solid var(--border); cursor:pointer; user-select:none; white-space:nowrap; }}
    .sort-ind {{ opacity:0.55; font-size:0.72rem; }}
    td {{ padding:8px 11px; border-bottom:1px solid var(--border); }}
    tr:nth-child(even) td {{ background:rgba(128,128,128,0.04); }}
    @media print {{ .hero-actions, .chart-btns, .table-tools, .tabs {{ display:none !important; }} body {{ background:#fff; color:#111; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <div>
        <h1>{html.escape(clean_title)}</h1>
        <p class="sub">{html.escape(clean_subtitle)}</p>
        <div class="meta">
          <span>Generated: {generated_at}</span>
          <span>Tables: {valid_tables}</span>
          <span>Rows: {total_rows}</span>
          <span>Charts: {len(normalized_charts)}</span>
        </div>
      </div>
      <div class="hero-actions">
        <button type="button" class="btn" id="themeBtn">☀ Light / Dark</button>
        <button type="button" class="btn" onclick="window.print()">🖨 Print / PDF</button>
      </div>
    </header>
    <section class="kpis">{kpis_html}</section>
    {insights_html}
    {charts_grid_html}
    {tabs_html}
    {"".join(table_sections)}
  </div>
  <script id="dashboard-data" type="application/json">{safe_charts_json}</script>
  <script>
  (function() {{
    const palette = ["#4f8cff", "#34d399", "#fbbf24", "#f472b6", "#a78bfa", "#38bdf8", "#fb7185"];
    const charts = JSON.parse(document.getElementById("dashboard-data").textContent || "[]");
    const activeTypes = charts.map(c => c.chart_type || "bar");
    const hitBoxes = charts.map(() => []);

    function drawChart(idx) {{
      const spec = charts[idx];
      const canvas = document.querySelector(`canvas.dash-canvas[data-chart-idx="${{idx}}"]`);
      if (!spec || !canvas) return;
      const ctx = canvas.getContext("2d");
      const W = canvas.width, H = canvas.height;
      const isLight = document.body.classList.contains("light");
      ctx.clearRect(0, 0, W, H);
      hitBoxes[idx] = [];

      const labels = spec.labels || [];
      const series = spec.series || [];
      const type = activeTypes[idx] || "bar";
      const allVals = series.flatMap(s => (s.data || []).map(Number));
      const maxVal = Math.max(1, ...allVals);
      const txtCol = isLight ? "#334155" : "#cbd5e1";
      const gridCol = isLight ? "rgba(15,23,42,0.1)" : "rgba(255,255,255,0.08)";

      if (type === "pie") {{
        const data = (series[0]?.data || []).map(v => Math.max(0, Number(v) || 0));
        const total = data.reduce((a, b) => a + b, 0) || 1;
        const cx = W * 0.36, cy = H * 0.52, r = Math.min(W, H) * 0.34;
        let angle = -Math.PI / 2;
        data.forEach((v, i) => {{
          const slice = (v / total) * Math.PI * 2;
          ctx.beginPath();
          ctx.moveTo(cx, cy);
          ctx.arc(cx, cy, r, angle, angle + slice);
          ctx.closePath();
          ctx.fillStyle = palette[i % palette.length];
          ctx.fill();
          const mid = angle + slice / 2;
          hitBoxes[idx].push({{ x: cx + Math.cos(mid) * r * 0.6, y: cy + Math.sin(mid) * r * 0.6, r: 26, label: labels[i], val: v }});
          angle += slice;
        }});
        labels.slice(0, 8).forEach((lbl, i) => {{
          const ly = 36 + i * 24;
          ctx.fillStyle = palette[i % palette.length];
          ctx.fillRect(W * 0.68, ly - 10, 11, 11);
          ctx.fillStyle = txtCol;
          ctx.font = "12px system-ui, sans-serif";
          ctx.fillText(`${{String(lbl).slice(0, 14)}} (${{((data[i] || 0) / total * 100).toFixed(0)}}%)`, W * 0.68 + 16, ly);
        }});
        return;
      }}

      const padL = 58, padR = 18, padT = 26, padB = 38;
      const plotW = W - padL - padR, plotH = H - padT - padB;
      ctx.strokeStyle = gridCol;
      ctx.font = "11px system-ui, sans-serif";
      for (let g = 0; g <= 4; g++) {{
        const y = padT + (plotH * g) / 4;
        ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
        ctx.fillStyle = txtCol; ctx.textAlign = "right";
        ctx.fillText(Math.round(maxVal * (1 - g / 4)).toLocaleString(), padL - 6, y + 4);
      }}
      const n = Math.max(1, labels.length);
      const groupW = plotW / n;

      if (type === "line") {{
        series.forEach((s, sIdx) => {{
          const col = palette[sIdx % palette.length];
          ctx.strokeStyle = col; ctx.lineWidth = 2.5; ctx.beginPath();
          labels.forEach((lbl, i) => {{
            const v = Number((s.data || [])[i]) || 0;
            const x = padL + groupW * (i + 0.5);
            const y = padT + plotH - (v / maxVal) * plotH;
            if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
            hitBoxes[idx].push({{ x, y, r: 16, label: `${{lbl}} (${{s.name}})`, val: v }});
          }});
          ctx.stroke();
          labels.forEach((_, i) => {{
            const v = Number((s.data || [])[i]) || 0;
            const x = padL + groupW * (i + 0.5);
            const y = padT + plotH - (v / maxVal) * plotH;
            ctx.fillStyle = col; ctx.beginPath(); ctx.arc(x, y, 4, 0, Math.PI * 2); ctx.fill();
          }});
        }});
      }} else {{
        const bwGroup = Math.min(groupW * 0.72, 82);
        const bw = bwGroup / Math.max(1, series.length);
        series.forEach((s, sIdx) => {{
          const col = palette[sIdx % palette.length];
          labels.forEach((lbl, i) => {{
            const v = Math.max(0, Number((s.data || [])[i]) || 0);
            const bh = (v / maxVal) * plotH;
            const x = padL + groupW * (i + 0.5) - bwGroup / 2 + sIdx * bw;
            const y = padT + plotH - bh;
            ctx.fillStyle = col;
            ctx.fillRect(x + 1, y, Math.max(4, bw - 2), bh);
            hitBoxes[idx].push({{ x: x + bw / 2, y: y + bh / 2, r: Math.max(16, bw / 2), label: `${{lbl}} (${{s.name}})`, val: v }});
          }});
        }});
      }}
      ctx.fillStyle = txtCol; ctx.textAlign = "center";
      labels.forEach((lbl, i) => ctx.fillText(String(lbl).slice(0, 12), padL + groupW * (i + 0.5), H - 14));
    }}

    charts.forEach((_, idx) => {{
      drawChart(idx);
      const canvas = document.querySelector(`canvas.dash-canvas[data-chart-idx="${{idx}}"]`);
      const tip = document.getElementById(`tip-${{idx}}`);
      canvas?.addEventListener("mousemove", e => {{
        const rect = canvas.getBoundingClientRect();
        const sx = (e.clientX - rect.left) * (canvas.width / rect.width);
        const sy = (e.clientY - rect.top) * (canvas.height / rect.height);
        const hit = (hitBoxes[idx] || []).find(b => Math.hypot(sx - b.x, sy - b.y) <= b.r + 12);
        if (hit && tip) {{
          tip.hidden = false;
          tip.textContent = `${{hit.label}}: ${{Number(hit.val).toLocaleString()}}`;
          tip.style.left = `${{e.offsetX + 12}}px`;
          tip.style.top = `${{e.offsetY + 24}}px`;
        }} else if (tip) {{ tip.hidden = true; }}
      }});
      canvas?.addEventListener("mouseleave", () => {{ if (tip) tip.hidden = true; }});
      document.querySelectorAll(`.chart-btns[data-chart-idx="${{idx}}"] button`).forEach(btn => {{
        btn.addEventListener("click", () => {{
          if (btn.dataset.action === "png" && canvas) {{
            const a = document.createElement("a");
            a.href = canvas.toDataURL("image/png");
            a.download = `${{(charts[idx].title || "chart").replace(/\\W+/g, "_")}}.png`;
            a.click();
            return;
          }}
          if (btn.dataset.ctype) {{
            activeTypes[idx] = btn.dataset.ctype;
            btn.parentElement.querySelectorAll("[data-ctype]").forEach(b => b.classList.toggle("active", b === btn));
            drawChart(idx);
          }}
        }});
      }});
    }});

    document.getElementById("themeBtn")?.addEventListener("click", () => {{
      document.body.classList.toggle("light");
      charts.forEach((_, idx) => drawChart(idx));
    }});

    document.querySelectorAll(".tab-btn").forEach(btn => {{
      btn.addEventListener("click", () => {{
        const target = btn.dataset.tab;
        document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b === btn));
        document.querySelectorAll(".table-card").forEach(card => {{
          card.style.display = (target === "all" || card.dataset.tableIdx === target) ? "block" : "none";
        }});
      }});
    }});

    document.querySelectorAll(".table-card").forEach(card => {{
      const tbody = card.querySelector("tbody");
      const search = card.querySelector(".tbl-search");
      search?.addEventListener("input", () => {{
        const q = search.value.trim().toLowerCase();
        tbody?.querySelectorAll("tr").forEach(tr => {{
          tr.style.display = !q || tr.textContent.toLowerCase().includes(q) ? "" : "none";
        }});
      }});
      card.querySelectorAll("th[data-col]").forEach(th => {{
        let asc = true;
        th.addEventListener("click", () => {{
          const col = Number(th.dataset.col);
          const rows = Array.from(tbody?.querySelectorAll("tr") || []);
          rows.sort((a, b) => {{
            const av = a.children[col]?.textContent.trim() || "";
            const bv = b.children[col]?.textContent.trim() || "";
            const an = Number(av.replace(/,/g, "")), bn = Number(bv.replace(/,/g, ""));
            const cmp = (!Number.isNaN(an) && !Number.isNaN(bn) && av !== "" && bv !== "")
              ? an - bn : av.localeCompare(bv);
            return asc ? cmp : -cmp;
          }});
          asc = !asc;
          rows.forEach(r => tbody.appendChild(r));
        }});
      }});
      card.querySelector(".tbl-csv")?.addEventListener("click", () => {{
        const lines = Array.from(card.querySelectorAll("tr"))
          .filter(tr => tr.style.display !== "none")
          .map(tr => Array.from(tr.children).map(td => `"${{td.textContent.replace(/"/g, '""')}}"`).join(","));
        const blob = new Blob([lines.join("\\n")], {{ type: "text/csv;charset=utf-8" }});
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `${{(card.dataset.tableName || "table").replace(/\\W+/g, "_")}}.csv`;
        a.click();
      }});
    }});
  }})();
  </script>
</body>
</html>
"""

    final_name = _write_html_export(doc_html, clean_title, filename)

    return {
        "status": "success",
        "html_export": {
            "export_id": f"html_{uuid.uuid4().hex[:8]}",
            "title": clean_title,
            "filename": final_name,
            "download_url": f"/api/exports/{final_name}",
            "preview_url": f"/api/exports/{final_name}?inline=true",
            "mode": "interactive_dashboard",
            "table_count": valid_tables,
            "total_rows": total_rows,
            "chart_count": len(normalized_charts),
            "size_kb": round(len(doc_html.encode("utf-8")) / 1024.0, 1),
        },
    }


def _write_html_export(doc_html: str, title: str, filename: str = "") -> str:
    """Persist an HTML string under exports directory and return its safe filename."""
    clean_base = re.sub(r"[^a-zA-Z0-9_-]+", "_", (filename or title).strip()).strip("_") or "analytics_report"
    if clean_base.lower().endswith("_html"):
        clean_base = clean_base[:-5]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    final_name = f"{clean_base[:40]}_{stamp}.html"

    out_dir = _exports_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / final_name).write_text(doc_html, encoding="utf-8")
    return final_name


def save_html_dashboard(
    html_content: str,
    title: str = "Interactive Analytics Dashboard",
    filename: str = "",
) -> dict[str, Any]:
    """Save a complete custom HTML5/CSS/JS interactive dashboard for live preview & download.

    Use this tool when designing a bespoke, full-featured dashboard (KPI cards, tabs,
    interactive filters, canvas/SVG charts, sortable/searchable tables, theme toggles)
    tailored dynamically to the analyzed data rather than a fixed table template.

    Args:
        html_content: Complete self-contained HTML5 document (or body fragment) with inline CSS and JS.
        title: Human-readable dashboard title for the UI card.
        filename: Optional base filename ('.html' and timestamp are added automatically).

    Returns:
        Dictionary with export_id, title, filename, download_url, preview_url, and size_kb.
    """
    raw = str(html_content or "").strip()
    if not raw:
        return {"status": "error", "message": "html_content cannot be empty."}

    # Strip accidental markdown code fences emitted by LLMs
    fence_match = re.match(r"^```(?:html)?\s*\n([\s\S]*?)\n```$", raw, flags=re.IGNORECASE)
    if fence_match:
        raw = fence_match.group(1).strip()

    clean_title = str(title or "").strip() or "Interactive Analytics Dashboard"
    if "<html" not in raw.lower():
        raw = (
            "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n"
            '  <meta charset="UTF-8" />\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
            f"  <title>{html.escape(clean_title)}</title>\n"
            "</head>\n<body>\n"
            f"{raw}\n"
            "</body>\n</html>\n"
        )

    final_name = _write_html_export(raw, clean_title, filename)
    return {
        "status": "success",
        "html_export": {
            "export_id": f"html_{uuid.uuid4().hex[:8]}",
            "title": clean_title,
            "filename": final_name,
            "download_url": f"/api/exports/{final_name}",
            "preview_url": f"/api/exports/{final_name}?inline=true",
            "mode": "custom_dashboard",
            "size_kb": round(len(raw.encode("utf-8")) / 1024.0, 1),
        },
    }


ANALYTICS_TOOLS = [
    list_tables,
    query_tables,
    generate_chart_spec,
    generate_multi_charts,
    export_to_excel,
    export_to_html,
    save_html_dashboard,
]
