"""Google ADK multi-node conditional workflow compiler."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any, Callable

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.agents.llm_agent import Agent
from google.adk.events import Event
from google.genai import types
from pydantic import ConfigDict

from shared.agents import AgentSpec
from shared.tools_registry import ToolRegistry
from shared.workflow import END_NODE, WorkflowEdgeSpec, WorkflowSpec, evaluate_route


def _extract_user_query(ctx: InvocationContext) -> str:
    if getattr(ctx, "user_content", None) and ctx.user_content.parts:
        return "".join(getattr(p, "text", "") or "" for p in ctx.user_content.parts)
    return ""


def _default_adk_route_judge(model_name: str) -> Callable[[str, str, list[WorkflowEdgeSpec]], str | None]:
    def _judge(user_query: str, node_output: str, edges: list[WorkflowEdgeSpec]) -> str | None:
        from google import genai

        options = "\n".join(
            f"- target={e.target}: {e.condition_value or e.label or e.target}"
            for e in edges
        )
        prompt = (
            "Choose the single best target ID for the next workflow step.\n"
            f"User query: {user_query}\n"
            f"Previous node output: {node_output}\n"
            f"Options:\n{options}\n"
            "Reply ONLY with the exact target ID."
        )
        try:
            client = genai.Client()
            resp = client.models.generate_content(model=model_name, contents=prompt)
            text = (resp.text or "").strip()
            for edge in edges:
                if edge.target in text:
                    return edge.target
        except Exception:
            return None
        return None

    return _judge


class WorkflowOrchestratorAgent(BaseAgent):
    """ADK BaseAgent executing a declarative multi-node conditional WorkflowSpec."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    workflow_spec: WorkflowSpec
    node_agents: dict[str, BaseAgent]
    route_judge: Callable[[str, str, list[WorkflowEdgeSpec]], str | None] | None = None

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        current_id = self.workflow_spec.entry_node
        user_query = _extract_user_query(ctx)
        hops = 0
        emitted_llm_text = False

        while current_id != END_NODE and hops < self.workflow_spec.max_hops:
            node = self.workflow_spec.get_node(current_id)
            sub_agent = self.node_agents.get(current_id)
            if node is None or sub_agent is None:
                break

            hops += 1
            yield Event(
                author=self.name,
                custom_metadata={
                    "wf_event": {
                        "type": "node_start",
                        "node_id": node.id,
                        "node_name": node.name,
                        "node_kind": node.kind,
                        "model": node.model,
                    }
                },
            )

            if emitted_llm_text and node.kind != "router":
                yield Event(
                    author=self.name,
                    custom_metadata={"wf_event": {"type": "token", "text": "\n\n"}},
                )

            last_text_parts: list[str] = []
            async for ev in sub_agent.run_async(ctx):
                if ev.content and ev.content.parts and not ev.partial:
                    for part in ev.content.parts:
                        if getattr(part, "text", None) and not getattr(part, "thought", False):
                            last_text_parts.append(part.text)
                if node.kind == "router":
                    # Suppress router's internal classification text from the user bubble,
                    # while keeping any tool calls/responses visible.
                    if ev.content and ev.content.parts:
                        has_tools = any(
                            getattr(p, "function_call", None)
                            or getattr(p, "function_response", None)
                            for p in ev.content.parts
                        )
                        if has_tools:
                            yield ev
                    continue

                if ev.content and ev.content.parts and any(
                    getattr(p, "text", None) and not getattr(p, "thought", False)
                    for p in ev.content.parts
                ):
                    emitted_llm_text = True
                yield ev

            node_output = "\n".join(last_text_parts).strip()
            outgoing = self.workflow_spec.outgoing_edges(node.id)
            next_id, reason = evaluate_route(
                node_output,
                outgoing,
                user_query=user_query,
                llm_judge=self.route_judge,
            )

            yield Event(
                author=self.name,
                custom_metadata={
                    "wf_event": {
                        "type": "route",
                        "source": node.id,
                        "source_name": node.name,
                        "target": next_id,
                        "reason": reason,
                        "summary": node_output[:220] if node.kind == "router" else "",
                    }
                },
            )
            current_id = next_id

        if not emitted_llm_text:
            yield Event(
                author=self.name,
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Workflow completed.")],
                ),
            )


def build_adk_agent_from_spec(
    spec: AgentSpec, tool_registry: ToolRegistry
) -> BaseAgent:
    """Build either a single ADK Agent or a multi-node WorkflowOrchestratorAgent."""
    if spec.workflow.mode != "workflow":
        return Agent(
            model=spec.model,
            name=spec.id,
            description=spec.description,
            instruction=spec.instruction,
            tools=spec.resolve_tools(tool_registry),
        )

    node_agents: dict[str, Agent] = {}
    for node in spec.workflow.nodes:
        node_agents[node.id] = Agent(
            model=node.model or spec.model,
            name=f"{spec.id}_{node.id}",
            description=node.name,
            instruction=node.instruction,
            tools=tool_registry.resolve(node.tools),
        )

    return WorkflowOrchestratorAgent(
        name=spec.id,
        description=spec.description,
        sub_agents=list(node_agents.values()),
        workflow_spec=spec.workflow,
        node_agents=node_agents,
        route_judge=_default_adk_route_judge(spec.model),
    )
