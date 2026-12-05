"""Tests for JSON persistence, dynamic HTTP API tools, and conditional workflows."""

from __future__ import annotations

import asyncio
import inspect
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from google.adk.events import Event
from google.adk.runners import InMemoryRunner
from google.genai import types
from langchain_core.messages import AIMessage

from adk.runner import stream_adk_turn
from adk.workflow import WorkflowOrchestratorAgent
from langraph.agent import build_langgraph_workflow, stream_langgraph_turn
from shared.agents import AgentRegistry
from shared.tools_registry import ToolRegistry
from shared.workflow import WorkflowSpec
from ui.server import create_app


def test_json_persistence_for_tools_and_agents(tmp_path: Path) -> None:
    tools_path = tmp_path / "custom_tools.json"
    agents_path = tmp_path / "custom_agents.json"

    t_reg_1 = ToolRegistry(storage_path=tools_path)
    t_spec = t_reg_1.create_api_tool(
        {
            "name": "lookup_order",
            "description": "Fetch order details by ID.",
            "method": "GET",
            "url": "https://api.example.com/orders/{order_id}",
            "params": [
                {
                    "name": "order_id",
                    "type": "string",
                    "location": "path",
                    "required": True,
                    "description": "Order ID",
                }
            ],
        }
    )
    assert t_spec.name == "lookup_order"
    assert tools_path.exists()

    a_reg_1 = AgentRegistry(storage_path=agents_path, tool_registry=t_reg_1)
    created = a_reg_1.create(
        name="Order Workflow Bot",
        backend="langgraph",
        model="gemini-3.5-flash-lite",
        tools=["lookup_order"],
        workflow={
            "mode": "workflow",
            "entry_node": "route",
            "nodes": [
                {
                    "id": "route",
                    "name": "Router",
                    "kind": "router",
                    "model": "gemini-3.5-flash-lite",
                    "instruction": "Classify request.",
                    "tools": [],
                },
                {
                    "id": "lookup",
                    "name": "Order Lookup",
                    "kind": "llm",
                    "model": "gemini-flash-lite-latest",
                    "instruction": "Call lookup_order.",
                    "tools": ["lookup_order"],
                },
            ],
            "edges": [
                {
                    "source": "route",
                    "target": "lookup",
                    "condition_type": "contains",
                    "condition_value": "ORDER",
                },
                {"source": "lookup", "target": "__end__", "condition_type": "always"},
            ],
        },
    )
    assert agents_path.exists()

    # Reload from JSON files in fresh registries (simulating server restart)
    t_reg_2 = ToolRegistry(storage_path=tools_path)
    assert t_reg_2.has_tool("lookup_order")
    callable_fn = t_reg_2.get_callable("lookup_order")
    assert callable_fn is not None
    sig = inspect.signature(callable_fn)
    assert "order_id" in sig.parameters

    a_reg_2 = AgentRegistry(storage_path=agents_path, tool_registry=t_reg_2)
    reloaded = a_reg_2.get(created.id)
    assert reloaded is not None
    assert reloaded.workflow.mode == "workflow"
    assert len(reloaded.workflow.nodes) == 2
    assert reloaded.workflow.nodes[1].tools == ["lookup_order"]


def test_custom_api_tool_endpoint_and_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTICBOT_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("AGENTICBOT_TOOLS_PATH", str(tmp_path / "tools.json"))

    captured_calls: list[dict[str, Any]] = []

    def _fake_httpx_request(**kwargs: Any) -> SimpleNamespace:
        captured_calls.append(kwargs)
        return SimpleNamespace(
            is_success=True,
            status_code=200,
            url=kwargs["url"],
            headers={"content-type": "application/json"},
            json=lambda: {"order_id": "ORD-42", "status": "shipped"},
            text='{"order_id": "ORD-42", "status": "shipped"}',
        )

    monkeypatch.setattr(httpx, "request", _fake_httpx_request)

    client = TestClient(create_app())
    res = client.post(
        "/api/tools",
        json={
            "name": "get_order_status",
            "description": "Lookup order status.",
            "method": "GET",
            "url": "https://api.example.com/orders/{order_id}",
            "params": [
                {
                    "name": "order_id",
                    "type": "string",
                    "location": "path",
                    "required": True,
                },
                {
                    "name": "verbose",
                    "type": "boolean",
                    "location": "query",
                    "required": False,
                    "default": True,
                },
            ],
        },
    )
    assert res.status_code == 201

    test_res = client.post(
        "/api/tools/get_order_status/test",
        json={"args": {"order_id": "ORD-42"}},
    )
    assert test_res.status_code == 200
    body = test_res.json()["result"]
    assert body["status"] == "success"
    assert body["data"]["status"] == "shipped"
    assert captured_calls[0]["url"] == "https://api.example.com/orders/ORD-42"

    del_res = client.delete("/api/tools/get_order_status")
    assert del_res.status_code == 200


