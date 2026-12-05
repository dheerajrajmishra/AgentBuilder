"""Agent specification registry with JSON persistence across UI, ADK, and LangGraph."""

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal

from shared.config import EMAIL_AGENT_INSTRUCTION, PROJECT_ROOT, get_model_name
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
    all_builtin_tools = [t["name"] for t in tool_registry.list_tools() if t.get("builtin")]
    return [
        AgentSpec(
            id="email_assistant",
            name="Email Assistant",
            description="Full-featured personal email assistant for reading, searching, and drafting.",
            instruction=EMAIL_AGENT_INSTRUCTION,
            backend="adk",
            model=model_name,
            tools=all_builtin_tools,
            workflow=WorkflowSpec(mode="simple"),
            builtin=True,
        ),
        AgentSpec(
            id="inbox_triage",
            name="Inbox Triage",
            description="Read-only triage specialist that prioritizes unread emails, deadlines, and action items.",
            instruction=(
                "You are an inbox triage specialist. Search and read emails using your tools, "
                "prioritize unread or urgent items, extract concrete deadlines and action items, "
                "and present a concise structured summary citing sender and subject. Never fabricate details."
            ),
            backend="langgraph",
            model=model_name,
            tools=["search_emails", "read_thread", "list_drafts"],
            workflow=WorkflowSpec(mode="simple"),
            builtin=True,
        ),
        AgentSpec(
            id="smart_mail_router",
            name="Smart Mail Workflow",
            description="Multi-node conditional workflow: routes billing queries to Invoice Specialist and scheduling/other queries to Reply Planner.",
            instruction="Multi-node conditional router workflow.",
            backend="langgraph",
            model=model_name,
            tools=["search_emails", "read_thread", "create_draft"],
            workflow=WorkflowSpec.from_dict(
                {
                    "mode": "workflow",
                    "entry_node": "classifier",
                    "max_hops": 6,
                    "nodes": [
                        {
                            "id": "classifier",
                            "name": "Intent Router",
                            "kind": "router",
                            "model": model_name,
                            "instruction": (
                                "Classify the user's email request. If it mentions invoices, billing, "
                                "payments, charges, or costs, reply with 'ROUTE:BILLING' and a 1-line "
                                "summary. Otherwise reply with 'ROUTE:GENERAL' and a 1-line summary."
                            ),
                            "tools": [],
                            "x": 60,
                            "y": 110,
                        },
                        {
                            "id": "billing_specialist",
                            "name": "Billing Specialist",
                            "kind": "llm",
                            "model": model_name,
                            "instruction": (
                                "Search and read billing/invoice threads using search_emails and read_thread. "
                                "Report exact line items, totals, due dates, and discounts."
                            ),
                            "tools": ["search_emails", "read_thread"],
                            "x": 360,
                            "y": 40,
                        },
                        {
                            "id": "general_responder",
                            "name": "Inbox Responder",
                            "kind": "llm",
                            "model": model_name,
                            "instruction": (
                                "Search and read relevant email threads and answer accurately, "
                                "or draft a reply locally if requested."
                            ),
                            "tools": ["search_emails", "read_thread", "create_draft"],
                            "x": 360,
                            "y": 190,
                        },
                    ],
                    "edges": [
                        {
                            "id": "e1",
                            "source": "classifier",
                            "target": "billing_specialist",
                            "condition_type": "contains",
                            "condition_value": "ROUTE:BILLING",
                            "label": "Billing query",
                        },
                        {
                            "id": "e2",
                            "source": "classifier",
                            "target": "general_responder",
                            "condition_type": "default",
                            "condition_value": "",
                            "label": "General / other",
                        },
                        {
                            "id": "e3",
                            "source": "billing_specialist",
                            "target": "__end__",
                            "condition_type": "always",
                            "label": "Finish",
                        },
                        {
                            "id": "e4",
                            "source": "general_responder",
                            "target": "__end__",
                            "condition_type": "always",
                            "label": "Finish",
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
