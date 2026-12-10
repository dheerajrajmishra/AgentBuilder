"""Agent specification registry with JSON persistence across UI, ADK, and LangGraph."""

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal

from shared.config import PROJECT_ROOT, get_model_name
from shared.tools_registry import ToolRegistry
from shared.workflow import WorkflowSpec

BackendType = Literal["adk", "langgraph", "langflow"]

DEFAULT_CUSTOM_AGENTS_PATH = PROJECT_ROOT / "data" / "custom_agents.json"


def _custom_agents_path(override: Path | None = None) -> Path:
    if override is not None:
        return override
    env_path = os.getenv("AGENTICBOT_AGENTS_PATH", "").strip()
    return Path(env_path) if env_path else DEFAULT_CUSTOM_AGENTS_PATH


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_]+", "_", name.strip().lower()).strip("_")
    if not slug or not slug[0].isalpha():
        slug = f"agent_{slug}" if slug else f"agent_{uuid.uuid4().hex[:6]}"
    return slug[:40]


@dataclass
class AgentSpec:
    """Configuration defining an interactive agent (simple or multi-node workflow)."""

    id: str
    name: str
    description: str
    instruction: str
    backend: BackendType = "adk"
    model: str = field(default_factory=get_model_name)
    tools: list[str] = field(default_factory=list)
    workflow: WorkflowSpec = field(default_factory=WorkflowSpec)
    langflow_flow_id: str = ""
    langflow_url: str = ""
    builtin: bool = False

    def resolve_tools(self, tool_registry: ToolRegistry) -> list[Callable[..., Any]]:
        """Return the Python tool callables configured for this agent."""
        return tool_registry.resolve(self.tools)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the agent spec for API responses and JSON storage."""
        data = asdict(self)
        data["workflow"] = self.workflow.to_dict()
        return data

    @classmethod
    def from_dict(cls, raw: dict[str, Any], builtin: bool = False) -> "AgentSpec":
        backend = str(raw.get("backend", "adk")).lower()
        if backend not in {"adk", "langgraph", "langflow"}:
            backend = "adk"
        workflow = WorkflowSpec.from_dict(raw.get("workflow"))
        return cls(
            id=str(raw.get("id") or _slugify(str(raw.get("name", "agent")))),
            name=str(raw.get("name", "")).strip(),
            description=str(raw.get("description", "")).strip(),
            instruction=str(raw.get("instruction", "")).strip(),
            backend=backend,  # type: ignore[arg-type]
            model=str(raw.get("model") or "").strip() or get_model_name(),
            tools=[str(t) for t in (raw.get("tools") or [])],
            workflow=workflow,
            langflow_flow_id=str(raw.get("langflow_flow_id", "")).strip(),
            langflow_url=str(raw.get("langflow_url", "")).strip(),
            builtin=builtin,
        )


def build_default_agents(tool_registry: ToolRegistry) -> list[AgentSpec]:
    """Return the built-in agents shown initially in the workspace."""
    model_name = get_model_name()
    return [
        AgentSpec(
            id="data_analyst_workflow",
            name="Data Analyst (LangGraph)",
            description="Multi-table SQL Server analyst: joins customers, products, orders & store_visits in AgenticAnalyticsDB, dynamically generates multi-chart visuals, and exports .xlsx Excel or interactive HTML dashboards.",
            instruction="Multi-node LangGraph data analytics, dynamic multi-charting, Excel, and HTML dashboard workflow.",
            backend="langgraph",
            model=model_name,
            tools=[
                "list_tables",
                "query_tables",
                "generate_multi_charts",
                "generate_chart_spec",
                "export_to_excel",
                "save_html_dashboard",
                "export_to_html",
            ],
            workflow=WorkflowSpec.from_dict(
                {
                    "mode": "workflow",
                    "entry_node": "schema_inspector",
                    "max_hops": 8,
                    "nodes": [
                        {
                            "id": "schema_inspector",
                            "name": "1. Schema Inspector",
                            "kind": "llm",
                            "model": model_name,
                            "instruction": (
                                "If table schemas, columns, and join keys are already present earlier in this "
                                "conversation history, do NOT call `list_tables` again — reuse that schema, "
                                "briefly note which tables & join keys apply to this question, and STOP calling tools. "
                                "Otherwise call `list_tables` ONCE to inspect available tables, columns, and relationships, "
                                "output a brief 2-line summary of which tables & join keys apply, and STOP calling tools."
                            ),
                            "tools": ["list_tables"],
                            "x": 25,
                            "y": 150,
                        },
                        {
                            "id": "data_analyst",
                            "name": "2. Multi-Table Analyst",
                            "kind": "llm",
                            "model": model_name,
                            "instruction": (
                                "Use ONLY `query_tables` (never invent tools like run_sql) to join, filter, "
                                "and aggregate the relevant tables. Present the exact numbers, table rows, and "
                                "key insights in concise Markdown text/bullets (NEVER output raw HTML tags like "
                                "<div>, <table>, or <html>), then STOP calling tools."
                            ),
                            "tools": ["query_tables"],
                            "x": 230,
                            "y": 150,
                        },
                        {
                            "id": "output_router",
                            "name": "3. Output Router",
                            "kind": "router",
                            "model": model_name,
                            "instruction": (
                                "Inspect the user's original question:\n"
                                "- If the user asked ONLY for HTML report / HTML page export (and NOT a chart/graph and NOT Excel), reply with: ROUTE:HTML_ONLY\n"
                                "- If the user asked ONLY for Excel/spreadsheet export (and NOT a chart/graph), reply with: ROUTE:EXCEL_ONLY\n"
                                "- If the user asked for a chart/graph/visual/trend comparison (even if they also asked for Excel or HTML), reply with: ROUTE:VISUAL\n"
                                "- Otherwise (plain text question), reply with: ROUTE:TEXT_ONLY"
                            ),
                            "tools": [],
                            "x": 435,
                            "y": 150,
                        },
                        {
                            "id": "chart_builder",
                            "name": "4. Multi-Chart Generator",
                            "kind": "llm",
                            "model": model_name,
                            "instruction": (
                                "Inspect EVERY distinct analysis, breakdown, and insight produced by Multi-Table Analyst above "
                                "(e.g., Customer Segment, Sales Channel, Product Category, City performance, Monthly trend). "
                                "Call `generate_multi_charts` ONCE with a `charts_json` array containing ONE chart object per "
                                "distinct insight/dimension found above (if 3 insights exist, output 3 charts; if 4, output 4; if only 1, output 1). "
                                "Pick the best `chart_type` for each ('line' for time/monthly series, 'pie' for shares/channel splits, "
                                "'bar' for rankings/category comparisons) using ONLY exact verified numbers from above. "
                                "Summarize the generated charts briefly. "
                                "If the user ALSO asked to export to Excel / xlsx, include the exact token: EXPORT_EXCEL. "
                                "If the user ALSO asked to build an HTML dashboard/report, include the exact token: EXPORT_HTML."
                            ),
                            "tools": ["generate_multi_charts", "generate_chart_spec"],
                            "x": 635,
                            "y": 40,
                        },
                        {
                            "id": "excel_exporter",
                            "name": "5. Excel Exporter",
                            "kind": "llm",
                            "model": model_name,
                            "instruction": (
                                "Call `export_to_excel` once to generate a clean .xlsx workbook using "
                                "the exact analyzed data from above (include a Summary sheet and/or Detail rows sheet). "
                                "Confirm the filename and sheets created. "
                                "If the user ALSO asked to export or build an HTML report, end your reply with the exact token: EXPORT_HTML"
                            ),
                            "tools": ["export_to_excel"],
                            "x": 635,
                            "y": 240,
                        },
                        {
                            "id": "html_exporter",
                            "name": "6. HTML Dashboard Builder",
                            "kind": "llm",
                            "model": model_name,
                            "instruction": (
                                "Call `export_to_html` ONCE with structured JSON (`title`, `subtitle`, `theme`, "
                                "`summary_text`, `kpis_json`, `insights_json`, `charts_json` for every insight chart, "
                                "and `tables_json`) using ONLY verified data from above. "
                                "The tool builds a complete interactive HTML5 dashboard automatically (tabs, search, sort, "
                                "CSV, Light/Dark mode, interactive Bar/Line/Pie canvas charts). "
                                "NEVER output raw HTML, CSS, JS, or ```html blocks in your chat message. "
                                "Confirm the filename and summarize key takeaways briefly, then STOP."
                            ),
                            "tools": ["export_to_html"],
                            "x": 850,
                            "y": 150,
                        },
                    ],
                    "edges": [
                        {
                            "id": "da_e1",
                            "source": "schema_inspector",
                            "target": "data_analyst",
                            "condition_type": "always",
                            "label": "Run queries",
                        },
                        {
                            "id": "da_e2",
                            "source": "data_analyst",
                            "target": "output_router",
                            "condition_type": "always",
                            "label": "Check output needs",
                        },
                        {
                            "id": "da_e3",
                            "source": "output_router",
                            "target": "excel_exporter",
                            "condition_type": "contains",
                            "condition_value": "ROUTE:EXCEL_ONLY",
                            "label": "Excel only",
                        },
                        {
                            "id": "da_e4",
                            "source": "output_router",
                            "target": "chart_builder",
                            "condition_type": "contains",
                            "condition_value": "ROUTE:VISUAL",
                            "label": "Chart (+ Export)",
                        },
                        {
                            "id": "da_e_html",
                            "source": "output_router",
                            "target": "html_exporter",
                            "condition_type": "contains",
                            "condition_value": "ROUTE:HTML_ONLY",
                            "label": "HTML only",
                        },
                        {
                            "id": "da_e5",
                            "source": "output_router",
                            "target": "__end__",
                            "condition_type": "default",
                            "label": "Text answer",
                        },
                        {
                            "id": "da_e6",
                            "source": "chart_builder",
                            "target": "excel_exporter",
                            "condition_type": "contains",
                            "condition_value": "EXPORT_EXCEL",
                            "label": "Also export Excel",
                        },
                        {
                            "id": "da_e6_html",
                            "source": "chart_builder",
                            "target": "html_exporter",
                            "condition_type": "contains",
                            "condition_value": "EXPORT_HTML",
                            "label": "Also export HTML",
                        },
                        {
                            "id": "da_e7",
                            "source": "chart_builder",
                            "target": "__end__",
                            "condition_type": "default",
                            "label": "Chart ready",
                        },
                        {
                            "id": "da_e8_html",
                            "source": "excel_exporter",
                            "target": "html_exporter",
                            "condition_type": "contains",
                            "condition_value": "EXPORT_HTML",
                            "label": "Also export HTML",
                        },
                        {
                            "id": "da_e8",
                            "source": "excel_exporter",
                            "target": "__end__",
                            "condition_type": "default",
                            "label": "Excel ready",
                        },
                        {
                            "id": "da_e9",
                            "source": "html_exporter",
                            "target": "__end__",
                            "condition_type": "always",
                            "label": "HTML ready",
                        },
                    ],
                }
            ),
            builtin=True,
        ),
    ]


class AgentRegistry:
    """Registry managing built-in and JSON-persisted user-created agents."""

    def __init__(
        self,
        initial_agents: list[AgentSpec] | None = None,
        storage_path: Path | None = None,
        tool_registry: ToolRegistry | None = None,
    ) -> None:
        self.tool_registry = tool_registry or ToolRegistry()
        self._storage_path = _custom_agents_path(storage_path)
        agents = (
            initial_agents
            if initial_agents is not None
            else build_default_agents(self.tool_registry)
        )
        self._agents: dict[str, AgentSpec] = {agent.id: agent for agent in agents}
        if initial_agents is None:
            self._load_custom_agents()

    def _load_custom_agents(self) -> None:
        if not self._storage_path.exists():
            return
        with self._storage_path.open("r", encoding="utf-8") as f:
            raw_list = json.load(f)
        if not isinstance(raw_list, list):
            return
        for raw in raw_list:
            try:
                spec = AgentSpec.from_dict(raw, builtin=False)
            except ValueError:
                continue
            if spec.id and spec.id not in self._agents:
                self._agents[spec.id] = spec

    def _save_custom_agents(self) -> None:
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        custom = [
            spec.to_dict() for spec in self._agents.values() if not spec.builtin
        ]
        with self._storage_path.open("w", encoding="utf-8") as f:
            json.dump(custom, f, indent=2, ensure_ascii=False)

    def list_agents(self) -> list[AgentSpec]:
        return list(self._agents.values())

    def get(self, agent_id: str) -> AgentSpec | None:
        return self._agents.get(agent_id)

    def _build_validated_spec(
        self,
        *,
        agent_id: str,
        name: str,
        description: str,
        instruction: str,
        backend: BackendType,
        model: str | None,
        tools: list[str] | None,
        workflow: dict[str, Any] | WorkflowSpec | None,
        langflow_flow_id: str = "",
        langflow_url: str = "",
    ) -> AgentSpec:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Agent name must not be empty.")

        clean_flow_id = langflow_flow_id.strip()
        if backend == "langflow" and not clean_flow_id:
            raise ValueError("Langflow backend requires a valid 'langflow_flow_id'.")

        wf_spec = (
            workflow
            if isinstance(workflow, WorkflowSpec)
            else WorkflowSpec.from_dict(workflow)
        )

        clean_instruction = instruction.strip()
        if backend == "langflow" and not clean_instruction:
            clean_instruction = f"Langflow flow ({clean_flow_id})."
        elif wf_spec.mode == "simple" and not clean_instruction:
            raise ValueError("Agent instruction must not be empty.")
        elif wf_spec.mode == "workflow" and not clean_instruction:
            clean_instruction = f"Multi-node workflow agent ({clean_name})."

        if tools is None:
            requested_tools = [t["name"] for t in self.tool_registry.list_tools()]
        else:
            requested_tools = [t for t in tools if self.tool_registry.has_tool(t)]

        return AgentSpec(
            id=agent_id,
            name=clean_name,
            description=description.strip() or f"Custom {backend.upper()} assistant.",
            instruction=clean_instruction,
            backend=backend,
            model=(model or "").strip() or get_model_name(),
            tools=requested_tools,
            workflow=wf_spec,
            langflow_flow_id=clean_flow_id,
            langflow_url=langflow_url.strip(),
            builtin=False,
        )

    def create(
        self,
        *,
        name: str,
        description: str = "",
        instruction: str = "",
        backend: BackendType = "adk",
        model: str | None = None,
        tools: list[str] | None = None,
        workflow: dict[str, Any] | WorkflowSpec | None = None,
        langflow_flow_id: str = "",
        langflow_url: str = "",
    ) -> AgentSpec:
        base_id = _slugify(name)
        agent_id = base_id
        suffix = 2
        while agent_id in self._agents:
            agent_id = f"{base_id}_{suffix}"
            suffix += 1

        spec = self._build_validated_spec(
            agent_id=agent_id,
            name=name,
            description=description,
            instruction=instruction,
            backend=backend,
            model=model,
            tools=tools,
            workflow=workflow,
            langflow_flow_id=langflow_flow_id,
            langflow_url=langflow_url,
        )
        self._agents[spec.id] = spec
        self._save_custom_agents()
        return spec

    def update(
        self,
        agent_id: str,
        *,
        name: str,
        description: str = "",
        instruction: str = "",
        backend: BackendType = "adk",
        model: str | None = None,
        tools: list[str] | None = None,
        workflow: dict[str, Any] | WorkflowSpec | None = None,
        langflow_flow_id: str = "",
        langflow_url: str = "",
    ) -> AgentSpec | None:
        existing = self._agents.get(agent_id)
        if existing is None:
            return None
        if existing.builtin:
            raise ValueError("Built-in agents cannot be edited.")

        spec = self._build_validated_spec(
            agent_id=agent_id,
            name=name,
            description=description,
            instruction=instruction,
            backend=backend,
            model=model,
            tools=tools,
            workflow=workflow,
            langflow_flow_id=langflow_flow_id,
            langflow_url=langflow_url,
        )
        self._agents[agent_id] = spec
        self._save_custom_agents()
        return spec

    def delete(self, agent_id: str) -> bool:
        spec = self._agents.get(agent_id)
        if spec is None:
            return False
        if spec.builtin:
            raise ValueError("Built-in agents cannot be deleted.")
        del self._agents[agent_id]
        self._save_custom_agents()
        return True
