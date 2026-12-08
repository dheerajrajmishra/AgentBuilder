"""JSON-persisted registry of built-in mailbox tools and dynamic HTTP API tools."""

from __future__ import annotations

import inspect
import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal
from urllib.parse import quote

import httpx

from shared.analytics_tools import ANALYTICS_TOOLS
from shared.config import EMAIL_TOOLS, PROJECT_ROOT

DEFAULT_CUSTOM_TOOLS_PATH = PROJECT_ROOT / "data" / "custom_tools.json"

ParamType = Literal["string", "integer", "number", "boolean"]
ParamLocation = Literal["path", "query", "body"]
HttpMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]

_TYPE_MAP: dict[str, type[Any]] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
}


def _custom_tools_path(override: Path | None = None) -> Path:
    if override is not None:
        return override
    env_path = os.getenv("AGENTICBOT_TOOLS_PATH", "").strip()
    return Path(env_path) if env_path else DEFAULT_CUSTOM_TOOLS_PATH


def _sanitize_tool_name(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip().lower()).strip("_")
    if not clean or not clean[0].isalpha():
        clean = f"api_{clean}" if clean else f"api_tool_{uuid.uuid4().hex[:6]}"
    return clean[:48]


@dataclass
class ApiParamSpec:
    """Single input parameter definition for a custom HTTP API tool."""

    name: str
    type: ParamType = "string"
    description: str = ""
    required: bool = True
    location: ParamLocation = "query"
    default: Any = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ApiParamSpec":
        clean_name = re.sub(r"[^a-zA-Z0-9_]+", "_", str(raw.get("name", "")).strip()).strip("_")
        if not clean_name or not clean_name[0].isalpha():
            raise ValueError(f"Invalid parameter name: '{raw.get('name', '')}'.")
        p_type = str(raw.get("type", "string")).lower()
        if p_type not in _TYPE_MAP:
            p_type = "string"
        loc = str(raw.get("location", "query")).lower()
        if loc not in {"path", "query", "body"}:
            loc = "query"
        return cls(
            name=clean_name,
            type=p_type,  # type: ignore[arg-type]
            description=str(raw.get("description", "")).strip(),
            required=bool(raw.get("required", True)),
            location=loc,  # type: ignore[arg-type]
            default=raw.get("default"),
        )


@dataclass
class ApiToolSpec:
    """JSON-serializable specification for a custom HTTP API tool."""

    id: str
    name: str
    description: str
    method: HttpMethod = "GET"
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    params: list[ApiParamSpec] = field(default_factory=list)
    timeout_seconds: float = 15.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "method": self.method,
            "url": self.url,
            "headers": dict(self.headers),
            "params": [asdict(p) for p in self.params],
            "timeout_seconds": self.timeout_seconds,
            "category": "custom_api",
            "builtin": False,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ApiToolSpec":
        name = _sanitize_tool_name(str(raw.get("name", "")))
        url = str(raw.get("url", "")).strip()
        if not url.startswith(("http://", "https://")):
            raise ValueError("API tool URL must start with http:// or https://.")
        method = str(raw.get("method", "GET")).upper()
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            raise ValueError(f"Unsupported HTTP method: {method}")
        raw_headers = raw.get("headers") or {}
        if not isinstance(raw_headers, dict):
            raise ValueError("headers must be a JSON object.")
        headers = {str(k): str(v) for k, v in raw_headers.items() if str(k).strip()}
        params = [ApiParamSpec.from_dict(p) for p in (raw.get("params") or [])]
        timeout = max(1.0, min(float(raw.get("timeout_seconds", 15.0)), 60.0))
        return cls(
            id=str(raw.get("id") or name),
            name=name,
            description=str(raw.get("description", "")).strip()
            or f"Call {method} {url}",
            method=method,  # type: ignore[arg-type]
            url=url,
            headers=headers,
            params=params,
            timeout_seconds=timeout,
        )


