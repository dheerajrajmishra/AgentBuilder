"""Local JSON-backed mailbox store for testing the email assistant agents.

Replace or wrap these functions with Gmail API / Microsoft Graph / IMAP calls
when connecting a live mailbox.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INBOX_PATH = PROJECT_ROOT / "data" / "sample_inbox.json"
DEFAULT_DRAFTS_PATH = PROJECT_ROOT / "data" / "drafts.json"


def _inbox_path() -> Path:
    override = os.getenv("AGENTICBOT_INBOX_PATH")
    return Path(override) if override else DEFAULT_INBOX_PATH


def _drafts_path() -> Path:
    override = os.getenv("AGENTICBOT_DRAFTS_PATH")
    return Path(override) if override else DEFAULT_DRAFTS_PATH


def _load_json_list(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"Expected a JSON list in {path}")
    return data


def _save_json_list(path: Path, items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(items, f, indent=2, ensure_ascii=False)


def _message_summary(msg: dict[str, Any]) -> dict[str, Any]:
    body = str(msg.get("body", ""))
    snippet = " ".join(body.split())[:180]
    return {
        "id": msg.get("id"),
        "thread_id": msg.get("thread_id"),
        "from": msg.get("from"),
        "to": msg.get("to"),
        "subject": msg.get("subject"),
        "timestamp": msg.get("timestamp"),
        "unread": bool(msg.get("unread", False)),
        "labels": msg.get("labels", []),
        "snippet": snippet,
    }


def search_emails(
    query: str = "",
    sender: str = "",
    unread_only: bool = False,
    max_results: int = 10,
) -> dict[str, Any]:
    """Search emails in the inbox by keyword, sender, or unread status.

    Args:
        query: Space-separated keywords to match against subject, body, sender, or labels.
            Leave empty to list the most recent emails.
        sender: Optional sender name or email substring filter.
        unread_only: If True, return only unread emails.
        max_results: Maximum number of matching email summaries to return (1-50).

    Returns:
        Dictionary with count and matching email summaries sorted newest-first.
    """
    messages = _load_json_list(_inbox_path())
    limit = max(1, min(max_results, 50))
    terms = [t.lower() for t in query.split() if t.strip()]
    sender_filter = sender.strip().lower()

    matches: list[dict[str, Any]] = []
    for msg in messages:
        if unread_only and not msg.get("unread", False):
            continue
        if sender_filter and sender_filter not in str(msg.get("from", "")).lower():
            continue

        if terms:
            haystack = " ".join(
                [
                    str(msg.get("subject", "")),
                    str(msg.get("body", "")),
                    str(msg.get("from", "")),
                    str(msg.get("to", "")),
                    " ".join(str(lbl) for lbl in msg.get("labels", [])),
                ]
            ).lower()
            if not all(term in haystack for term in terms):
                continue

        matches.append(msg)

    matches.sort(key=lambda m: str(m.get("timestamp", "")), reverse=True)
    results = [_message_summary(m) for m in matches[:limit]]
    return {
        "status": "success",
        "total_matches": len(matches),
        "returned": len(results),
        "emails": results,
    }


def read_thread(thread_id: str) -> dict[str, Any]:
    """Read all emails in a conversation thread in chronological order.

    Args:
        thread_id: The thread identifier (for example, 'thread_launch').

    Returns:
        Dictionary containing all messages in the thread with full bodies.
    """
    clean_id = thread_id.strip()
    if not clean_id:
        return {"status": "error", "message": "thread_id must not be empty."}

    messages = _load_json_list(_inbox_path())
    thread_msgs = [m for m in messages if m.get("thread_id") == clean_id]
    if not thread_msgs:
        return {
            "status": "not_found",
            "message": f"No thread found with thread_id '{clean_id}'.",
            "messages": [],
        }

    thread_msgs.sort(key=lambda m: str(m.get("timestamp", "")))
    return {
        "status": "success",
        "thread_id": clean_id,
        "subject": thread_msgs[0].get("subject"),
        "message_count": len(thread_msgs),
        "messages": thread_msgs,
    }


def create_draft(
    to: str,
    subject: str,
    body: str,
    thread_id: str = "",
    cc: str = "",
) -> dict[str, Any]:
    """Save a new email draft locally without sending it.

    Args:
        to: Recipient email address (or comma-separated addresses).
        subject: Email subject line.
        body: Full plain-text email body.
        thread_id: Optional thread_id when drafting a reply to an existing thread.
        cc: Optional comma-separated CC email addresses.

    Returns:
        Dictionary confirming the saved draft details and its draft_id.
    """
    if not to.strip() or not subject.strip() or not body.strip():
        return {
            "status": "error",
            "message": "'to', 'subject', and 'body' are all required.",
        }

    drafts = _load_json_list(_drafts_path())
    now = datetime.now(timezone.utc).isoformat()
    draft = {
        "draft_id": f"draft_{uuid.uuid4().hex[:8]}",
        "to": [addr.strip() for addr in to.split(",") if addr.strip()],
        "cc": [addr.strip() for addr in cc.split(",") if addr.strip()] if cc.strip() else [],
        "subject": subject.strip(),
        "body": body.strip(),
        "thread_id": thread_id.strip() or None,
        "created_at": now,
        "updated_at": now,
    }
    drafts.append(draft)
    _save_json_list(_drafts_path(), drafts)

    return {
        "status": "success",
        "message": "Draft saved locally (not sent).",
        "draft": draft,
    }


def list_drafts() -> dict[str, Any]:
    """List all saved email drafts, newest first.

    Returns:
        Dictionary containing the list of saved drafts.
    """
    drafts = _load_json_list(_drafts_path())
    drafts.sort(key=lambda d: str(d.get("updated_at", "")), reverse=True)
    return {
        "status": "success",
        "count": len(drafts),
        "drafts": drafts,
    }


def update_draft(
    draft_id: str,
    subject: str = "",
    body: str = "",
    to: str = "",
) -> dict[str, Any]:
    """Update an existing saved email draft.

    Args:
        draft_id: The ID of the draft to modify (for example, 'draft_a1b2c3d4').
        subject: Optional new subject line. Leave empty to keep current subject.
        body: Optional new body text. Leave empty to keep current body.
        to: Optional new comma-separated recipient list. Leave empty to keep current recipients.

    Returns:
        Dictionary with the updated draft or an error if draft_id was not found.
    """
    clean_id = draft_id.strip()
    drafts = _load_json_list(_drafts_path())

    for draft in drafts:
        if draft.get("draft_id") == clean_id:
            if subject.strip():
                draft["subject"] = subject.strip()
            if body.strip():
                draft["body"] = body.strip()
            if to.strip():
                draft["to"] = [addr.strip() for addr in to.split(",") if addr.strip()]
            draft["updated_at"] = datetime.now(timezone.utc).isoformat()
            _save_json_list(_drafts_path(), drafts)
            return {
                "status": "success",
                "message": f"Updated draft '{clean_id}'.",
                "draft": draft,
            }

    return {
        "status": "not_found",
        "message": f"No draft found with draft_id '{clean_id}'.",
    }
