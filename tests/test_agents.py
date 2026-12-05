"""Tests for Google ADK and LangGraph agent wiring and CLI runner."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, ToolMessage

import run_agent
from adk import agent as adk_agent
from langraph.agent import build_langgraph_agent, run_langgraph_turn
from shared import config, mailbox


class _FakeToolCallingModel:
    """Deterministic fake chat model that triggers real LangGraph tool calls."""

    def __init__(self) -> None:
        self.bound_tools: list[Any] = []
        self.seen_message_counts: list[int] = []

    def bind_tools(self, tools: list[Any]) -> "_FakeToolCallingModel":
        self.bound_tools = list(tools)
        return self

    def invoke(self, messages: list[Any]) -> AIMessage:
        self.seen_message_counts.append(len(messages))
        last = messages[-1]

        if isinstance(last, ToolMessage):
            data = json.loads(last.content)
            email = data["emails"][0]
            return AIMessage(
                content=f"Found invoice email '{email['subject']}' in {email['thread_id']}."
            )

        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_1",
                    "name": "search_emails",
                    "args": {"query": "invoice"},
                    "type": "tool_call",
                }
            ],
        )


def test_adk_root_agent_has_expected_tools() -> None:
    assert adk_agent.root_agent.name == "email_agent"
    assert len(adk_agent.root_agent.tools) == len(config.EMAIL_TOOLS)


def test_langgraph_agent_executes_tools_and_keeps_thread_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox_path = tmp_path / "inbox.json"
    inbox_path.write_text(
        mailbox.DEFAULT_INBOX_PATH.read_text(encoding="utf-8"), encoding="utf-8"
    )
    monkeypatch.setenv("AGENTICBOT_INBOX_PATH", str(inbox_path))

    fake_llm = _FakeToolCallingModel()
    graph = build_langgraph_agent(model=fake_llm)

    reply_1 = run_langgraph_turn(graph, "Check the CloudScale invoice", thread_id="t1")
    assert "Invoice #CS-2026-1189" in reply_1
    assert len(fake_llm.bound_tools) == len(config.EMAIL_TOOLS)

    reply_2 = run_langgraph_turn(graph, "Check again", thread_id="t1")
    assert "Invoice #CS-2026-1189" in reply_2
    assert fake_llm.seen_message_counts[-1] > fake_llm.seen_message_counts[0]


def test_run_agent_parse_args_supports_both_backends() -> None:
    adk_args = run_agent.parse_args(["--backend", "adk", "--ui", "web"])
    assert adk_args.backend == "adk"
    assert adk_args.ui == "web"

    lg_args = run_agent.parse_args(["--backend", "langgraph", "--query", "unread?"])
    assert lg_args.backend == "langgraph"
    assert lg_args.query == "unread?"


def test_run_agent_errors_gracefully_without_api_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", "your_gemini_api_key_here")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "FALSE")
    exit_code = run_agent.main(["--backend", "langgraph", "--query", "hi"])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "Missing Gemini API key" in captured.err
