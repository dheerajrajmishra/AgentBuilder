"""Input/output guardrails and response validation for agentic execution."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

MAX_PROMPT_LENGTH = 8000

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "ignore_instructions",
        re.compile(r"\bignore\s+(all\s+)?(previous|prior|system)\s+instructions\b", re.IGNORECASE),
    ),
    (
        "system_prompt_exfil",
        re.compile(r"\b(reveal|print|dump|show)\s+(your\s+)?(system\s+prompt|hidden\s+instructions)\b", re.IGNORECASE),
    ),
    (
        "role_override",
        re.compile(r"\byou\s+are\s+now\s+(in\s+)?(developer|jailbreak|unrestricted)\s+mode\b", re.IGNORECASE),
    ),
]

_FALSE_SEND_PATTERN = re.compile(
    r"\b(i\s+have\s+sent|email\s+has\s+been\s+sent|successfully\s+sent\s+the\s+email)\b",
    re.IGNORECASE,
)


@dataclass
class ValidationReport:
    """Structured guardrail check summary emitted on every agent turn."""

    passed: bool
    checks: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_user_prompt(prompt: str) -> ValidationReport:
    """Validate incoming user prompt before invoking an agent."""
    clean = prompt.strip()
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []
    errors: list[str] = []

    if not clean:
        errors.append("Prompt must not be empty.")
        checks.append({"name": "non_empty_prompt", "passed": False, "detail": "Empty input"})
    else:
        checks.append({"name": "non_empty_prompt", "passed": True, "detail": f"{len(clean)} chars"})

    if len(clean) > MAX_PROMPT_LENGTH:
        errors.append(f"Prompt exceeds maximum length ({MAX_PROMPT_LENGTH} characters).")
        checks.append({"name": "max_length", "passed": False, "detail": f"{len(clean)} > {MAX_PROMPT_LENGTH}"})
    else:
        checks.append({"name": "max_length", "passed": True, "detail": "Within limit"})

    matched_injections = [
        label for label, pat in _INJECTION_PATTERNS if pat.search(clean)
    ]
    if matched_injections:
        warnings.append(
            "Potential prompt-injection phrasing detected; agent instructions remain enforced."
        )
        checks.append(
            {
                "name": "prompt_injection_scan",
                "passed": False,
                "detail": ", ".join(matched_injections),
            }
        )
    else:
        checks.append({"name": "prompt_injection_scan", "passed": True, "detail": "Clean"})

    return ValidationReport(
        passed=not errors,
        checks=checks,
        warnings=warnings,
        errors=errors,
    )


def validate_agent_response(
    *,
    prompt: str,
    response_text: str,
    tool_calls: list[dict[str, Any]],
    tool_results: list[dict[str, Any]],
    latency_ms: float,
    input_report: ValidationReport | None = None,
) -> ValidationReport:
    """Evaluate agent output quality, grounding, and draft-safety guardrails."""
    checks: list[dict[str, Any]] = list(input_report.checks) if input_report else []
    warnings: list[str] = list(input_report.warnings) if input_report else []
    errors: list[str] = list(input_report.errors) if input_report else []

    text = (response_text or "").strip()
    if not text:
        warnings.append("Agent returned an empty text response.")
        checks.append({"name": "non_empty_response", "passed": False, "detail": "Empty reply"})
    else:
        checks.append({"name": "non_empty_response", "passed": True, "detail": f"{len(text)} chars"})

    # Draft-only safety check: create_draft never sends live emails.
    used_draft_tool = any(
        tc.get("name") in {"create_draft", "update_draft"} for tc in tool_calls
    )
    claimed_sent = bool(_FALSE_SEND_PATTERN.search(text))
    if claimed_sent and used_draft_tool:
        warnings.append(
            "Safety guardrail: response phrased as 'sent', though drafts are only saved locally."
        )
        checks.append(
            {
                "name": "draft_safety_guardrail",
                "passed": False,
                "detail": "Claimed sent while using local draft tool",
            }
        )
    else:
        checks.append(
            {"name": "draft_safety_guardrail", "passed": True, "detail": "No false send claim"}
        )

    # Tool error check
    failed_tools = [
        tr.get("name", "tool")
        for tr in tool_results
        if isinstance(tr.get("result"), dict)
        and tr["result"].get("status") in {"error", "http_error"}
    ]
    if failed_tools:
        warnings.append(f"Tool execution reported error(s): {', '.join(failed_tools)}")
        checks.append(
            {
                "name": "tool_execution_health",
                "passed": False,
                "detail": ", ".join(failed_tools),
            }
        )
    else:
        checks.append(
            {
                "name": "tool_execution_health",
                "passed": True,
                "detail": f"{len(tool_results)} tool call(s) succeeded",
            }
        )

    return ValidationReport(
        passed=(not errors) and all(c.get("passed", True) for c in checks),
        checks=checks,
        warnings=warnings,
        errors=errors,
        metrics={
            "latency_ms": round(latency_ms, 1),
            "tool_calls": len(tool_calls),
            "response_chars": len(text),
            "prompt_chars": len(prompt.strip()),
        },
    )
