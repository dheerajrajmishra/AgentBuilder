"""CLI runner helper for the LangGraph email assistant."""

from __future__ import annotations

from .agent import build_langgraph_agent, run_langgraph_turn


def run_langgraph_cli(query: str | None = None) -> int:
    """Run the LangGraph email agent in single-query or interactive CLI mode."""
    graph = build_langgraph_agent()
    thread_id = "langgraph_cli_session"

    if query:
        reply = run_langgraph_turn(graph, query, thread_id=thread_id)
        print(reply)
        return 0

    print("Running Email Agent with LangGraph (type 'exit' or 'quit' to stop).\n")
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
        reply = run_langgraph_turn(graph, user_input, thread_id=thread_id)
        print(f"\nAgent (LangGraph): {reply}\n")
    return 0
