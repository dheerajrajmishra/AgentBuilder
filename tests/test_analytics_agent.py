"""Tests for multi-table JSON analytics tools, Excel export, and LangGraph workflow."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from shared.agents import AgentRegistry
from shared.analytics_tools import (
    export_to_excel,
    export_to_html,
    generate_chart_spec,
    generate_multi_charts,
    list_tables,
    query_tables,
    save_html_dashboard,
)
from shared.sql_analytics import clear_schema_cache
from shared.workflow import validate_workflow
from ui.server import create_app


def test_list_and_join_query_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTICBOT_DB_BACKEND", "json")
    schema = list_tables()
    assert schema["status"] == "success"
    names = {t["table"] for t in schema["tables"]}
    assert {"customers", "products", "orders", "store_visits"} <= names

    joined = query_tables(
        table="orders",
        join_tables="customers,products",
        filters_json='{"status": "completed"}',
        group_by="category",
        metrics_json='[{"field": "total_amount", "op": "sum", "alias": "revenue"}, {"field": "order_id", "op": "count", "alias": "order_count"}]',
        sort_by="revenue",
        descending=True,
    )
    assert joined["status"] == "success"
    assert joined["returned"] >= 3
    by_cat = {row["category"]: row for row in joined["rows"]}
    assert by_cat["Software"]["revenue"] == 9720.0
    assert by_cat["Hardware"]["revenue"] == 5760.0


def test_sqlserver_list_and_join_query_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTICBOT_ANALYTICS_PATH", raising=False)
    monkeypatch.setenv("AGENTICBOT_DB_BACKEND", "sqlserver")
    schema = list_tables()
    assert schema["status"] == "success"
    assert schema["source"] == "sqlserver"
    counts = {t["table"]: t["row_count"] for t in schema["tables"]}
    assert counts["customers"] == 12
    assert counts["products"] == 8
    assert counts["orders"] == 25
    assert counts["store_visits"] == 14

    joined = query_tables(
        table="orders",
        join_tables="customers,products",
        filters_json='{"status": "completed"}',
        group_by="category",
        metrics_json='[{"field": "total_amount", "op": "sum", "alias": "revenue"}, {"field": "order_id", "op": "count", "alias": "order_count"}]',
        sort_by="revenue",
        descending=True,
    )
    assert joined["status"] == "success"
    assert joined["source"] == "sqlserver"
    by_cat = {row["category"]: row for row in joined["rows"]}
    assert by_cat["Software"]["revenue"] > 0
    assert by_cat["Hardware"]["revenue"] > 0
    assert by_cat["Services"]["revenue"] > 0

    clear_schema_cache()
    first = list_tables()
    second = list_tables()
    assert first["cached"] is False
    assert second["cached"] is True


def test_chart_spec_and_excel_export_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTICBOT_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("AGENTICBOT_TOOLS_PATH", str(tmp_path / "tools.json"))
    monkeypatch.setenv("AGENTICBOT_EVALS_PATH", str(tmp_path / "evals.json"))
    monkeypatch.setenv("AGENTICBOT_EVAL_RUNS_PATH", str(tmp_path / "eval_runs.json"))
    monkeypatch.setenv("AGENTICBOT_EXPORTS_DIR", str(tmp_path / "exports"))

    chart = generate_chart_spec(
        title="Revenue by Category",
        chart_type="bar",
        labels_json='["Software", "Hardware"]',
        series_json='[{"name": "Revenue", "data": [9720, 5760]}]',
    )
    assert chart["status"] == "success"
    assert chart["chart"]["chart_type"] == "bar"

    exported = export_to_excel(
        title="Category Sales",
        sheets_json=json.dumps(
            [
                {
                    "name": "Summary",
                    "rows": [
                        {"category": "Software", "revenue": 9720.0},
                        {"category": "Hardware", "revenue": 5760.0},
                    ],
                },
                {
                    "name": "Notes",
                    "rows": [{"note": "Completed orders only"}],
                },
            ]
        ),
    )
    assert exported["status"] == "success"
    exp_info = exported["export"]
    assert exp_info["sheet_names"] == ["Summary", "Notes"]
    assert exp_info["total_rows"] == 3

    xlsx_path = tmp_path / "exports" / exp_info["filename"]
    assert xlsx_path.exists()
    wb = load_workbook(xlsx_path)
    assert wb.sheetnames == ["Summary", "Notes"]
    assert wb["Summary"]["A2"].value == "Software"
    assert wb["Summary"]["B2"].value == 9720.0

    client = TestClient(create_app())
    dl = client.get(exp_info["download_url"])
    assert dl.status_code == 200
    assert (
        dl.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    bad = client.get("/api/exports/not_an_xlsx.txt")
    assert bad.status_code == 400


def test_export_to_html_and_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTICBOT_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("AGENTICBOT_TOOLS_PATH", str(tmp_path / "tools.json"))
    monkeypatch.setenv("AGENTICBOT_EVALS_PATH", str(tmp_path / "evals.json"))
    monkeypatch.setenv("AGENTICBOT_EVAL_RUNS_PATH", str(tmp_path / "eval_runs.json"))
    monkeypatch.setenv("AGENTICBOT_EXPORTS_DIR", str(tmp_path / "exports"))
    result = export_to_html(
        title="Revenue <HTML> Report",
        subtitle="Q1 Regional Sales Overview",
        theme="emerald",
        summary_text="Software led total revenue.\nServices grew steadily.",
        kpis_json=json.dumps([{"label": "Total Revenue", "value": "15,480", "delta": "+14%", "tone": "positive"}]),
        insights_json=json.dumps([{"title": "Top Driver", "detail": "Software accounted for 62.8% of total.", "badge": "Key"}]),
        tables_json=json.dumps(
            [
                {
                    "name": "Category Revenue",
                    "rows": [
                        {"category": "Software", "revenue": 9720.0},
                        {"category": "Hardware", "revenue": 5760.0},
                    ],
                }
            ]
        ),
        charts_json=json.dumps(
            [
                {
                    "title": "Revenue by Category",
                    "chart_type": "pie",
                    "labels": ["Software", "Hardware"],
                    "values": [9720.0, 5760.0],
                }
            ]
        ),
        filename="revenue_report",
    )
    assert result["status"] == "success"
    info = result["html_export"]
    assert info["filename"].endswith(".html")
    assert info["mode"] == "interactive_dashboard"
    assert info["table_count"] == 1
    assert info["total_rows"] == 2
    assert info["chart_count"] == 1

    html_path = tmp_path / "exports" / info["filename"]
    assert html_path.exists()
    content = html_path.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in content
    assert "Revenue &lt;HTML&gt; Report" in content
    assert "Q1 Regional Sales Overview" in content
    assert "Total Revenue" in content
    assert "Top Driver" in content
    assert "Revenue by Category" in content
    assert "Software" in content
    assert "9,720.00" in content

    client = TestClient(create_app())
    dl = client.get(info["download_url"])
    assert dl.status_code == 200
    assert dl.headers["content-type"].startswith("text/html")
    assert "attachment" in dl.headers.get("content-disposition", "").lower()

    preview = client.get(info["preview_url"])
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("text/html")
    assert "attachment" not in preview.headers.get("content-disposition", "").lower()


def test_generate_multi_charts_and_save_html_dashboard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTICBOT_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("AGENTICBOT_TOOLS_PATH", str(tmp_path / "tools.json"))
    monkeypatch.setenv("AGENTICBOT_EVALS_PATH", str(tmp_path / "evals.json"))
    monkeypatch.setenv("AGENTICBOT_EVAL_RUNS_PATH", str(tmp_path / "eval_runs.json"))
    monkeypatch.setenv("AGENTICBOT_EXPORTS_DIR", str(tmp_path / "exports"))

    multi = generate_multi_charts(
        charts_json=json.dumps(
            [
                {
                    "title": "Revenue by Segment",
                    "chart_type": "pie",
                    "labels": ["Enterprise", "SMB", "Retail"],
                    "values": [13100, 2640, 1530],
                },
                {
                    "title": "Channel Performance",
                    "chart_type": "bar",
                    "labels": ["Online", "Store"],
                    "series": [{"name": "Revenue", "data": [11540, 5730]}],
                },
            ]
        )
    )
    assert multi["status"] == "success"
    assert multi["count"] == 2
    assert len(multi["charts"]) == 2
    assert multi["charts"][0]["chart_type"] == "pie"
    assert multi["charts"][1]["chart_type"] == "bar"

    raw_fenced = """```html
<!DOCTYPE html>
<html><head><title>Custom Dash</title></head>
<body><h1>Antigravity Style Dashboard</h1><canvas id="c"></canvas></body>
</html>
```"""
    saved = save_html_dashboard(
        html_content=raw_fenced,
        title="Custom Interactive Dashboard",
        filename="custom_dash",
    )
    assert saved["status"] == "success"
    info = saved["html_export"]
    assert info["mode"] == "custom_dashboard"
    assert info["filename"].endswith(".html")

    saved_text = (tmp_path / "exports" / info["filename"]).read_text(encoding="utf-8")
    assert "```" not in saved_text
    assert "Antigravity Style Dashboard" in saved_text

    client = TestClient(create_app())
    assert client.get(info["preview_url"]).status_code == 200
    assert client.get(info["download_url"]).status_code == 200


def test_data_analyst_workflow_is_valid_langgraph_agent(tmp_path: Path) -> None:
    reg = AgentRegistry(storage_path=tmp_path / "agents.json")
    agent = reg.get("data_analyst_workflow")
    assert agent is not None
    assert agent.backend == "langgraph"
    assert agent.workflow.mode == "workflow"
    assert len(agent.workflow.nodes) == 6

    available = {t["name"] for t in reg.tool_registry.list_tools()}
    report = validate_workflow(agent.workflow, available_tools=available)
    assert report["valid"] is True
    assert report["errors"] == []
