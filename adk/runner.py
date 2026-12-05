"""CLI and Web UI runner helpers for the Google ADK agent."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from google.adk.agents.run_config import RunConfig, StreamingMode, ToolThreadPoolConfig
from google.adk.runners import InMemoryRunner
from google.genai import types

from shared.config import PROJECT_ROOT
from .agent import root_agent

ADK_DIR = Path(__file__).resolve().parent


def run_adk_web() -> int:
    """Launch the Google ADK Web UI pointing directly at the adk/ agent folder."""
    adk_exe = Path(sys.executable).parent / ("adk.exe" if os.name == "nt" else "adk")
    cmd = (
        [str(adk_exe), "web", str(ADK_DIR)]
        if adk_exe.exists()
        else [sys.executable, "-m", "google.adk.cli", "web", str(ADK_DIR)]
    )
    print(f"Starting Google ADK Web UI for {ADK_DIR}...")
    return subprocess.call(cmd, cwd=PROJECT_ROOT)


async def _ensure_adk_session(
    runner: InMemoryRunner, user_id: str, session_id: str
) -> None:
    session = await runner.session_service.get_session(
        app_name=runner.app_name, user_id=user_id, session_id=session_id
    )
    if session is None:
        await runner.session_service.create_session(
            app_name=runner.app_name, user_id=user_id, session_id=session_id
        )


async def stream_adk_turn(
    runner: InMemoryRunner, user_id: str, session_id: str, user_input: str
) -> AsyncIterator[dict[str, Any]]:
    """Stream normalized token and tool events for one ADK user turn."""
    await _ensure_adk_session(runner, user_id, session_id)

    content = types.Content(role="user", parts=[types.Part.from_text(text=user_input)])
    run_config = RunConfig(
        streaming_mode=StreamingMode.SSE,
        tool_thread_pool_config=ToolThreadPoolConfig(max_workers=4),
    )
    seen_tool_calls: set[str] = set()
    streamed_text = False

    async for event in runner.run_async(
        user_id=user_id,
        session_id=session_id,
        new_message=content,
        run_config=run_config,
    ):
        custom_meta = getattr(event, "custom_metadata", None) or {}
        if "wf_event" in custom_meta:
            yield custom_meta["wf_event"]
            continue

        parts = event.content.parts if event.content and event.content.parts else []
        for part in parts:
            function_call = getattr(part, "function_call", None)
            if function_call and not event.partial:
                call_id = getattr(function_call, "id", None) or (
                    f"{function_call.name}:{function_call.args}"
                )
                if call_id not in seen_tool_calls:
                    seen_tool_calls.add(call_id)
                    yield {
                        "type": "tool_call",
                        "name": function_call.name,
                        "args": dict(function_call.args or {}),
                    }

            function_response = getattr(part, "function_response", None)
            if function_response:
                yield {
                    "type": "tool_result",
                    "name": function_response.name,
                    "result": function_response.response,
                }

            text = getattr(part, "text", None)
            if not text or getattr(part, "thought", False):
                continue

            if event.partial:
                streamed_text = True
                yield {"type": "token", "text": text}
            elif event.is_final_response() and not streamed_text:
                yield {"type": "token", "text": text}


async def _run_adk_turn(
    runner: InMemoryRunner, user_id: str, session_id: str, user_input: str
) -> str:
    await _ensure_adk_session(runner, user_id, session_id)

    content = types.Content(role="user", parts=[types.Part.from_text(text=user_input)])
    final_parts: list[str] = []
    async for event in runner.run_async(
        user_id=user_id, session_id=session_id, new_message=content
    ):
        if event.is_final_response() and event.content and event.content.parts:
            for part in event.content.parts:
                if getattr(part, "text", None):
                    final_parts.append(part.text)
    return "\n".join(final_parts).strip()


def run_adk_cli(query: str | None = None) -> int:
    """Run the Google ADK email agent in single-query or interactive CLI mode."""
    runner = InMemoryRunner(agent=root_agent, app_name="email_agent")
    user_id = "local_user"
    session_id = "adk_cli_session"

    if query:
        reply = asyncio.run(_run_adk_turn(runner, user_id, session_id, query))
        print(reply)
        return 0

    print("Running Email Agent with Google ADK (type 'exit' or 'quit' to stop).\n")
    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            break
        reply = asyncio.run(_run_adk_turn(runner, user_id, session_id, user_input))
        print(f"\nAgent (ADK): {reply}\n")
    return 0
