"""Async client and SSE stream normalizer for an external Langflow server."""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from typing import Any

import httpx

DEFAULT_LANGFLOW_URL = "http://127.0.0.1:7860"


def get_langflow_base_url(override: str | None = None) -> str:
    """Return the configured Langflow base URL without a trailing slash."""
    raw = (override or "").strip() or os.getenv("LANGFLOW_BASE_URL", DEFAULT_LANGFLOW_URL).strip()
    return (raw or DEFAULT_LANGFLOW_URL).rstrip("/")


def _langflow_headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    api_key = os.getenv("LANGFLOW_API_KEY", "").strip()
    if api_key:
        headers["x-api-key"] = api_key
    return headers


async def _resolve_langflow_headers(
    client: httpx.AsyncClient, base_url: str | None = None
) -> dict[str, str]:
    headers = _langflow_headers()
    if "x-api-key" in headers:
        return headers
    try:
        resp = await client.get(f"{get_langflow_base_url(base_url)}/api/v1/auto_login")
        if resp.is_success:
            token = resp.json().get("access_token")
            if token:
                headers["Authorization"] = f"Bearer {token}"
    except Exception:
        pass
    return headers


def _extract_final_text(payload: dict[str, Any]) -> str:
    """Extract final text from a non-streamed or 'end' Langflow response payload."""
    outputs = payload.get("outputs") or []
    for outer in outputs:
        for inner in outer.get("outputs") or []:
            results = inner.get("results") or {}
            msg = results.get("message") or {}
            if isinstance(msg, dict) and msg.get("text"):
                return str(msg["text"])
            artifacts = inner.get("artifacts") or {}
            if isinstance(artifacts, dict) and artifacts.get("message"):
                return str(artifacts["message"])
    return ""


async def list_langflow_flows(
    base_url: str | None = None,
    *,
    include_starter: bool = False,
) -> dict[str, Any]:
    """Fetch available flows from the local/remote Langflow server."""
    root = get_langflow_base_url(base_url)
    url = f"{root}/api/v1/flows/"
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            headers = await _resolve_langflow_headers(client, base_url)
            starter_ids: set[str] = set()
            if not include_starter:
                try:
                    proj_resp = await client.get(f"{root}/api/v1/projects/", headers=headers)
                    if proj_resp.is_success and isinstance(proj_resp.json(), list):
                        starter_ids = {
                            str(p.get("id"))
                            for p in proj_resp.json()
                            if "starter" in str(p.get("name", "")).lower() and p.get("id")
                        }
                except Exception:
                    starter_ids = set()

            resp = await client.get(url, headers=headers)
        if not resp.is_success:
            return {
                "status": "error",
                "detail": f"Langflow returned HTTP {resp.status_code}",
                "flows": [],
            }
        raw_items = resp.json()
        if not isinstance(raw_items, list):
            raw_items = raw_items.get("flows", []) if isinstance(raw_items, dict) else []
        flows = [
            {
                "id": str(item.get("id", "")),
                "name": str(item.get("name") or item.get("id") or "Untitled Flow"),
                "description": str(item.get("description") or ""),
            }
            for item in raw_items
            if item.get("id")
            and not item.get("is_component", False)
            and (
                include_starter
                or (
                    str(item.get("folder_id") or "") not in starter_ids
                    and str(item.get("project_id") or "") not in starter_ids
                )
            )
        ]
        return {"status": "ok", "flows": flows}
    except Exception as exc:
        return {"status": "offline", "detail": str(exc), "flows": []}


async def stream_langflow_turn(
    *,
    flow_id: str,
    user_input: str,
    session_id: str,
    base_url: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run one turn against a Langflow flow with streaming enabled and yield token events."""
    clean_flow = flow_id.strip()
    if not clean_flow:
        raise ValueError("Langflow flow_id must not be empty.")

    url = f"{get_langflow_base_url(base_url)}/api/v1/run/{clean_flow}"
    body = {
        "input_value": user_input,
        "output_type": "chat",
        "input_type": "chat",
        "session_id": session_id,
    }

    streamed_any = False
    async with httpx.AsyncClient(timeout=90.0) as client:
        headers = await _resolve_langflow_headers(client, base_url)
        async with client.stream(
            "POST",
            url,
            params={"stream": "true"},
            headers=headers,
            json=body,
        ) as resp:
            if not resp.is_success:
                err_text = (await resp.aread()).decode("utf-8", errors="replace")[:300]
                raise RuntimeError(
                    f"Langflow returned HTTP {resp.status_code}: {err_text}"
                )

            async for line in resp.aiter_lines():
                raw = line.strip()
                if not raw or raw.startswith("event:") or raw.startswith(":"):
                    continue
                if raw.startswith("data:"):
                    raw = raw[5:].strip()
                try:
                    event_obj = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                ev_name = event_obj.get("event")
                ev_data = event_obj.get("data") or {}

                if ev_name == "token" and isinstance(ev_data, dict):
                    chunk = ev_data.get("chunk")
                    if chunk:
                        streamed_any = True
                        yield {"type": "token", "text": str(chunk)}
                elif ev_name == "error":
                    msg = (
                        ev_data.get("error")
                        if isinstance(ev_data, dict)
                        else str(ev_data)
                    )
                    raise RuntimeError(str(msg or "Langflow streaming error"))
                elif ev_name == "end" and not streamed_any and isinstance(ev_data, dict):
                    result_payload = ev_data.get("result") or ev_data
                    fallback_text = _extract_final_text(result_payload)
                    if fallback_text:
                        streamed_any = True
                        yield {"type": "token", "text": fallback_text}
                elif not ev_name and not streamed_any and "outputs" in event_obj:
                    fallback_text = _extract_final_text(event_obj)
                    if fallback_text:
                        streamed_any = True
                        yield {"type": "token", "text": fallback_text}
