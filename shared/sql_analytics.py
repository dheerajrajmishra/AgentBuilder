"""SQL Server backend for multi-table analytics (schema inspection + SQL pushdown queries)."""

from __future__ import annotations

import os
import threading
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pyodbc

from shared.config import load_project_env

_CACHE_LOCK = threading.Lock()
_SCHEMA_CACHE: dict[tuple[str, str], tuple[float, Any]] = {}
_LIST_TABLES_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}


def _schema_cache_ttl() -> float:
    raw = os.getenv("AGENTICBOT_SCHEMA_CACHE_TTL", "300").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 300.0


def _cache_key() -> tuple[str, str]:
    load_project_env()
    return (
        os.getenv("SQLSERVER_SERVER", r".\SQLEXPRESS").strip().lower(),
        os.getenv("SQLSERVER_DATABASE", "AgenticAnalyticsDB").strip().lower(),
    )


def clear_schema_cache() -> None:
    """Clear cached SQL Server schema and table metadata."""
    with _CACHE_LOCK:
        _SCHEMA_CACHE.clear()
        _LIST_TABLES_CACHE.clear()


def use_sqlserver() -> bool:
    """Return True when analytics tools should query SQL Server instead of JSON."""
    load_project_env()
    if os.getenv("AGENTICBOT_ANALYTICS_PATH", "").strip():
        return False
    backend = os.getenv("AGENTICBOT_DB_BACKEND", "").strip().lower()
    if backend == "json":
        return False
    if backend == "sqlserver":
        return True
    return bool(os.getenv("SQLSERVER_DATABASE", "").strip())


def _connection_string() -> str:
    load_project_env()
    driver = os.getenv("SQLSERVER_DRIVER", "ODBC Driver 18 for SQL Server").strip()
    server = os.getenv("SQLSERVER_SERVER", r".\SQLEXPRESS").strip()
    database = os.getenv("SQLSERVER_DATABASE", "AgenticAnalyticsDB").strip()
    trusted = os.getenv("SQLSERVER_TRUSTED_CONNECTION", "yes").strip().lower()
    if trusted in {"yes", "true", "1"}:
        return (
            f"DRIVER={{{driver}}};"
            f"SERVER={server};"
            f"DATABASE={database};"
            "Trusted_Connection=yes;"
            "TrustServerCertificate=yes;"
        )
    user = os.getenv("SQLSERVER_USER", "").strip()
    password = os.getenv("SQLSERVER_PASSWORD", "").strip()
    return (
        f"DRIVER={{{driver}}};"
        f"SERVER={server};"
        f"DATABASE={database};"
        f"UID={user};PWD={password};"
        "TrustServerCertificate=yes;"
    )