def build_api_tool_callable(spec: ApiToolSpec) -> Callable[..., dict[str, Any]]:
    """Build a typed Python function wrapping an HTTP API call for ADK & LangGraph."""
    param_specs = list(spec.params)

    def _api_call(**kwargs: Any) -> dict[str, Any]:
        url = spec.url
        query_params: dict[str, Any] = {}
        body_payload: dict[str, Any] = {}

        for p in param_specs:
            val = kwargs.get(p.name, p.default)
            if val is None or (isinstance(val, str) and not val.strip() and p.required):
                if p.required:
                    return {
                        "status": "error",
                        "message": f"Missing required parameter '{p.name}'.",
                    }
                continue

            if p.location == "path":
                url = url.replace(f"{{{p.name}}}", quote(str(val), safe=""))
            elif p.location == "body":
                body_payload[p.name] = val
            else:
                query_params[p.name] = val

        try:
            request_kwargs: dict[str, Any] = {
                "method": spec.method,
                "url": url,
                "headers": spec.headers or None,
                "params": query_params or None,
                "timeout": spec.timeout_seconds,
            }
            if body_payload and spec.method in {"POST", "PUT", "PATCH", "DELETE"}:
                request_kwargs["json"] = body_payload

            resp = httpx.request(**request_kwargs)
            content_type = resp.headers.get("content-type", "")
            if "application/json" in content_type:
                try:
                    data: Any = resp.json()
                except ValueError:
                    data = resp.text
            else:
                data = resp.text[:4000]

            return {
                "status": "success" if resp.is_success else "http_error",
                "status_code": resp.status_code,
                "url": str(resp.url),
                "data": data,
            }
        except Exception as exc:
            return {"status": "error", "message": str(exc)}

    # Construct explicit signature & annotations so ADK & LangGraph infer schemas accurately.
    sig_params: list[inspect.Parameter] = []
    annotations: dict[str, Any] = {"return": dict[str, Any]}
    doc_args: list[str] = []

    # Required params first, then optional params.
    ordered = sorted(param_specs, key=lambda p: 0 if p.required else 1)
    for p in ordered:
        py_type = _TYPE_MAP.get(p.type, str)
        annotations[p.name] = py_type
        default = inspect.Parameter.empty if p.required else (
            p.default if p.default is not None else ("" if py_type is str else 0 if py_type is int else 0.0 if py_type is float else False)
        )
        sig_params.append(
            inspect.Parameter(
                name=p.name,
                kind=inspect.Parameter.POSITIONAL_OR_KEYWORD,
                default=default,
                annotation=py_type,
            )
        )
        doc_args.append(f"        {p.name}: {p.description or p.name}")

    _api_call.__name__ = spec.name
    _api_call.__qualname__ = spec.name
    _api_call.__annotations__ = annotations
    _api_call.__signature__ = inspect.Signature(  # type: ignore[attr-defined]
        parameters=sig_params,
        return_annotation=dict[str, Any],
    )
    args_section = ("\n\n    Args:\n" + "\n".join(doc_args)) if doc_args else ""
    _api_call.__doc__ = f"{spec.description}{args_section}\n\n    Returns:\n        API response dictionary."
    return _api_call


class ToolRegistry:
    """Registry managing built-in mailbox tools and JSON-persisted custom API tools."""

    def __init__(self, storage_path: Path | None = None) -> None:
        self._storage_path = _custom_tools_path(storage_path)
        self._builtin_tools: dict[str, Callable[..., Any]] = {
            fn.__name__: fn for fn in [*EMAIL_TOOLS, *ANALYTICS_TOOLS]
        }
        self._tool_categories: dict[str, str] = {
            **{fn.__name__: "mailbox" for fn in EMAIL_TOOLS},
            **{fn.__name__: "analytics" for fn in ANALYTICS_TOOLS},
        }
        self._custom_specs: dict[str, ApiToolSpec] = {}
        self._custom_callables: dict[str, Callable[..., Any]] = {}
        self._load_from_disk()

    def _load_from_disk(self) -> None:
        if not self._storage_path.exists():
            return
        with self._storage_path.open("r", encoding="utf-8") as f:
            raw_list = json.load(f)
        if not isinstance(raw_list, list):
            return
        for raw in raw_list:
            try:
                spec = ApiToolSpec.from_dict(raw)
            except ValueError:
                continue
            if spec.name not in self._builtin_tools:
                self._custom_specs[spec.name] = spec
                self._custom_callables[spec.name] = build_api_tool_callable(spec)

    def _save_to_disk(self) -> None:
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [spec.to_dict() for spec in self._custom_specs.values()]
        with self._storage_path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)

    def list_tools(self) -> list[dict[str, Any]]:
        """Return metadata for all built-in and custom API tools."""
        items: list[dict[str, Any]] = [
            {
                "id": fn.__name__,
                "name": fn.__name__,
                "description": (fn.__doc__ or "").strip().splitlines()[0],
                "category": self._tool_categories.get(fn.__name__, "builtin"),
                "builtin": True,
            }
            for fn in self._builtin_tools.values()
        ]
        for spec in self._custom_specs.values():
            items.append(spec.to_dict())
        return items

    def get_callable(self, name: str) -> Callable[..., Any] | None:
        if name in self._builtin_tools:
            return self._builtin_tools[name]
        return self._custom_callables.get(name)

    def resolve(self, names: list[str]) -> list[Callable[..., Any]]:
        """Resolve a list of tool names to executable Python callables."""
        resolved: list[Callable[..., Any]] = []
        seen: set[str] = set()
        for name in names:
            if name in seen:
                continue
            fn = self.get_callable(name)
            if fn is not None:
                seen.add(name)
                resolved.append(fn)
        return resolved

    def has_tool(self, name: str) -> bool:
        return name in self._builtin_tools or name in self._custom_specs

    def create_api_tool(self, raw: dict[str, Any]) -> ApiToolSpec:
        """Validate, compile, and persist a new custom HTTP API tool."""
        spec = ApiToolSpec.from_dict(raw)
        if spec.name in self._builtin_tools:
            raise ValueError(f"Tool name '{spec.name}' conflicts with a built-in tool.")
        if spec.name in self._custom_specs:
            raise ValueError(f"API tool '{spec.name}' already exists.")
        fn = build_api_tool_callable(spec)
        self._custom_specs[spec.name] = spec
        self._custom_callables[spec.name] = fn
        self._save_to_disk()
        return spec

    def delete_api_tool(self, tool_name: str) -> bool:
        if tool_name in self._builtin_tools:
            raise ValueError("Built-in mailbox tools cannot be deleted.")
        if tool_name not in self._custom_specs:
            return False
        del self._custom_specs[tool_name]
        self._custom_callables.pop(tool_name, None)
        self._save_to_disk()
        return True

    def test_api_tool(self, tool_name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        fn = self._custom_callables.get(tool_name)
        if fn is None:
            raise KeyError(f"Custom API tool '{tool_name}' not found.")
        return fn(**(args or {}))
