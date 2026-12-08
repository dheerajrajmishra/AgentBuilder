"""FastAPI + SSE streaming web UI server with Guardrails, Evals, Workflow Linter & API Tools."""

from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Literal

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from google.adk.runners import InMemoryRunner
from pydantic import BaseModel, Field

from adk.runner import stream_adk_turn
from adk.workflow import build_adk_agent_from_spec
from langraph.agent import (
    build_langgraph_agent,
    build_langgraph_workflow,
    stream_langgraph_turn,
)
from shared.agents import AgentRegistry, AgentSpec, BackendType
from shared.analytics_tools import _exports_dir
from shared.config import ENV_FILE, PROJECT_ROOT, get_model_name, load_project_env
from shared.evals import EvalRegistry, run_eval_suite
from shared.guardrails import validate_agent_response, validate_user_prompt
from shared.langflow_client import list_langflow_flows, stream_langflow_turn
from shared.tools_registry import ToolRegistry
from shared.workflow import WorkflowSpec, validate_workflow

STATIC_DIR = Path(__file__).resolve().parent / "static"

AVAILABLE_MODELS: list[dict[str, str]] = [
    {"id": "gemini-3.5-flash-lite", "label": "gemini-3.5-flash-lite (Recommended)"},
    {"id": "gemini-flash-lite-latest", "label": "gemini-flash-lite-latest"},
    {"id": "gemini-3.1-flash-lite", "label": "gemini-3.1-flash-lite"},
    {"id": "gemini-3-flash-preview", "label": "gemini-3-flash-preview"},
    {"id": "gemini-3.5-flash", "label": "gemini-3.5-flash"},
]


class ChatRequest(BaseModel):
    """Payload for a streaming chat turn."""

    message: str = Field(..., min_length=1)
    backend: Literal["adk", "langgraph", "langflow"] | None = None
    agent_id: str = "data_analyst_workflow"
    session_id: str | None = None


class AgentPayload(BaseModel):
    """Payload for creating or updating an agent (simple, workflow, or Langflow)."""

    name: str = Field(..., min_length=1, max_length=60)
    description: str = ""
    instruction: str = ""
    backend: BackendType = "adk"
    model: str | None = None
    tools: list[str] | None = None
    workflow: dict[str, Any] | None = None
    langflow_flow_id: str = ""
    langflow_url: str = ""


class ValidateWorkflowRequest(BaseModel):
    """Payload for static workflow graph validation."""

    workflow: dict[str, Any]


class CreateApiToolRequest(BaseModel):
    """Payload for registering a new custom HTTP API tool."""

    name: str = Field(..., min_length=1, max_length=48)
    description: str = ""
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    url: str = Field(..., min_length=8)
    headers: dict[str, str] = Field(default_factory=dict)
    params: list[dict[str, Any]] = Field(default_factory=list)
    timeout_seconds: float = 15.0


class TestApiToolRequest(BaseModel):
    """Payload for testing a registered custom API tool."""

    args: dict[str, Any] = Field(default_factory=dict)


class CreateEvalCaseRequest(BaseModel):
    """Payload for creating a custom agent evaluation case."""

    name: str = Field(..., min_length=1, max_length=80)
    prompt: str = Field(..., min_length=1)
    expected_tools: list[str] = Field(default_factory=list)
    expected_contains: list[str] = Field(default_factory=list)
    forbidden_contains: list[str] = Field(default_factory=list)
    expected_route: str = ""


class RunEvalRequest(BaseModel):
    """Payload for running an evaluation suite against an agent."""

    agent_id: str = "data_analyst_workflow"
    backend: Literal["adk", "langgraph", "langflow"] | None = None
    case_ids: list[str] | None = None


class AppointmentBookingRequest(BaseModel):
    """Payload for the built-in local store-visit appointment demo API."""

    name: str = Field(..., min_length=1)
    mobile: str = Field(..., min_length=6)
    email: str = Field(..., min_length=3)
    pincode: str = Field(..., min_length=4)
    date: str = Field(..., min_length=4)
    time: str = Field(..., min_length=2)


def _appointments_path() -> Path:
    override = os.getenv("AGENTICBOT_APPOINTMENTS_PATH", "").strip()
    return Path(override) if override else (PROJECT_ROOT / "data" / "appointments.json")


