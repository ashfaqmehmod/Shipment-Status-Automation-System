"""Phase 3 tests: 25-fixture extraction accuracy, cleaning, attachments, matching, and LLM."""

import base64
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import crud
from app.models import Container, ContainerStatus, EmailDirection, EmailMessage
from app.providers.anthropic_llm import (
    EXTRACTION_TOOL_NAME,
    AnthropicLLMProvider,
    parse_anthropic_tool_response,
)
from app.providers.gmail import parse_gmail_message_payload
from app.providers.mocks import InMemoryEmailProvider, RuleBasedMockLLMProvider
from app.schemas import EmailAttachment, InboundEmail
from app.services.attachment_parser import extract_attachments_text
from app.services.email_cleaner import clean_email_body
from app.services.inbound_agent import run_inbound_agent

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
ATTACHMENTS_DIR = FIXTURES_DIR / "attachments"


def _seed_fixture_world(session: Session, fixtures: list[dict[str, Any]]) -> None:
    """Seed active containers and outbound thread mappings needed for all 25 fixtures."""
    container_nos = {
        "MSKU1000001": "BL-F01",
        "MSKU1000002": "BL-F02",
        "MSKU1000003": "BL-F03",
        "MSKU1000004": "BL-F04",
        "MSKU1000005": "BL-F05",
        "MSKU1000006": "BL-F06",
        "MSKU1000007": "BL-F07",
        "CMAU1000008": "BL-F08A",
        "HLXU1000008": "BL-F08B",
        "CMAU1000009": "BL-F09A",
        "HLXU1000009": "BL-F09B",
        "OOLU1000009": "BL-F09C",
        "CMAU1000010": "BL-F10A",
        "HLXU1000010": "BL-F10B",
        "MSKU1000011": "BL-F11",
        "MSKU1000012": "BL-F12",
        "MSKU1000013": "BL-F13",
        "MSKU1000014": "BL-F14",
        "CMAU1000015": "BL-F15",
        "MSKU1000016": "BL-F16",
        "MSKU1000017": "BL-F17",
        "MSKU1000018": "BL-F18",
        "MSKU1000021": "BL-F21",
        "CMAU1000022": "BL-F22A",
        "HLXU1000022": "BL-F22B",
        "CMAU1000023": "BL-F23A",
        "MSKU1000023": "BL-F23B",
        "MSKU1000024": "BL-F24",
        "MSKU1000025": "BL-F25A",
        "CMAU1000025": "BL-F25B",
        "HLXU1000025": "BL-F25C",
        "OOLU1000025": "BL-F25D",
    }
    by_code: dict[str, Container] = {}
    for code, bl in container_nos.items():
        by_code[code] = crud.create_container(
            session,
            {"container_no": code, "bl_no": bl, "status": ContainerStatus.PENDING.value},
        )
    # Seed outbound threads so thread_id-only replies (e.g., fx-06) resolve correctly.
    thread_map = {
        "thr-01": ["MSKU1000001"],
        "thr-02": ["MSKU1000002"],
        "thr-06": ["MSKU1000006"],
        "thr-08": ["CMAU1000008", "HLXU1000008"],
        "thr-11": ["MSKU1000011"],
        "thr-23": ["CMAU1000023"],
    }
    for thr_id, codes in thread_map.items():
        crud.create_email_message(
            session,
            {
                "provider_message_id": f"out-{thr_id}",
                "thread_id": thr_id,
                "direction": EmailDirection.OUTBOUND.value,
                "from_email": "logistics@example.com",
                "to_email": "ops-test@example.com",
                "subject": f"Inquiry {thr_id}",
                "body_text": "Status check",
                "container_ids": [by_code[c].id for c in codes],
            },
        )
    session.commit()
    assert len(fixtures) == 25


def _load_inbound_fixture(fixture: dict[str, Any]) -> InboundEmail:
    attachments: list[EmailAttachment] = []
    for filename in fixture.get("attachments", []):
        attachments.append(
            EmailAttachment(
                filename=filename,
                content_type="application/octet-stream",
                data=(ATTACHMENTS_DIR / filename).read_bytes(),
            )
        )
    return InboundEmail(
        provider_message_id=fixture["provider_message_id"],
        thread_id=fixture.get("thread_id"),
        from_email=fixture["from_email"],
        to_email="logistics@example.com",
        subject=fixture["subject"],
        body_text=fixture.get("body_text", ""),
        body_html=fixture.get("body_html"),
        attachments=attachments,
    )


