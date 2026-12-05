# Email Assistant Agent (Google ADK + LangGraph)

A personal email assistant with **separate `adk/` and `langraph/` agent implementations** sharing one set of mailbox tools and configuration in `shared/`.

## Project Structure

- `adk/` — **Google ADK** implementation (`agent.py`, `runner.py`, `workflow.py`, `__init__.py`).
- `langraph/` — **LangGraph** implementation (`agent.py`, `runner.py`, `__init__.py`) supporting ReAct and multi-node conditional `StateGraph` workflows.
- `ui/` — **Agent & Workflow Studio UI** (`server.py` + `static/` frontend with visual node/edge workflow builder, framework & model picker, custom REST API tool builder, side-by-side panes, and SSE streaming).
- `shared/` — Shared configuration (`config.py`), JSON-persisted agent & workflow registry (`agents.py`, `workflow.py`), dynamic API tool registry (`tools_registry.py`), and mailbox tools (`mailbox.py`).
- `data/` — Sample inbox (`sample_inbox.json`) plus JSON persistence for drafts (`drafts.json`), custom agents (`custom_agents.json`), and custom API tools (`custom_tools.json`).
- `data/sample_inbox.json` — Sample email threads for testing.
- `tests/` — Unit tests for mailbox tools, ADK wiring, LangGraph execution, and CLI launcher.
- `.env` — Environment config (`GOOGLE_API_KEY`, optional `GEMINI_MODEL`).
- `run_agent.py` — Unified CLI launcher to run via ADK or LangGraph.

## Setup

1. Activate the virtual environment:
   ```powershell
   .venv\Scripts\Activate.ps1
   ```
2. Set your Gemini API key in `.env` at the project root:
   ```env
   GOOGLE_GENAI_USE_VERTEXAI=FALSE
   GOOGLE_API_KEY=your_actual_api_key_here
   ```

## Run the Agent (ADK or LangGraph)

Run from the repository root (`d:\GravityProjects\AgenticBot`):

- **Streaming Web UI (`ui/` — recommended, supports both ADK and LangGraph with SSE):**
  ```powershell
  python run_agent.py --backend ui
  # or directly:
  python -m ui.server
  ```
  Then open `http://127.0.0.1:8080`.
- **Interactive launcher (choose ADK CLI, ADK Web UI, LangGraph, or Streaming UI):**
  ```powershell
  python run_agent.py
  ```
- **Run with Google ADK:**
  ```powershell
  python run_agent.py --backend adk
  python run_agent.py --backend adk --ui web
  # or directly via ADK CLI:
  adk web adk
  adk run adk
  ```
- **Run with LangGraph:**
  ```powershell
  python run_agent.py --backend langgraph
  ```
- **One-shot query mode (either backend):**
  ```powershell
  python run_agent.py --backend langgraph --query "What unread emails do I have?"
  python run_agent.py --backend adk --query "What unread emails do I have?"
  ```

## Run Tests

```powershell
pytest -v
```
