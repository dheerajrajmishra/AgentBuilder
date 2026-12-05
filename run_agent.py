"""Unified launcher to run the Email Assistant via Google ADK or LangGraph."""

from __future__ import annotations

import argparse
import os
import sys

from shared.config import ENV_FILE, load_project_env


def _ensure_api_key() -> bool:
    load_project_env()
    key = os.getenv("GOOGLE_API_KEY", "").strip()
    use_vertex = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "FALSE").strip().upper() == "TRUE"
    if use_vertex:
        return True
    if not key or key == "your_gemini_api_key_here":
        print(
            f"Missing Gemini API key. Set GOOGLE_API_KEY in {ENV_FILE} "
            "(or set GOOGLE_GENAI_USE_VERTEXAI=TRUE).",
            file=sys.stderr,
        )
        return False
    return True


def _choose_backend_interactive() -> str:
    print("Choose agent backend:")
    print("  1) Google ADK (CLI chat)")
    print("  2) Google ADK Web UI (browser)")
    print("  3) LangGraph (CLI chat)")
    print("  4) Streaming Web UI (custom ui/ folder, ADK + LangGraph)")
    while True:
        choice = input("Enter 1, 2, 3, or 4 [1]: ").strip() or "1"
        if choice == "1":
            return "adk-cli"
        if choice == "2":
            return "adk-web"
        if choice == "3":
            return "langgraph"
        if choice == "4":
            return "ui"
        print("Invalid choice. Please enter 1, 2, 3, or 4.")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the Email Assistant using Google ADK or LangGraph."
    )
    parser.add_argument(
        "--backend",
        choices=["adk", "langgraph", "ui"],
        help="Agent framework backend ('adk', 'langgraph', or 'ui' for streaming Web UI).",
    )
    parser.add_argument(
        "--ui",
        choices=["cli", "web"],
        default="cli",
        help="Interface mode for ADK ('cli' or 'web'). Ignored for LangGraph/UI.",
    )
    parser.add_argument(
        "--query",
        help="Run a single query and exit instead of starting interactive chat.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host for the streaming Web UI server (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8080,
        help="Port for the streaming Web UI server (default: 8080).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.backend is None:
        selection = _choose_backend_interactive()
        if selection == "adk-web":
            from adk.runner import run_adk_web

            return run_adk_web()
        if selection == "ui":
            from ui.server import run_ui_server

            return run_ui_server(host=args.host, port=args.port)
        backend = "adk" if selection == "adk-cli" else "langgraph"
        ui = "cli"
    else:
        backend = args.backend
        ui = args.ui

    if backend == "ui":
        from ui.server import run_ui_server

        return run_ui_server(host=args.host, port=args.port)

    if backend == "adk" and ui == "web":
        from adk.runner import run_adk_web

        return run_adk_web()

    if not _ensure_api_key():
        return 1

    if backend == "adk":
        from adk.runner import run_adk_cli

        return run_adk_cli(args.query)

    from langraph.runner import run_langgraph_cli

    return run_langgraph_cli(args.query)


if __name__ == "__main__":
    raise SystemExit(main())