def test_twenty_five_fixtures_achieve_at_least_90_percent_accuracy(
    db_session: Session,
    email_provider: InMemoryEmailProvider,
    llm_provider: RuleBasedMockLLMProvider,
) -> None:
    fixtures: list[dict[str, Any]] = json.loads(
        (FIXTURES_DIR / "inbound_emails.json").read_text(encoding="utf-8")
    )
    assert len(fixtures) == 25
    _seed_fixture_world(db_session, fixtures)
    for fx in fixtures:
        email_provider.seed_inbound_email(_load_inbound_fixture(fx))

    summary = run_inbound_agent(db_session, email_provider, llm_provider, max_results=50)
    assert summary.messages_fetched == 25
    assert summary.messages_processed == 25
    assert summary.failed_messages == 0

    by_id = {item.provider_message_id: item for item in summary.processed}
    correct = 0
    failures: list[str] = []

    for fx in fixtures:
        actual = by_id[fx["provider_message_id"]]
        if sorted(actual.matched_containers) != sorted(fx["expected_matched"]):
            failures.append(f"{fx['id']}: matched {actual.matched_containers}")
            continue
        actual_by_code = {u.container_no: u for u in actual.extracted_updates}
        expected_list = fx["expected_updates"]
        if len(actual_by_code) != len(expected_list):
            failures.append(
                f"{fx['id']}: update count {len(actual_by_code)} != {len(expected_list)}"
            )
            continue
        all_ok = True
        for exp in expected_list:
            got = actual_by_code.get(exp["container_no"])
            if got is None or got.status != exp["status"]:
                all_ok = False
                break
            expected_eta = date.fromisoformat(exp["eta"]) if exp.get("eta") else None
            if got.eta != expected_eta:
                all_ok = False
                break
            if "max_confidence" in exp and got.confidence > exp["max_confidence"]:
                all_ok = False
                break
        if all_ok:
            correct += 1
        else:
            failures.append(f"{fx['id']}: extraction mismatch -> {actual.extracted_updates}")

    accuracy = correct / len(fixtures)
    assert accuracy >= 0.90, f"Accuracy {accuracy:.1%} < 90%: {failures}"

    # Verify Phase 3 did NOT mutate containers table directly (Phase 4 adds validation gate).
    assert all(
        c.status == ContainerStatus.PENDING.value for c in db_session.scalars(select(Container))
    )
    # Verify inbound EmailMessage rows persist raw LLM output and all were marked read.
    inbound_rows = list(
        db_session.scalars(
            select(EmailMessage).where(EmailMessage.direction == EmailDirection.INBOUND.value)
        ).all()
    )
    assert len(inbound_rows) == 25
    assert all(
        row.raw_llm_output is not None and row.processed_at is not None for row in inbound_rows
    )
    assert len(email_provider.read_message_ids) == 25


def test_duplicate_inbound_message_is_skipped(
    db_session: Session,
    email_provider: InMemoryEmailProvider,
    llm_provider: RuleBasedMockLLMProvider,
) -> None:
    crud.create_container(db_session, {"container_no": "MSKU5550001"})
    db_session.commit()
    msg = InboundEmail(
        provider_message_id="dup-001",
        from_email="a@example.com",
        to_email="ops@example.com",
        subject="MSKU5550001",
        body_text="MSKU5550001 is In Transit ETA 2027-01-10",
    )
    email_provider.seed_inbound_email(msg)
    first = run_inbound_agent(db_session, email_provider, llm_provider)
    assert first.messages_processed == 1

    # Simulate provider returning the same message ID again (unread flag reset externally).
    email_provider.read_message_ids.clear()
    second = run_inbound_agent(db_session, email_provider, llm_provider)
    assert second.messages_processed == 0
    assert second.messages_skipped_duplicate == 1


def test_email_cleaner_strips_quotes_signatures_and_html() -> None:
    messy = (
        "MSKU1234567 is At Port.\n"
        "> Quoted old line Delayed 2027-03-01\n\n"
        "Best regards,\nAgent\n\n"
        "On Mon, Dec 21, 2026 Ops wrote:\n"
        "> Stale body"
    )
    cleaned = clean_email_body(messy)
    assert "At Port" in cleaned
    assert "Quoted old" not in cleaned
    assert "Best regards" not in cleaned
    assert "Stale body" not in cleaned

    html_cleaned = clean_email_body(
        "", "<table><tr><td>MSKU1234567</td><td>Delayed</td></tr></table>"
    )
    assert "MSKU1234567 | Delayed" in html_cleaned