def test_langgraph_conditional_workflow_streams_nodes_and_routes(
    tmp_path: Path,
) -> None:
    t_reg = ToolRegistry(storage_path=tmp_path / "tools.json")
    wf = WorkflowSpec.from_dict(
        {
            "mode": "workflow",
            "entry_node": "router",
            "nodes": [
                {
                    "id": "router",
                    "name": "Router",
                    "kind": "router",
                    "model": "gemini-3.5-flash-lite",
                    "instruction": "Classify",
                    "tools": [],
                },
                {
                    "id": "billing",
                    "name": "Billing Node",
                    "kind": "llm",
                    "model": "gemini-flash-lite-latest",
                    "instruction": "Handle billing",
                    "tools": [],
                },
                {
                    "id": "general",
                    "name": "General Node",
                    "kind": "llm",
                    "model": "gemini-3.5-flash-lite",
                    "instruction": "Handle general",
                    "tools": [],
                },
            ],
            "edges": [
                {
                    "source": "router",
                    "target": "billing",
                    "condition_type": "contains",
                    "condition_value": "ROUTE:BILLING",
                },
                {
                    "source": "router",
                    "target": "general",
                    "condition_type": "default",
                },
                {"source": "billing", "target": "__end__", "condition_type": "always"},
                {"source": "general", "target": "__end__", "condition_type": "always"},
            ],
        }
    )

    class _NodeModel:
        def __init__(self, node_id: str, reply: str) -> None:
            self.node_id = node_id
            self.reply = reply

        def bind_tools(self, tools: list[Any]) -> "_NodeModel":
            return self

        def invoke(self, messages: list[Any]) -> AIMessage:
            # Verify Gemini compatibility: final message in prompt is never AIMessage
            assert not isinstance(messages[-1], AIMessage), (
                f"Node {self.node_id} received AIMessage as final prompt turn!"
            )
            return AIMessage(content=self.reply)

    def factory(node):
        if node.id == "router":
            return _NodeModel(node.id, "ROUTE:BILLING")
        if node.id == "billing":
            return _NodeModel(node.id, "Invoice total is $1,296.00.")
        return _NodeModel(node.id, "General response.")

    graph = build_langgraph_workflow(wf, t_reg, model_factory=factory)

    async def collect():
        return [
            ev
            async for ev in stream_langgraph_turn(
                graph, "Check invoice", thread_id="wf_t1", workflow=wf
            )
        ]

    events = asyncio.run(collect())
    node_starts = [ev["node_id"] for ev in events if ev["type"] == "node_start"]
    routes = [(ev["source"], ev["target"]) for ev in events if ev["type"] == "route"]
    tokens = "".join(ev["text"] for ev in events if ev["type"] == "token")

    assert node_starts == ["router", "billing"]
    assert ("router", "billing") in routes
    assert ("billing", "__end__") in routes
    assert tokens == "Invoice total is $1,296.00."


def test_adk_conditional_workflow_orchestrator_streams_routes(tmp_path: Path) -> None:
    wf = WorkflowSpec.from_dict(
        {
            "mode": "workflow",
            "entry_node": "router",
            "nodes": [
                {
                    "id": "router",
                    "name": "ADK Router",
                    "kind": "router",
                    "instruction": "Route",
                    "tools": [],
                },
                {
                    "id": "specialist",
                    "name": "ADK Specialist",
                    "kind": "llm",
                    "instruction": "Answer",
                    "tools": [],
                },
            ],
            "edges": [
                {
                    "source": "router",
                    "target": "specialist",
                    "condition_type": "regex",
                    "condition_value": "TARGET:\\s*SPECIALIST",
                },
                {"source": "specialist", "target": "__end__", "condition_type": "always"},
            ],
        }
    )

    from google.adk.agents import BaseAgent

    class _FakeSubAgent(BaseAgent):
        reply: str

        async def _run_async_impl(self, ctx):
            yield Event(
                author=self.name,
                content=types.Content(
                    role="model", parts=[types.Part.from_text(text=self.reply)]
                ),
            )

    sub_router = _FakeSubAgent(name="sub_router", reply="TARGET: SPECIALIST")
    sub_spec = _FakeSubAgent(name="sub_spec", reply="ADK specialist answer.")
    orch = WorkflowOrchestratorAgent(
        name="adk_wf_test",
        description="test",
        sub_agents=[sub_router, sub_spec],
        workflow_spec=wf,
        node_agents={"router": sub_router, "specialist": sub_spec},  # type: ignore[arg-type]
    )
    runner = InMemoryRunner(agent=orch, app_name="adk_wf_test")

    async def collect():
        return [
            ev
            async for ev in stream_adk_turn(runner, "u1", "s1", "Run ADK workflow")
        ]

    events = asyncio.run(collect())
    node_starts = [ev["node_id"] for ev in events if ev["type"] == "node_start"]
    routes = [(ev["source"], ev["target"]) for ev in events if ev["type"] == "route"]
    tokens = "".join(ev["text"] for ev in events if ev["type"] == "token")

    assert node_starts == ["router", "specialist"]
    assert routes == [("router", "specialist"), ("specialist", "__end__")]
    assert tokens == "ADK specialist answer."


def test_demo_appointments_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTICBOT_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("AGENTICBOT_TOOLS_PATH", str(tmp_path / "tools.json"))
    monkeypatch.setenv("AGENTICBOT_EVALS_PATH", str(tmp_path / "evals.json"))
    monkeypatch.setenv("AGENTICBOT_EVAL_RUNS_PATH", str(tmp_path / "eval_runs.json"))
    monkeypatch.setenv(
        "AGENTICBOT_APPOINTMENTS_PATH", str(tmp_path / "appointments.json")
    )

    client = TestClient(create_app())
    created = client.post(
        "/api/demo/appointments",
        json={
            "name": "Rahul Sharma",
            "mobile": "9876543210",
            "email": "rahul@example.com",
            "pincode": "560001",
            "date": "2026-12-10",
            "time": "4:00 PM",
        },
    )
    assert created.status_code == 201
    apt = created.json()["appointment"]
    assert apt["appointment_id"].startswith("APT-")
    assert apt["pincode"] == "560001"

    listed = client.get("/api/demo/appointments")
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