def _sse_event(event_name: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event_name}\ndata: {payload}\n\n"


def _has_configured_credentials() -> bool:
    load_project_env()
    if os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "FALSE").strip().upper() == "TRUE":
        return True
    key = os.getenv("GOOGLE_API_KEY", "").strip()
    return bool(key and key != "your_gemini_api_key_here")


def _model_choices() -> list[dict[str, str]]:
    default_id = get_model_name()
    choices = list(AVAILABLE_MODELS)
    if all(m["id"] != default_id for m in choices):
        choices.insert(0, {"id": default_id, "label": f"{default_id} (Configured)"})
    return choices


def create_app(
    adk_runner: InMemoryRunner | None = None,
    langgraph_graph: Any | None = None,
    registry: AgentRegistry | None = None,
    tool_registry: ToolRegistry | None = None,
    eval_registry: EvalRegistry | None = None,
) -> FastAPI:
    """Create the FastAPI application serving the multi-agent studio, evals, and streaming UI."""
    app = FastAPI(title="Email Assistant Agentic Studio", version="4.0.0")
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    active_tool_registry = tool_registry or (
        registry.tool_registry if registry is not None else ToolRegistry()
    )
    agent_registry = registry or AgentRegistry(tool_registry=active_tool_registry)
    active_eval_registry = eval_registry or EvalRegistry()

    adk_runners: dict[tuple[str, str], InMemoryRunner] = {}
    langgraph_graphs: dict[tuple[str, str], Any] = {}
    using_custom_adk = adk_runner is not None
    using_custom_lg = langgraph_graph is not None

    def _invalidate_cache(agent_id: str | None = None) -> None:
        if agent_id is None:
            adk_runners.clear()
            langgraph_graphs.clear()
            return
        for key in [k for k in adk_runners if k[0] == agent_id]:
            adk_runners.pop(key, None)
        for key in [k for k in langgraph_graphs if k[0] == agent_id]:
            langgraph_graphs.pop(key, None)

    def get_adk_runner(spec: AgentSpec) -> InMemoryRunner:
        if adk_runner is not None:
            return adk_runner
        cache_key = (spec.id, "adk")
        if cache_key not in adk_runners:
            load_project_env()
            built_agent = build_adk_agent_from_spec(spec, active_tool_registry)
            adk_runners[cache_key] = InMemoryRunner(
                agent=built_agent, app_name=spec.id
            )
        return adk_runners[cache_key]

    def get_langgraph_graph(spec: AgentSpec) -> Any:
        if langgraph_graph is not None:
            return langgraph_graph
        cache_key = (spec.id, "langgraph")
        if cache_key not in langgraph_graphs:
            if spec.workflow.mode == "workflow":
                langgraph_graphs[cache_key] = build_langgraph_workflow(
                    spec.workflow,
                    active_tool_registry,
                    default_model=spec.model,
                )
            else:
                langgraph_graphs[cache_key] = build_langgraph_agent(
                    instruction=spec.instruction,
                    tools=spec.resolve_tools(active_tool_registry),
                    model_name=spec.model,
                )
        return langgraph_graphs[cache_key]

    def _make_turn_stream(
        spec: AgentSpec, backend: BackendType, prompt: str, session_id: str
    ) -> AsyncIterator[dict[str, Any]]:
        if backend == "langflow":
            return stream_langflow_turn(
                flow_id=spec.langflow_flow_id,
                user_input=prompt,
                session_id=session_id,
                base_url=spec.langflow_url or None,
            )
        if backend == "adk":
            runner = get_adk_runner(spec)
            return stream_adk_turn(
                runner,
                user_id="ui_user",
                session_id=session_id,
                user_input=prompt,
            )
        graph = get_langgraph_graph(spec)
        return stream_langgraph_turn(
            graph,
            user_input=prompt,
            thread_id=session_id,
            workflow=spec.workflow if not using_custom_lg else None,
        )

    def _assert_live_creds(backend: BackendType) -> None:
        if backend == "langflow":
            return
        requires_live_creds = (
            (backend == "adk" and not using_custom_adk)
            or (backend == "langgraph" and not using_custom_lg)
        )
        if requires_live_creds and not _has_configured_credentials():
            raise HTTPException(
                status_code=503,
                detail=f"Missing Gemini API key. Set GOOGLE_API_KEY in {ENV_FILE}.",
            )

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "model": get_model_name(),
            "backends": ["adk", "langgraph", "langflow"],
            "agent_count": len(agent_registry.list_agents()),
            "tool_count": len(active_tool_registry.list_tools()),
            "eval_case_count": len(active_eval_registry.list_cases()),
            "configured": _has_configured_credentials(),
        }

    @app.get("/api/models")
    async def list_models() -> dict[str, Any]:
        return {
            "models": _model_choices(),
            "default_model": get_model_name(),
        }

    @app.get("/api/tools")
    async def list_tools() -> dict[str, Any]:
        return {"tools": active_tool_registry.list_tools()}

    @app.post("/api/tools", status_code=201)
    async def create_tool(req: CreateApiToolRequest) -> dict[str, Any]:
        try:
            spec = active_tool_registry.create_api_tool(req.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        _invalidate_cache()
        return {"tool": spec.to_dict()}

    @app.delete("/api/tools/{tool_name}")
    async def delete_tool(tool_name: str) -> dict[str, Any]:
        try:
            removed = active_tool_registry.delete_api_tool(tool_name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not removed:
            raise HTTPException(status_code=404, detail=f"Tool '{tool_name}' not found.")
        _invalidate_cache()
        return {"status": "deleted", "tool": tool_name}

    @app.post("/api/tools/{tool_name}/test")
    async def test_tool(tool_name: str, req: TestApiToolRequest) -> dict[str, Any]:
        try:
            result = active_tool_registry.test_api_tool(tool_name, req.args)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"result": result}

    @app.get("/api/exports/{filename}")
    async def download_export(filename: str, inline: bool = False) -> FileResponse:
        safe_name = Path(filename).name
        lower_name = safe_name.lower()
        if safe_name != filename or not (lower_name.endswith(".xlsx") or lower_name.endswith(".html")):
            raise HTTPException(status_code=400, detail="Invalid export filename.")
        target = _exports_dir() / safe_name
        if not target.exists():
            raise HTTPException(status_code=404, detail="Export file not found.")
        if lower_name.endswith(".html"):
            if inline:
                return FileResponse(target, media_type="text/html; charset=utf-8")
            return FileResponse(
                target,
                media_type="text/html; charset=utf-8",
                filename=safe_name,
            )
        return FileResponse(
            target,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=safe_name,
        )

    @app.get("/api/demo/appointments")
    async def list_demo_appointments() -> dict[str, Any]:
        path = _appointments_path()
        if not path.exists():
            return {"count": 0, "appointments": []}
        with path.open("r", encoding="utf-8") as f:
            items = json.load(f)
        return {"count": len(items), "appointments": items}

    @app.post("/api/demo/appointments", status_code=201)
    async def create_demo_appointment(req: AppointmentBookingRequest) -> dict[str, Any]:
        path = _appointments_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        items: list[dict[str, Any]] = []
        if path.exists():
            with path.open("r", encoding="utf-8") as f:
                items = json.load(f)
        record = {
            "appointment_id": f"APT-{uuid.uuid4().hex[:6].upper()}",
            "status": "confirmed",
            "name": req.name.strip(),
            "mobile": req.mobile.strip(),
            "email": req.email.strip(),
            "pincode": req.pincode.strip(),
            "date": req.date.strip(),
            "time": req.time.strip(),
        }
        items.append(record)
        with path.open("w", encoding="utf-8") as f:
            json.dump(items, f, indent=2, ensure_ascii=False)
        return {"status": "confirmed", "appointment": record}

    @app.post("/api/workflows/validate")
    async def validate_workflow_endpoint(req: ValidateWorkflowRequest) -> dict[str, Any]:
        available = {t["name"] for t in active_tool_registry.list_tools()}
        try:
            wf_spec = WorkflowSpec.from_dict(req.workflow)
        except ValueError as exc:
            return {
                "valid": False,
                "errors": [str(exc)],
                "warnings": [],
                "stats": {"nodes": 0, "edges": 0, "reachable_nodes": 0},
            }
        return validate_workflow(wf_spec, available_tools=available)

    @app.get("/api/langflow/flows")
    async def get_langflow_flows(base_url: str | None = None) -> dict[str, Any]:
        return await list_langflow_flows(base_url=base_url)

    @app.get("/api/agents")
    async def list_agents() -> dict[str, Any]:
        return {
            "agents": [spec.to_dict() for spec in agent_registry.list_agents()],
            "tools": active_tool_registry.list_tools(),
            "models": _model_choices(),
            "default_model": get_model_name(),
            "backends": ["adk", "langgraph", "langflow"],
        }

    @app.post("/api/agents", status_code=201)
    async def create_agent(req: AgentPayload) -> dict[str, Any]:
        if req.workflow and req.workflow.get("mode") == "workflow":
            available = {t["name"] for t in active_tool_registry.list_tools()}
            try:
                wf_check = validate_workflow(
                    WorkflowSpec.from_dict(req.workflow), available_tools=available
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if not wf_check["valid"]:
                raise HTTPException(
                    status_code=400, detail="; ".join(wf_check["errors"])
                )
        try:
            spec = agent_registry.create(
                name=req.name,
                description=req.description,
                instruction=req.instruction,
                backend=req.backend,
                model=req.model,
                tools=req.tools,
                workflow=req.workflow,
                langflow_flow_id=req.langflow_flow_id,
                langflow_url=req.langflow_url,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"agent": spec.to_dict()}

    @app.put("/api/agents/{agent_id}")
    async def update_agent(agent_id: str, req: AgentPayload) -> dict[str, Any]:
        if req.workflow and req.workflow.get("mode") == "workflow":
            available = {t["name"] for t in active_tool_registry.list_tools()}
            try:
                wf_check = validate_workflow(
                    WorkflowSpec.from_dict(req.workflow), available_tools=available
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if not wf_check["valid"]:
                raise HTTPException(
                    status_code=400, detail="; ".join(wf_check["errors"])
                )
        try:
            spec = agent_registry.update(
                agent_id,
                name=req.name,
                description=req.description,
                instruction=req.instruction,
                backend=req.backend,
                model=req.model,
                tools=req.tools,
                workflow=req.workflow,
                langflow_flow_id=req.langflow_flow_id,
                langflow_url=req.langflow_url,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if spec is None:
            raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")
        _invalidate_cache(agent_id)
        return {"agent": spec.to_dict()}

    @app.delete("/api/agents/{agent_id}")
    async def delete_agent(agent_id: str) -> dict[str, Any]:
        try:
            removed = agent_registry.delete(agent_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not removed:
            raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")
        _invalidate_cache(agent_id)
        return {"status": "deleted", "agent_id": agent_id}

    # --- Evaluations & Guardrails ---
    @app.get("/api/evals/cases")
    async def list_eval_cases() -> dict[str, Any]:
        return {"cases": [c.to_dict() for c in active_eval_registry.list_cases()]}

    @app.post("/api/evals/cases", status_code=201)
    async def create_eval_case(req: CreateEvalCaseRequest) -> dict[str, Any]:
        try:
            case = active_eval_registry.create_case(req.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"case": case.to_dict()}

    @app.delete("/api/evals/cases/{case_id}")
    async def delete_eval_case(case_id: str) -> dict[str, Any]:
        try:
            removed = active_eval_registry.delete_case(case_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not removed:
            raise HTTPException(status_code=404, detail=f"Eval case '{case_id}' not found.")
        return {"status": "deleted", "case_id": case_id}

    @app.get("/api/evals/runs")
    async def list_eval_runs() -> dict[str, Any]:
        return {"runs": active_eval_registry.list_runs()}

    @app.post("/api/evals/run")
    async def run_evals(req: RunEvalRequest) -> dict[str, Any]:
        spec = agent_registry.get(req.agent_id)
        if spec is None:
            raise HTTPException(
                status_code=404, detail=f"Agent '{req.agent_id}' not found."
            )
        backend: BackendType = req.backend or spec.backend
        _assert_live_creds(backend)

        all_cases = active_eval_registry.list_cases()
        if req.case_ids:
            wanted = set(req.case_ids)
            selected = [c for c in all_cases if c.id in wanted]
        else:
            selected = all_cases
        if not selected:
            raise HTTPException(status_code=400, detail="No evaluation cases selected.")

        run_record = await run_eval_suite(
            agent_id=spec.id,
            agent_name=spec.name,
            backend=backend,
            cases=selected,
            stream_turn_fn=lambda prompt, sess_id: _make_turn_stream(
                spec, backend, prompt, sess_id
            ),
            eval_registry=active_eval_registry,
        )
        return {"run": run_record}

    @app.post("/api/chat/stream")
    async def chat_stream(req: ChatRequest) -> StreamingResponse:
        prompt = req.message.strip()
        input_report = validate_user_prompt(prompt)
        if not input_report.passed:
            raise HTTPException(
                status_code=400, detail="; ".join(input_report.errors)
            )

        spec = agent_registry.get(req.agent_id)
        if spec is None:
            raise HTTPException(
                status_code=404, detail=f"Agent '{req.agent_id}' not found."
            )

        backend: BackendType = req.backend or spec.backend
        _assert_live_creds(backend)

        session_id = (req.session_id or "").strip() or uuid.uuid4().hex

        async def event_generator() -> AsyncIterator[str]:
            t0 = time.perf_counter()
            tool_calls: list[dict[str, Any]] = []
            tool_results: list[dict[str, Any]] = []
            tokens: list[str] = []

            yield _sse_event(
                "start",
                {
                    "type": "start",
                    "agent_id": spec.id,
                    "agent_name": spec.name,
                    "session_id": session_id,
                    "backend": backend,
                    "workflow_mode": spec.workflow.mode,
                },
            )
            try:
                stream = _make_turn_stream(spec, backend, prompt, session_id)
                async for item in stream:
                    event_type = item.get("type", "token")
                    if event_type == "tool_call":
                        tool_calls.append(item)
                    elif event_type == "tool_result":
                        tool_results.append(item)
                    elif event_type == "token":
                        tokens.append(str(item.get("text", "")))
                    yield _sse_event(event_type, item)
                    if event_type == "tool_result":
                        res_obj = item.get("result")
                        if isinstance(res_obj, dict) and res_obj.get("status") == "success":
                            if isinstance(res_obj.get("chart"), dict):
                                yield _sse_event(
                                    "chart",
                                    {"type": "chart", **res_obj["chart"]},
                                )
                            if isinstance(res_obj.get("charts"), list):
                                for ch in res_obj["charts"]:
                                    if isinstance(ch, dict):
                                        yield _sse_event(
                                            "chart",
                                            {"type": "chart", **ch},
                                        )
                            if isinstance(res_obj.get("export"), dict):
                                yield _sse_event(
                                    "export",
                                    {"type": "export", **res_obj["export"]},
                                )
                            if isinstance(res_obj.get("html_export"), dict):
                                yield _sse_event(
                                    "html_export",
                                    {"type": "html_export", **res_obj["html_export"]},
                                )

                latency_ms = (time.perf_counter() - t0) * 1000.0
                report = validate_agent_response(
                    prompt=prompt,
                    response_text="".join(tokens),
                    tool_calls=tool_calls,
                    tool_results=tool_results,
                    latency_ms=latency_ms,
                    input_report=input_report,
                )
                yield _sse_event(
                    "validation",
                    {"type": "validation", **report.to_dict()},
                )
                yield _sse_event(
                    "done",
                    {
                        "type": "done",
                        "agent_id": spec.id,
                        "session_id": session_id,
                        "backend": backend,
                    },
                )
            except Exception as exc:
                yield _sse_event(
                    "error",
                    {"type": "error", "message": str(exc)},
                )

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app


def run_ui_server(host: str = "127.0.0.1", port: int = 8080) -> int:
    """Start the FastAPI streaming UI server with Uvicorn."""
    load_project_env()
    print(f"Starting Email Assistant Streaming UI at http://{host}:{port}")
    uvicorn.run(create_app(), host=host, port=port)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Email Assistant Web UI.")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind.")
    parser.add_argument("--port", type=int, default=8080, help="Port to listen on.")
    args = parser.parse_args(argv)
    return run_ui_server(host=args.host, port=args.port)


if __name__ == "__main__":
    raise SystemExit(main())
