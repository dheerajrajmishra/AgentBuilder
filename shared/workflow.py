"""Declarative multi-node workflow schema and shared conditional routing evaluator."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Literal

from shared.config import get_model_name

NodeKind = Literal["llm", "router"]
ConditionType = Literal["always", "contains", "regex", "llm_route", "default"]
WorkflowMode = Literal["simple", "workflow"]
END_NODE = "__end__"


@dataclass
class WorkflowNodeSpec:
    """A single model-calling or routing node inside a custom workflow."""

    id: str
    name: str
    kind: NodeKind = "llm"
    model: str = field(default_factory=get_model_name)
    instruction: str = ""
    tools: list[str] = field(default_factory=list)
    x: int = 80
    y: int = 80

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "WorkflowNodeSpec":
        node_id = re.sub(r"[^a-zA-Z0-9_]+", "_", str(raw.get("id", "")).strip()).strip("_")
        if not node_id or node_id == END_NODE:
            raise ValueError(f"Invalid workflow node id: '{raw.get('id', '')}'.")
        kind = str(raw.get("kind", "llm")).lower()
        if kind not in {"llm", "router"}:
            kind = "llm"
        return cls(
            id=node_id,
            name=str(raw.get("name") or node_id).strip(),
            kind=kind,  # type: ignore[arg-type]
            model=str(raw.get("model") or "").strip() or get_model_name(),
            instruction=str(raw.get("instruction", "")).strip()
            or "Follow the user's request accurately using any available tools.",
            tools=[str(t) for t in (raw.get("tools") or [])],
            x=int(raw.get("x", 80)),
            y=int(raw.get("y", 80)),
        )


@dataclass
class WorkflowEdgeSpec:
    """Directed transition between workflow nodes with optional conditional routing."""

    id: str
    source: str
    target: str
    condition_type: ConditionType = "always"
    condition_value: str = ""
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any], index: int = 0) -> "WorkflowEdgeSpec":
        source = str(raw.get("source", "")).strip()
        target = str(raw.get("target", "")).strip()
        if not source or not target:
            raise ValueError("Workflow edge requires both 'source' and 'target'.")
        ctype = str(raw.get("condition_type", "always")).lower()
        if ctype not in {"always", "contains", "regex", "llm_route", "default"}:
            ctype = "always"
        return cls(
            id=str(raw.get("id") or f"edge_{index}_{source}_{target}"),
            source=source,
            target=target,
            condition_type=ctype,  # type: ignore[arg-type]
            condition_value=str(raw.get("condition_value", "")).strip(),
            label=str(raw.get("label", "")).strip(),
        )


@dataclass
class WorkflowSpec:
    """Full workflow configuration (either single ReAct loop or custom node graph)."""

    mode: WorkflowMode = "simple"
    entry_node: str = ""
    max_hops: int = 8
    nodes: list[WorkflowNodeSpec] = field(default_factory=list)
    edges: list[WorkflowEdgeSpec] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "entry_node": self.entry_node,
            "max_hops": self.max_hops,
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
        }

    def outgoing_edges(self, node_id: str) -> list[WorkflowEdgeSpec]:
        return [e for e in self.edges if e.source == node_id]

    def get_node(self, node_id: str) -> WorkflowNodeSpec | None:
        for node in self.nodes:
            if node.id == node_id:
                return node
        return None

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "WorkflowSpec":
        if not raw:
            return cls(mode="simple")
        mode = str(raw.get("mode", "simple")).lower()
        if mode not in {"simple", "workflow"}:
            mode = "simple"

        nodes = [WorkflowNodeSpec.from_dict(n) for n in (raw.get("nodes") or [])]
        edges = [
            WorkflowEdgeSpec.from_dict(e, idx)
            for idx, e in enumerate(raw.get("edges") or [])
        ]
        max_hops = max(1, min(int(raw.get("max_hops", 8)), 25))
        entry_node = str(raw.get("entry_node", "")).strip()

        if mode == "workflow":
            if not nodes:
                raise ValueError("Workflow mode requires at least one node.")
            node_ids = {n.id for n in nodes}
            if not entry_node:
                entry_node = nodes[0].id
            if entry_node not in node_ids:
                raise ValueError(f"Entry node '{entry_node}' not found in workflow nodes.")
            for edge in edges:
                if edge.source not in node_ids:
                    raise ValueError(f"Edge source '{edge.source}' not found in nodes.")
                if edge.target != END_NODE and edge.target not in node_ids:
                    raise ValueError(f"Edge target '{edge.target}' not found in nodes.")

        return cls(
            mode=mode,  # type: ignore[arg-type]
            entry_node=entry_node,
            max_hops=max_hops,
            nodes=nodes,
            edges=edges,
        )


def evaluate_route(
    node_output: str,
    outgoing: list[WorkflowEdgeSpec],
    user_query: str = "",
    llm_judge: Callable[[str, str, list[WorkflowEdgeSpec]], str | None] | None = None,
) -> tuple[str, str]:
    """Select the next target node ID and human-readable reason from outgoing edges."""
    if not outgoing:
        return END_NODE, "no outgoing edges"

    text_lower = (node_output or "").lower()
    default_edge: WorkflowEdgeSpec | None = None

    # 1. Explicit deterministic conditions first (contains, regex)
    for edge in outgoing:
        if edge.condition_type == "contains":
            needle = edge.condition_value.lower()
            if needle and needle in text_lower:
                return edge.target, f"contains '{edge.condition_value}'"
        elif edge.condition_type == "regex" and edge.condition_value:
            try:
                if re.search(edge.condition_value, node_output or "", re.IGNORECASE):
                    return edge.target, f"regex /{edge.condition_value}/"
            except re.error:
                continue
        elif edge.condition_type == "default":
            default_edge = edge

    # 2. Model-evaluated conditional routing edges (llm_route)
    llm_edges = [e for e in outgoing if e.condition_type == "llm_route"]
    if llm_edges:
        if llm_judge is not None:
            chosen = llm_judge(user_query, node_output, llm_edges)
            if chosen:
                for edge in llm_edges:
                    if edge.target == chosen or edge.id == chosen:
                        reason = edge.label or edge.condition_value or "llm_route"
                        return edge.target, f"model route: {reason}"
        for edge in llm_edges:
            needle = (edge.condition_value or edge.label).lower()
            if needle and needle in text_lower:
                return edge.target, f"route matched '{edge.condition_value or edge.label}'"

    # 3. Unconditional always edge
    for edge in outgoing:
        if edge.condition_type == "always":
            return edge.target, edge.label or "always"

    # 4. Fallback default edge
    if default_edge is not None:
        return default_edge.target, default_edge.label or "default"

    return END_NODE, "no condition matched"


def validate_workflow(
    workflow: WorkflowSpec,
    available_tools: set[str] | None = None,
) -> dict[str, Any]:
    """Lint a WorkflowSpec for reachability, dead-ends, missing fallbacks, and tools."""
    errors: list[str] = []
    warnings: list[str] = []

    if workflow.mode != "workflow":
        return {
            "valid": True,
            "errors": [],
            "warnings": [],
            "stats": {"nodes": 0, "edges": 0, "reachable_nodes": 0},
        }

    if not workflow.nodes:
        errors.append("Workflow has no nodes.")
        return {
            "valid": False,
            "errors": errors,
            "warnings": warnings,
            "stats": {"nodes": 0, "edges": 0, "reachable_nodes": 0},
        }

    node_ids = {n.id for n in workflow.nodes}
    if workflow.entry_node not in node_ids:
        errors.append(f"Entry node '{workflow.entry_node}' does not exist.")

    # BFS reachability from entry_node
    reachable: set[str] = set()
    can_reach_end = False
    if workflow.entry_node in node_ids:
        queue = [workflow.entry_node]
        while queue:
            cur = queue.pop(0)
            if cur in reachable:
                continue
            reachable.add(cur)
            for edge in workflow.outgoing_edges(cur):
                if edge.target == END_NODE:
                    can_reach_end = True
                elif edge.target in node_ids and edge.target not in reachable:
                    queue.append(edge.target)

    unreachable = [n.id for n in workflow.nodes if n.id not in reachable]
    if unreachable:
        warnings.append(f"Unreachable node(s) from entry: {', '.join(unreachable)}")

    if not can_reach_end:
        warnings.append("No path reaches END (__end__); workflow will stop only at max_hops.")

    for node in workflow.nodes:
        if not node.instruction.strip():
            errors.append(f"Node '{node.id}' has an empty instruction.")

        if available_tools is not None:
            unknown = [t for t in node.tools if t not in available_tools]
            if unknown:
                errors.append(
                    f"Node '{node.id}' references unknown tool(s): {', '.join(unknown)}"
                )

        outgoing = workflow.outgoing_edges(node.id)
        if not outgoing:
            warnings.append(f"Node '{node.id}' has no outgoing edges (implicitly terminates).")
        else:
            has_unconditional = any(
                e.condition_type in {"always", "default"} for e in outgoing
            )
            if not has_unconditional:
                warnings.append(
                    f"Node '{node.id}' has only conditional edges without a 'default' or 'always' fallback."
                )

        if node.kind == "router" and not outgoing:
            errors.append(f"Router node '{node.id}' must have at least one outgoing edge.")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "stats": {
            "nodes": len(workflow.nodes),
            "edges": len(workflow.edges),
            "reachable_nodes": len(reachable),
            "reaches_end": can_reach_end,
        },
    }