def _json_safe(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _load_sql_schema(
    conn: pyodbc.Connection,
) -> tuple[dict[str, list[str]], list[dict[str, str]], dict[str, int]]:
    cur = conn.cursor()
    tables: dict[str, list[str]] = {}
    for row in cur.execute(
        """
        SELECT t.TABLE_NAME, c.COLUMN_NAME
        FROM INFORMATION_SCHEMA.TABLES t
        JOIN INFORMATION_SCHEMA.COLUMNS c
          ON t.TABLE_SCHEMA = c.TABLE_SCHEMA AND t.TABLE_NAME = c.TABLE_NAME
        WHERE t.TABLE_TYPE = 'BASE TABLE' AND t.TABLE_SCHEMA = 'dbo'
        ORDER BY t.TABLE_NAME, c.ORDINAL_POSITION
        """
    ).fetchall():
        tables.setdefault(str(row[0]), []).append(str(row[1]))

    relationships: list[dict[str, str]] = []
    for row in cur.execute(
        """
        SELECT
            pt.name AS from_table,
            pc.name AS from_col,
            rt.name AS to_table,
            rc.name AS to_col
        FROM sys.foreign_key_columns fkc
        JOIN sys.tables pt ON fkc.parent_object_id = pt.object_id
        JOIN sys.columns pc ON fkc.parent_object_id = pc.object_id AND fkc.parent_column_id = pc.column_id
        JOIN sys.tables rt ON fkc.referenced_object_id = rt.object_id
        JOIN sys.columns rc ON fkc.referenced_object_id = rc.object_id AND fkc.referenced_column_id = rc.column_id
        ORDER BY pt.name, pc.name
        """
    ).fetchall():
        relationships.append({"from": f"{row[0]}.{row[1]}", "to": f"{row[2]}.{row[3]}"})

    row_counts: dict[str, int] = {}
    for row in cur.execute(
        """
        SELECT t.name, SUM(p.row_count)
        FROM sys.tables t
        JOIN sys.dm_db_partition_stats p ON t.object_id = p.object_id
        WHERE p.index_id IN (0, 1) AND SCHEMA_NAME(t.schema_id) = 'dbo'
        GROUP BY t.name
        """
    ).fetchall():
        row_counts[str(row[0])] = int(row[1] or 0)

    return tables, relationships, row_counts


def _get_cached_sql_schema(
    conn: pyodbc.Connection,
) -> tuple[dict[str, list[str]], list[dict[str, str]], dict[str, int]]:
    ttl = _schema_cache_ttl()
    key = _cache_key()
    now = time.monotonic()
    if ttl > 0:
        with _CACHE_LOCK:
            entry = _SCHEMA_CACHE.get(key)
            if entry is not None and (now - entry[0]) < ttl:
                return entry[1]
    schema = _load_sql_schema(conn)
    if ttl > 0:
        with _CACHE_LOCK:
            _SCHEMA_CACHE[key] = (now, schema)
    return schema


def sql_list_tables() -> dict[str, Any]:
    """Inspect SQL Server table schemas, row counts, sample rows, and foreign keys (cached)."""
    ttl = _schema_cache_ttl()
    key = _cache_key()
    now = time.monotonic()
    if ttl > 0:
        with _CACHE_LOCK:
            entry = _LIST_TABLES_CACHE.get(key)
            if entry is not None and (now - entry[0]) < ttl:
                return {**entry[1], "cached": True}

    with pyodbc.connect(_connection_string(), timeout=10) as conn:
        tables, relationships, row_counts = _get_cached_sql_schema(conn)
        cur = conn.cursor()
        summary: list[dict[str, Any]] = []
        for name, cols in tables.items():
            sample_row: dict[str, Any] | None = None
            row = cur.execute(f"SELECT TOP 1 * FROM dbo.[{name}]").fetchone()
            if row is not None:
                sample_row = {
                    cols[idx]: _json_safe(row[idx]) for idx in range(len(cols))
                }
            summary.append(
                {
                    "table": name,
                    "row_count": row_counts.get(name, 0),
                    "columns": cols,
                    "sample_row": sample_row,
                }
            )
    payload = {
        "status": "success",
        "source": "sqlserver",
        "database": os.getenv("SQLSERVER_DATABASE", "AgenticAnalyticsDB").strip(),
        "table_count": len(summary),
        "tables": summary,
        "relationships": relationships,
        "cached": False,
    }
    if ttl > 0:
        with _CACHE_LOCK:
            _LIST_TABLES_CACHE[key] = (now, payload)
    return payload


def _find_join(
    active_tables: list[tuple[str, str, set[str]]],
    target: str,
    target_cols: set[str],
    relationships: list[dict[str, str]],
) -> tuple[str, str, str] | None:
    """Find (left_alias, left_col, right_col) to join target onto an already-active table."""
    for alias, tname, cols in active_tables:
        for rel in relationships:
            lt, lc = rel["from"].split(".", 1)
            rt, rc = rel["to"].split(".", 1)
            if lt == tname and rt == target and lc in cols and rc in target_cols:
                return alias, lc, rc
            if rt == tname and lt == target and rc in cols and lc in target_cols:
                return alias, rc, lc
    for alias, _tname, cols in active_tables:
        for col in sorted(cols & target_cols):
            if col.endswith("_id"):
                return alias, col, col
    return None


def _resolve_sql_expr(
    field: str,
    col_map: dict[str, tuple[str, str]],
    qualified_map: dict[str, tuple[str, str]],
) -> tuple[str, str] | None:
    """Resolve a field name (or table.field / month helper) to (sql_expr, output_alias)."""
    clean = field.strip()
    if clean in qualified_map:
        alias, col = qualified_map[clean]
        return f"{alias}.[{col}]", col
    if clean in col_map:
        alias, col = col_map[clean]
        return f"{alias}.[{col}]", col
    if "." in clean:
        short = clean.split(".", 1)[1]
        if short in col_map:
            alias, col = col_map[short]
            return f"{alias}.[{col}]", col
    if clean in {"month", "order_month"} and "order_date" in col_map:
        alias, col = col_map["order_date"]
        return f"FORMAT({alias}.[{col}], 'yyyy-MM')", clean
    if clean == "visit_month" and "visit_date" in col_map:
        alias, col = col_map["visit_date"]
        return f"FORMAT({alias}.[{col}], 'yyyy-MM')", clean
    return None


def _build_where_clauses(
    filters: dict[str, Any],
    col_map: dict[str, tuple[str, str]],
    qualified_map: dict[str, tuple[str, str]],
) -> tuple[list[str], list[Any], str | None]:
    clauses: list[str] = []
    params: list[Any] = []
    op_map = {"eq": "=", "ne": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}

    for field, cond in filters.items():
        resolved = _resolve_sql_expr(field, col_map, qualified_map)
        if resolved is None:
            return [], [], f"Unknown filter column '{field}'."
        expr, _ = resolved
        if isinstance(cond, dict):
            for op, target in cond.items():
                if op == "contains":
                    clauses.append(f"LOWER(CAST({expr} AS NVARCHAR(400))) LIKE ?")
                    params.append(f"%{str(target).lower()}%")
                elif op in op_map:
                    clauses.append(f"{expr} {op_map[op]} ?")
                    params.append(target)
                else:
                    return [], [], f"Unsupported filter operator '{op}'."
        elif isinstance(cond, list):
            if not cond:
                clauses.append("1 = 0")
            else:
                placeholders = ", ".join("?" for _ in cond)
                clauses.append(f"{expr} IN ({placeholders})")
                params.extend(cond)
        else:
            clauses.append(f"{expr} = ?")
            params.append(cond)
    return clauses, params, None


def sql_query_tables(
    table: str,
    join_tables: str = "",
    filters: dict[str, Any] | None = None,
    group_fields: list[str] | None = None,
    metrics: list[dict[str, Any]] | None = None,
    sort_by: str = "",
    descending: bool = True,
    limit: int = 50,
) -> dict[str, Any]:
    """Execute a safe parameterized SQL Server query with joins, filters, grouping, and sorting."""
    with pyodbc.connect(_connection_string(), timeout=15) as conn:
        schema_tables, relationships, _ = _get_cached_sql_schema(conn)
        base_name = table.strip()
        if base_name not in schema_tables:
            return {
                "status": "error",
                "message": f"Table '{base_name}' not found. Available: {', '.join(schema_tables.keys())}",
            }

        active_tables: list[tuple[str, str, set[str]]] = [
            ("t0", base_name, set(schema_tables[base_name]))
        ]
        from_parts = [f"dbo.[{base_name}] AS t0"]
        joined_names: list[str] = []

        for idx, j_name in enumerate(
            [t.strip() for t in join_tables.split(",") if t.strip()], start=1
        ):
            if j_name == base_name or j_name in joined_names:
                continue
            if j_name not in schema_tables:
                return {
                    "status": "error",
                    "message": f"Join table '{j_name}' not found. Available: {', '.join(schema_tables.keys())}",
                }
            target_cols = set(schema_tables[j_name])
            join_info = _find_join(active_tables, j_name, target_cols, relationships)
            if join_info is None:
                return {
                    "status": "error",
                    "message": f"Could not determine join key between '{base_name}' and '{j_name}'.",
                }
            left_alias, left_col, right_col = join_info
            alias = f"t{idx}"
            from_parts.append(
                f"LEFT JOIN dbo.[{j_name}] AS {alias} ON {left_alias}.[{left_col}] = {alias}.[{right_col}]"
            )
            active_tables.append((alias, j_name, target_cols))
            joined_names.append(j_name)

        # Build column lookup maps (keep first table's column on collision, matching JSON join)
        col_map: dict[str, tuple[str, str]] = {}
        qualified_map: dict[str, tuple[str, str]] = {}
        ordered_select_cols: list[tuple[str, str, str]] = []
        for alias, tname, _ in active_tables:
            for col in schema_tables[tname]:
                qualified_map[f"{tname}.{col}"] = (alias, col)
                if col not in col_map:
                    col_map[col] = (alias, col)
                    ordered_select_cols.append((alias, col, col))

        where_clauses, params, err = _build_where_clauses(
            filters or {}, col_map, qualified_map
        )
        if err:
            return {"status": "error", "message": err}

        capped_limit = max(1, min(int(limit), 200))
        where_sql = f" WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        from_sql = " ".join(from_parts)

        select_exprs: list[str] = []
        out_cols: list[str] = []
        group_exprs: list[str] = []
        alias_expr_map: dict[str, str] = {}

        if group_fields:
            for gf in group_fields:
                resolved = _resolve_sql_expr(gf, col_map, qualified_map)
                if resolved is None:
                    return {"status": "error", "message": f"Unknown group_by column '{gf}'."}
                expr, out_name = resolved
                select_exprs.append(f"{expr} AS [{out_name}]")
                group_exprs.append(expr)
                out_cols.append(out_name)
                alias_expr_map[out_name] = expr

            metric_list = metrics or []
            if not metric_list:
                select_exprs.append("COUNT(*) AS [row_count]")
                out_cols.append("row_count")
                alias_expr_map["row_count"] = "COUNT(*)"

            for m in metric_list:
                if not isinstance(m, dict):
                    continue
                op = str(m.get("op", "sum")).strip().lower()
                field = str(m.get("field", "")).strip()
                short_field = field.split(".", 1)[1] if "." in field else field
                m_alias = str(m.get("alias") or (f"{op}_{short_field}" if short_field else op))
                if op == "count":
                    if not field:
                        agg_expr = "COUNT(*)"
                    else:
                        resolved = _resolve_sql_expr(field, col_map, qualified_map)
                        if resolved is None:
                            return {"status": "error", "message": f"Unknown metric column '{field}'."}
                        agg_expr = f"COUNT({resolved[0]})"
                else:
                    resolved = _resolve_sql_expr(field, col_map, qualified_map)
                    if resolved is None:
                        return {"status": "error", "message": f"Unknown metric column '{field}'."}
                    sql_op = {"sum": "SUM", "avg": "AVG", "min": "MIN", "max": "MAX"}.get(op, "SUM")
                    agg_expr = f"ROUND(COALESCE({sql_op}(CAST({resolved[0]} AS FLOAT)), 0), 2)"
                select_exprs.append(f"{agg_expr} AS [{m_alias}]")
                out_cols.append(m_alias)
                alias_expr_map[m_alias] = agg_expr
        else:
            for alias, col, out_name in ordered_select_cols:
                expr = f"{alias}.[{col}]"
                select_exprs.append(f"{expr} AS [{out_name}]")
                out_cols.append(out_name)
                alias_expr_map[out_name] = expr

        group_sql = f" GROUP BY {', '.join(group_exprs)}" if group_exprs else ""
        order_sql = ""
        clean_sort = sort_by.strip()
        if clean_sort:
            if "." in clean_sort and clean_sort not in alias_expr_map:
                clean_sort = clean_sort.split(".", 1)[1]
            if clean_sort in alias_expr_map:
                direction = "DESC" if descending else "ASC"
                order_sql = f" ORDER BY [{clean_sort}] {direction}"

        sql = (
            f"SELECT TOP ({capped_limit}) {', '.join(select_exprs)} "
            f"FROM {from_sql}{where_sql}{group_sql}{order_sql}"
        )
        cur = conn.cursor()
        db_rows = cur.execute(sql, params).fetchall()
        result_rows = [
            {out_cols[i]: _json_safe(r[i]) for i in range(len(out_cols))}
            for r in db_rows
        ]

    return {
        "status": "success",
        "source": "sqlserver",
        "table": base_name,
        "joined": joined_names,
        "total_rows": len(result_rows),
        "returned": len(result_rows),
        "columns": out_cols,
        "rows": result_rows,
    }
