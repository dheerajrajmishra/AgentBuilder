"""Tests for the separate streaming Web UI (`ui/`) and SSE streaming helpers."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage

import run_agent
from langraph.agent import build_langgraph_agent
from shared import mailbox
from ui.server import create_app


class _FakeLangGraphModel:
    """Fake model that triggers a tool call and returns a streamed reply."""

    def bind_tools(self, tools: list[Any]) -> "_FakeLangGraphModel":
        return self

    def invoke(self, messages: list[Any]) -> AIMessage:
        last = messages[-1]
        if isinstance(last, ToolMessage):
            data = json.loads(last.content)
            return AIMessage(
                content=f"Found {data['returned']} matching email(s)."
            )
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_1",
                    "name": "search_emails",
                    "args": {"unread_only": True},
                    "type": "tool_call",
                }
            ],
        )


class _FakeSessionService:
    def __init__(self) -> None:
        self.sessions: set[tuple[str, str, str]] = set()

    async def get_session(self, *, app_name: str, user_id: str, session_id: str):
        return (app_name, user_id, session_id) if (app_name, user_id, session_id) in self.sessions else None

    async def create_session(self, *, app_name: str, user_id: str, session_id: str):
        self.sessions.add((app_name, user_id, session_id))
        return {"id": session_id}


class _FakeAdkEvent:
    def __init__(self, *, partial: bool | None, final: bool, parts: list[Any]) -> None:
        self.partial = partial
        self._final = final
        self.content = SimpleNamespace(parts=parts)

    def is_final_response(self) -> bool:
        return self._final


class _FakeAdkRunner:
    def __init__(self) -> None:
        self.app_name = "email_agent"
        self.session_service = _FakeSessionService()

    async def run_async(
        self, *, user_id: str, session_id: str, new_message: Any, run_config: Any = None
    ):
        yield _FakeAdkEvent(
            partial=False,
            final=False,
            parts=[
                SimpleNamespace(
                    function_call=SimpleNamespace(
                        id="fc_1", name="search_emails", args={"unread_only": True}
                    ),
                    function_response=None,
                    text=None,
                )
            ],
        )
        yield _FakeAdkEvent(
            partial=None,
            final=False,
            parts=[
                SimpleNamespace(
                    function_call=None,
                    function_response=SimpleNamespace(
                        name="search_emails", response={"status": "success", "returned": 3}
                    ),
                    text=None,
                )
            ],
        )
        yield _FakeAdkEvent(
            partial=True,
            final=False,
            parts=[SimpleNamespace(function_call=None, function_response=None, text="Hello ")],
        )
        yield _FakeAdkEvent(
            partial=True,
            final=False,
            parts=[SimpleNamespace(function_call=None, function_response=None, text="inbox!")],
        )
        yield _FakeAdkEvent(
            partial=False,
            final=True,
            parts=[SimpleNamespace(function_call=None, function_response=None, text="Hello inbox!")],
        )


def _parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_line = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_line = line[5:].strip()
        if data_line:
            events.append((event_name, json.loads(data_line)))
    return events


def _isolated_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    adk_runner: Any = None,
    langgraph_graph: Any = None,
) -> TestClient:
    monkeypatch.setenv("AGENTICBOT_AGENTS_PATH", str(tmp_path / "custom_agents.json"))
    monkeypatch.setenv("AGENTICBOT_TOOLS_PATH", str(tmp_path / "custom_tools.json"))
    monkeypatch.setenv("AGENTICBOT_EVALS_PATH", str(tmp_path / "eval_sets.json"))
    monkeypatch.setenv("AGENTICBOT_EVAL_RUNS_PATH", str(tmp_path / "eval_runs.json"))
    app = create_app(adk_runner=adk_runner, langgraph_graph=langgraph_graph)
    return TestClient(app)


def test_ui_serves_index_and_health(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _isolated_app(
        tmp_path, monkeypatch, adk_runner=_FakeAdkRunner(), langgraph_graph=object()
    )

    home = client.get("/")
    assert home.status_code == 200
    assert "AgenticBot" in home.text

    health = client.get("/api/health")
    assert health.status_code == 200
    data = health.json()
    assert data["status"] == "ok"
    assert set(data["backends"]) == {"adk", "langgraph", "langflow"}


def test_ui_streams_adk_sse_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _isolated_app(
        tmp_path, monkeypatch, adk_runner=_FakeAdkRunner(), langgraph_graph=object()
    )

    res = client.post(
        "/api/chat/stream",
        json={"message": "Unread emails?", "backend": "adk", "session_id": "s1"},
    )
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")

    events = _parse_sse(res.text)
    names = [name for name, _ in events]
    assert names == ["start", "tool_call", "tool_result", "token", "token", "validation", "done"]
    streamed_text = "".join(
        payload["text"] for name, payload in events if name == "token"
    )
    assert streamed_text == "Hello inbox!"


def test_ui_streams_langgraph_sse_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox_path = tmp_path / "inbox.json"
    inbox_path.write_text(
        mailbox.DEFAULT_INBOX_PATH.read_text(encoding="utf-8"), encoding="utf-8"
    )
    monkeypatch.setenv("AGENTICBOT_INBOX_PATH", str(inbox_path))

    graph = build_langgraph_agent(model=_FakeLangGraphModel())
    client = _isolated_app(
        tmp_path, monkeypatch, adk_runner=_FakeAdkRunner(), langgraph_graph=graph
    )

    res = client.post(
        "/api/chat/stream",
        json={"message": "Unread emails?", "backend": "langgraph", "session_id": "lg1"},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    names = [name for name, _ in events]
    assert "start" in names
    assert "tool_call" in names
    assert "tool_result" in names
    assert "token" in names
    assert names[-1] == "done"

    streamed_text = "".join(
        payload["text"] for name, payload in events if name == "token"
    )
    assert "Found 3 matching email(s)." in streamed_text


def test_ui_rejects_blank_message_and_missing_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", "your_gemini_api_key_here")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "FALSE")
    client = _isolated_app(tmp_path, monkeypatch)

    blank = client.post("/api/chat/stream", json={"message": "   ", "backend": "adk"})
    assert blank.status_code == 400

    missing_key = client.post(
        "/api/chat/stream", json={"message": "Hello", "backend": "adk"}
    )
    assert missing_key.status_code == 503


def test_ui_list_create_update_and_delete_agents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _isolated_app(
        tmp_path, monkeypatch, adk_runner=_FakeAdkRunner(), langgraph_graph=object()
    )

    listed = client.get("/api/agents")
    assert listed.status_code == 200
    payload = listed.json()
    agent_ids = {a["id"] for a in payload["agents"]}
    assert {"email_assistant", "inbox_triage", "smart_mail_router"} <= agent_ids
    assert len(payload["tools"]) == 5
    assert len(payload["models"]) >= 3

    created = client.post(
        "/api/agents",
        json={
            "name": "Invoice Auditor",
            "description": "Checks invoice totals.",
            "instruction": "Read invoices and report amounts.",
            "backend": "langgraph",
            "tools": ["search_emails", "read_thread"],
        },
    )
    assert created.status_code == 201
    new_agent = created.json()["agent"]
    assert new_agent["id"] == "invoice_auditor"
    assert new_agent["backend"] == "langgraph"
    assert new_agent["tools"] == ["search_emails", "read_thread"]
    assert new_agent["builtin"] is False

    updated = client.put(
        "/api/agents/invoice_auditor",
        json={
            "name": "Invoice Auditor v2",
            "description": "Updated workflow",
            "backend": "adk",
            "model": "gemini-3.5-flash-lite",
            "workflow": {
                "mode": "workflow",
                "entry_node": "step_1",
                "nodes": [
                    {
                        "id": "step_1",
                        "name": "Check Billing",
                        "kind": "llm",
                        "model": "gemini-3.5-flash-lite",
                        "instruction": "Search billing emails.",
                        "tools": ["search_emails"],
                    }
                ],
                "edges": [
                    {"source": "step_1", "target": "__end__", "condition_type": "always"}
                ],
            },
        },
    )
    assert updated.status_code == 200
    assert updated.json()["agent"]["backend"] == "adk"
    assert updated.json()["agent"]["workflow"]["mode"] == "workflow"

    del_builtin = client.delete("/api/agents/email_assistant")
    assert del_builtin.status_code == 400

    del_custom = client.delete("/api/agents/invoice_auditor")
    assert del_custom.status_code == 200
    assert client.delete("/api/agents/invoice_auditor").status_code == 404


def test_ui_rejects_unknown_agent_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _isolated_app(
        tmp_path, monkeypatch, adk_runner=_FakeAdkRunner(), langgraph_graph=object()
    )

    res = client.post(
        "/api/chat/stream",
        json={"message": "Hello", "agent_id": "nonexistent_agent"},
    )
    assert res.status_code == 404


def test_langgraph_custom_instruction_and_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox_path = tmp_path / "inbox.json"
    inbox_path.write_text(
        mailbox.DEFAULT_INBOX_PATH.read_text(encoding="utf-8"), encoding="utf-8"
    )
    monkeypatch.setenv("AGENTICBOT_INBOX_PATH", str(inbox_path))

    class _CapturingModel(_FakeLangGraphModel):
        def __init__(self) -> None:
            self.bound_names: list[str] = []
            self.first_system_prompt: str = ""

        def bind_tools(self, tools: list[Any]) -> "_CapturingModel":
            self.bound_names = [t.__name__ for t in tools]
            return self

        def invoke(self, messages: list[Any]) -> AIMessage:
            if not self.first_system_prompt:
                self.first_system_prompt = str(messages[0].content)
            return super().invoke(messages)

    fake = _CapturingModel()
    graph = build_langgraph_agent(
        model=fake,
        instruction="Custom invoice auditor prompt.",
        tools=[mailbox.search_emails],
    )
    client = _isolated_app(
        tmp_path, monkeypatch, adk_runner=_FakeAdkRunner(), langgraph_graph=graph
    )
    res = client.post(
        "/api/chat/stream",
        json={"message": "Check invoice", "backend": "langgraph", "session_id": "s_custom"},
    )
    assert res.status_code == 200
    assert fake.bound_names == ["search_emails"]
    assert fake.first_system_prompt == "Custom invoice auditor prompt."


def test_run_agent_parse_args_supports_ui_backend() -> None:
    args = run_agent.parse_args(["--backend", "ui", "--port", "9000"])
    assert args.backend == "ui"
    assert args.port == 9000
