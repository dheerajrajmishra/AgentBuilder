"""Tests for native Langflow backend integration and flow discovery."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ui import server as ui_server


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


def test_langflow_agent_crud_and_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTICBOT_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("AGENTICBOT_TOOLS_PATH", str(tmp_path / "tools.json"))
    monkeypatch.setenv("AGENTICBOT_EVALS_PATH", str(tmp_path / "evals.json"))
    monkeypatch.setenv("AGENTICBOT_EVAL_RUNS_PATH", str(tmp_path / "eval_runs.json"))

    async def _fake_list_flows(base_url: str | None = None) -> dict[str, Any]:
        return {
            "status": "ok",
            "flows": [
                {
                    "id": "lf-flow-123",
                    "name": "Langflow Store Booking",
                    "description": "Booking flow",
                }
            ],
        }

    async def _fake_stream_langflow_turn(
        *,
        flow_id: str,
        user_input: str,
        session_id: str,
        base_url: str | None = None,
    ):
        assert flow_id == "lf-flow-123"
        yield {"type": "token", "text": "Hello from "}
        yield {"type": "token", "text": "Langflow!"}

    monkeypatch.setattr(ui_server, "list_langflow_flows", _fake_list_flows)
    monkeypatch.setattr(ui_server, "stream_langflow_turn", _fake_stream_langflow_turn)

    client = TestClient(ui_server.create_app())

    # 1. Discover flows
    flows_res = client.get("/api/langflow/flows")
    assert flows_res.status_code == 200
    assert flows_res.json()["flows"][0]["id"] == "lf-flow-123"

    # 2. Reject langflow agent without flow_id
    bad = client.post(
        "/api/agents",
        json={"name": "Broken LF", "backend": "langflow", "langflow_flow_id": ""},
    )
    assert bad.status_code == 400

    # 3. Create valid langflow agent
    created = client.post(
        "/api/agents",
        json={
            "name": "Langflow Store Booking",
            "backend": "langflow",
            "langflow_flow_id": "lf-flow-123",
            "langflow_url": "http://127.0.0.1:7860",
        },
    )
    assert created.status_code == 201
    agent_id = created.json()["agent"]["id"]

    # 4. Stream chat turn through Langflow backend
    chat_res = client.post(
        "/api/chat/stream",
        json={
            "message": "Hi Langflow",
            "agent_id": agent_id,
            "backend": "langflow",
            "session_id": "lf_sess_1",
        },
    )
    assert chat_res.status_code == 200
    events = _parse_sse(chat_res.text)
    names = [n for n, _ in events]
    assert names == ["start", "token", "token", "validation", "done"]
    text = "".join(p["text"] for n, p in events if n == "token")
    assert text == "Hello from Langflow!"
