"""LangGraph implementation of single-agent and multi-node conditional workflows."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any, Callable

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from shared.config import (
    EMAIL_AGENT_INSTRUCTION,
    EMAIL_TOOLS,
    get_model_name,
    load_project_env,
)
from shared.tools_registry import ToolRegistry
from shared.workflow import END_NODE, WorkflowEdgeSpec, WorkflowNodeSpec, WorkflowSpec, evaluate_route


def _extract_text(content: Any) -> str:
    """Normalize LangChain message content (string or content blocks) to plain text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
        return "\n".join(parts).strip()
    return str(content)


def _extract_stream_text(content: Any) -> str:
    """Extract raw text from a streamed LangChain message chunk without stripping."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type", "text") == "text" and "text" in item:
                parts.append(str(item["text"]))
        return "".join(parts)
    return ""


def _parse_tool_result(content: Any) -> Any:
    """Parse JSON tool output when possible, otherwise return as-is."""
    if isinstance(content, str):
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return content
    return content


def _compile_single_node_graph(
    *,
    llm: Any,
    instruction: str,
    tools: list[Any],
    checkpointer: Any | None = None,
):
    llm_with_tools = llm.bind_tools(tools) if tools else llm

    def call_model(state: MessagesState) -> dict[str, list[Any]]:
        messages: list[Any] = [SystemMessage(content=instruction), *state["messages"]]
        # Gemini rejects requests ending with a model (AIMessage) turn. When a
        # multi-node workflow hands off from node A to node B, append a user-role
        # continuation cue so the final request turn is always user/tool-response.
        if messages and isinstance(messages[-1], AIMessage):
            messages.append(
                HumanMessage(
                    content=(
                        "Proceed with your assigned step based on the user request "
                        "and the previous step output above."
                    )
                )
            )
        response = llm_with_tools.invoke(messages)
        return {"messages": [response]}

    builder = StateGraph(MessagesState)
    builder.add_node("agent", call_model)
    if tools:
        builder.add_node("tools", ToolNode(tools))
        builder.set_entry_point("agent")
        builder.add_conditional_edges("agent", tools_condition)
        builder.add_edge("tools", "agent")
    else:
        builder.set_entry_point("agent")
        builder.set_finish_point("agent")

    return builder.compile(checkpointer=checkpointer)


def build_langgraph_agent(
    model: Any | None = None,
    checkpointer: Any | None = None,
    instruction: str = EMAIL_AGENT_INSTRUCTION,
    tools: list[Any] | None = None,
    model_name: str | None = None,
):
    """Build and compile a single-node ReAct LangGraph StateGraph."""
    load_project_env()
    active_tools = list(EMAIL_TOOLS if tools is None else tools)
    llm = model or ChatGoogleGenerativeAI(model=model_name or get_model_name())
    return _compile_single_node_graph(
        llm=llm,
        instruction=instruction,
        tools=active_tools,
        checkpointer=checkpointer or MemorySaver(),
    )


def _default_lg_route_judge(model_name: str) -> Callable[[str, str, list[WorkflowEdgeSpec]], str | None]:
    def _judge(user_query: str, node_output: str, edges: list[WorkflowEdgeSpec]) -> str | None:
        llm = ChatGoogleGenerativeAI(model=model_name)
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
            resp = llm.invoke([HumanMessage(content=prompt)])
            text = _extract_text(resp.content)
            for edge in edges:
                if edge.target in text:
                    return edge.target
        except Exception:
            return None
        return None

    return _judge


def build_langgraph_workflow(
    workflow: WorkflowSpec,
    tool_registry: ToolRegistry,
    *,
    default_model: str | None = None,
    model_factory: Callable[[WorkflowNodeSpec], Any] | None = None,
    route_judge: Callable[[str, str, list[WorkflowEdgeSpec]], str | None] | None = None,
    checkpointer: Any | None = None,
):
    """Compile a declarative multi-node conditional WorkflowSpec into a LangGraph StateGraph."""
    load_project_env()
    fallback_model = default_model or get_model_name()
    judge = route_judge or _default_lg_route_judge(fallback_model)

    parent = StateGraph(MessagesState)
    for node in workflow.nodes:
        node_llm = (
            model_factory(node)
            if model_factory is not None
            else ChatGoogleGenerativeAI(model=node.model or fallback_model)
        )
        node_tools = tool_registry.resolve(node.tools)
        subgraph = _compile_single_node_graph(
            llm=node_llm,
            instruction=node.instruction,
            tools=node_tools,
            checkpointer=None,
        )
        parent.add_node(node.id, subgraph)

    parent.set_entry_point(workflow.entry_node)

    for node in workflow.nodes:
        outgoing = workflow.outgoing_edges(node.id)
        if not outgoing:
            parent.add_edge(node.id, END)
            continue

        path_map: dict[str, str] = {END_NODE: END}
        for edge in outgoing:
            path_map[edge.target] = END if edge.target == END_NODE else edge.target

        def _make_router(out_edges: list[WorkflowEdgeSpec]):
            def _route(state: MessagesState) -> str:
                messages = state.get("messages", [])
                last_ai = ""
                first_human = ""
                for msg in messages:
                    if isinstance(msg, HumanMessage) and not first_human:
                        first_human = _extract_text(msg.content)
                for msg in reversed(messages):
                    if isinstance(msg, AIMessage) and not msg.tool_calls:
                        last_ai = _extract_text(msg.content)
                        break
                target, _ = evaluate_route(
                    last_ai, out_edges, user_query=first_human, llm_judge=judge
                )
                return target

            return _route

        parent.add_conditional_edges(node.id, _make_router(outgoing), path_map)

    return parent.compile(checkpointer=checkpointer or MemorySaver())


def run_langgraph_turn(
    graph: Any,
    user_input: str,
    thread_id: str = "cli-session",
) -> str:
    """Run one user turn through the compiled LangGraph agent and return its reply."""
    result = graph.invoke(
        {"messages": [HumanMessage(content=user_input)]},
        config={"configurable": {"thread_id": thread_id}},
    )
    for msg in reversed(result.get("messages", [])):
        if isinstance(msg, AIMessage) and not msg.tool_calls:
            return _extract_text(msg.content)
    return ""


async def stream_langgraph_turn(
    graph: Any,
    user_input: str,
    thread_id: str = "cli-session",
    workflow: WorkflowSpec | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Stream normalized token, tool, node, and routing events for a LangGraph turn."""
    seen_tool_calls: set[str] = set()
    active_node_id: str | None = None
    router_buffers: dict[str, list[str]] = {}
    emitted_llm_text = False
    max_hops = workflow.max_hops if workflow and workflow.mode == "workflow" else 8
    config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": max(15, max_hops * 6),
    }

    async for namespace, mode, data in graph.astream(
        {"messages": [HumanMessage(content=user_input)]},
        config=config,
        stream_mode=["messages", "updates"],
        subgraphs=True,
    ):
        top_node_id = namespace[0].split(":")[0] if namespace else None

        if mode == "updates" and not namespace and isinstance(data, dict) and workflow and workflow.mode == "workflow":
            for finished_id, state_update in data.items():
                node_spec = workflow.get_node(finished_id)
                if node_spec is None:
                    continue
                msgs = state_update.get("messages", []) if isinstance(state_update, dict) else []
                last_text = ""
                for m in reversed(msgs):
                    if isinstance(m, AIMessage) and not m.tool_calls:
                        last_text = _extract_text(m.content)
                        break
                outgoing = workflow.outgoing_edges(finished_id)
                target, reason = evaluate_route(last_text, outgoing, user_query=user_input)
                summary = "".join(router_buffers.get(finished_id, [])).strip() or last_text
                yield {
                    "type": "route",
                    "source": finished_id,
                    "source_name": node_spec.name,
                    "target": target,
                    "reason": reason,
                    "summary": summary[:220] if node_spec.kind == "router" else "",
                }
            continue

        if mode != "messages":
            continue

        chunk, metadata = data
        if top_node_id and top_node_id != active_node_id and workflow and workflow.mode == "workflow":
            active_node_id = top_node_id
            node_spec = workflow.get_node(top_node_id)
            if node_spec is not None:
                if emitted_llm_text and node_spec.kind != "router":
                    yield {"type": "token", "text": "\n\n"}
                yield {
                    "type": "node_start",
                    "node_id": node_spec.id,
                    "node_name": node_spec.name,
                    "node_kind": node_spec.kind,
                    "model": node_spec.model,
                }

        meta_node = metadata.get("langgraph_node") if isinstance(metadata, dict) else None
        node_spec = workflow.get_node(top_node_id) if (workflow and top_node_id) else None
        is_router_node = node_spec is not None and node_spec.kind == "router"

        if isinstance(chunk, ToolMessage) or meta_node == "tools":
            yield {
                "type": "tool_result",
                "name": getattr(chunk, "name", "tool") or "tool",
                "result": _parse_tool_result(getattr(chunk, "content", "")),
            }
            continue

        if isinstance(chunk, AIMessage):
            for tool_call in getattr(chunk, "tool_calls", None) or []:
                name = tool_call.get("name")
                if not name:
                    continue
                call_id = tool_call.get("id") or f"{name}:{tool_call.get('args')}"
                if call_id not in seen_tool_calls:
                    seen_tool_calls.add(call_id)
                    yield {
                        "type": "tool_call",
                        "name": name,
                        "args": dict(tool_call.get("args") or {}),
                    }

            text = _extract_stream_text(chunk.content)
            if text:
                if is_router_node and top_node_id:
                    router_buffers.setdefault(top_node_id, []).append(text)
                else:
                    emitted_llm_text = True
                    yield {"type": "token", "text": text}
