"""Unit tests for the local mailbox tools."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from shared import mailbox


@pytest.fixture
def temp_mailbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    inbox_path = tmp_path / "inbox.json"
    drafts_path = tmp_path / "drafts.json"
    sample_data = json.loads(mailbox.DEFAULT_INBOX_PATH.read_text(encoding="utf-8"))
    inbox_path.write_text(json.dumps(sample_data), encoding="utf-8")

    monkeypatch.setenv("AGENTICBOT_INBOX_PATH", str(inbox_path))
    monkeypatch.setenv("AGENTICBOT_DRAFTS_PATH", str(drafts_path))
    return inbox_path, drafts_path


def test_search_emails_filters_by_query_and_unread(temp_mailbox: tuple[Path, Path]) -> None:
    result = mailbox.search_emails(query="invoice")
    assert result["status"] == "success"
    assert result["total_matches"] == 1
    assert result["emails"][0]["thread_id"] == "thread_invoice"

    unread = mailbox.search_emails(unread_only=True)
    assert unread["total_matches"] == 3
    assert all(item["unread"] for item in unread["emails"])


def test_read_thread_returns_chronological_messages(temp_mailbox: tuple[Path, Path]) -> None:
    result = mailbox.read_thread("thread_launch")
    assert result["status"] == "success"
    assert result["message_count"] == 2
    assert [m["id"] for m in result["messages"]] == ["msg_101", "msg_102"]


def test_create_list_and_update_draft(temp_mailbox: tuple[Path, Path]) -> None:
    created = mailbox.create_draft(
        to="elena@northstar-retail.example",
        subject="Re: API Integration Workshop - Reschedule Request",
        body="Hi Elena, Tuesday Dec 9 at 4:00 PM IST works for us.",
        thread_id="thread_client",
    )
    assert created["status"] == "success"
    draft_id = created["draft"]["draft_id"]

    listed = mailbox.list_drafts()
    assert listed["count"] == 1
    assert listed["drafts"][0]["draft_id"] == draft_id

    updated = mailbox.update_draft(
        draft_id=draft_id,
        body="Hi Elena, Tuesday Dec 9 at 4:00 PM IST works great. Sandbox link attached.",
    )
    assert updated["status"] == "success"
    assert "Sandbox link" in updated["draft"]["body"]