def test_corrupt_attachment_is_skipped_gracefully() -> None:
    combined, count = extract_attachments_text(
        [
            EmailAttachment(filename="broken.pdf", data=b"not a real pdf"),
            EmailAttachment(filename="note.txt", data=b"MSKU1111111 At Port"),
        ]
    )
    assert count == 1
    assert "MSKU1111111 At Port" in combined


def test_anthropic_provider_strict_schema_and_retry() -> None:
    calls = {"count": 0}
    valid_response = SimpleNamespace(
        content=[
            SimpleNamespace(
                type="tool_use",
                name=EXTRACTION_TOOL_NAME,
                input={
                    "updates": [
                        {
                            "container_no": "msku1234567",
                            "status": "In Transit",
                            "eta": "2027-01-12",
                            "notes": "Departed",
                            "confidence": 0.94,
                        }
                    ]
                },
            )
        ]
    )

    class FakeMessages:
        def create(self, **_kwargs: Any) -> Any:
            calls["count"] += 1
            if calls["count"] == 1:
                raise TimeoutError("transient timeout")
            return valid_response

    provider = AnthropicLLMProvider(
        api_key="unused-with-fake-client",
        client=SimpleNamespace(messages=FakeMessages()),
    )
    result = provider.extract_container_updates(
        subject="MSKU1234567",
        body_text="Departed, ETA 2027-01-12",
        known_containers=["MSKU1234567"],
    )
    assert calls["count"] == 2
    assert result.updates[0].container_no == "MSKU1234567"
    assert result.updates[0].eta == date(2027, 1, 12)

    bad_response = SimpleNamespace(
        content=[
            SimpleNamespace(
                type="tool_use",
                name=EXTRACTION_TOOL_NAME,
                input={"updates": [], "unexpected_field": True},
            )
        ]
    )
    with pytest.raises(ValidationError):
        parse_anthropic_tool_response(bad_response)


def test_parse_gmail_message_payload_decodes_body_and_attachment() -> None:
    body_b64 = base64.urlsafe_b64encode(b"MSKU1234567 At Port").decode("ascii")
    raw_message = {
        "id": "gmail-1",
        "threadId": "thr-99",
        "payload": {
            "headers": [
                {"name": "From", "value": "agent@example.com"},
                {"name": "To", "value": "ops@example.com"},
                {"name": "Subject", "value": "Update MSKU1234567"},
                {"name": "Date", "value": "Sun, 27 Dec 2026 10:00:00 +0000"},
            ],
            "mimeType": "multipart/mixed",
            "parts": [
                {"mimeType": "text/plain", "body": {"data": body_b64}},
                {
                    "mimeType": "application/pdf",
                    "filename": "notice.pdf",
                    "body": {"attachmentId": "att-1"},
                },
            ],
        },
    }
    parsed = parse_gmail_message_payload(raw_message, attachment_fetcher=lambda _m, _a: b"%PDF")
    assert parsed.provider_message_id == "gmail-1"
    assert parsed.thread_id == "thr-99"
    assert parsed.body_text == "MSKU1234567 At Port"
    assert len(parsed.attachments) == 1
    assert parsed.attachments[0].data == b"%PDF"


def test_inbound_poll_api_endpoint(
    client: TestClient,
    email_provider: InMemoryEmailProvider,
) -> None:
    client.post("/api/containers", json={"container_no": "MSKU7770001", "bl_no": "BL-API"})
    email_provider.seed_inbound_email(
        InboundEmail(
            provider_message_id="api-in-1",
            from_email="agent@example.com",
            to_email="ops@example.com",
            subject="BL-API update",
            body_text="Arrived at port terminal, ETA 2027-01-03.",
        )
    )
    resp = client.post("/api/inbound/poll")
    assert resp.status_code == 200
    body = resp.json()
    assert body["messages_processed"] == 1
    assert body["updates_extracted"] == 1
    assert body["processed"][0]["matched_containers"] == ["MSKU7770001"]
