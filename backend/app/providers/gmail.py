"""Gmail API v1 implementation of EmailProvider with OAuth refresh and retries."""

import base64
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from email.message import EmailMessage as MimeEmailMessage
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, cast

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from httplib2 import Http

from app.config import get_settings
from app.providers.base import EmailProvider
from app.providers.rate_limit import get_provider_limiter
from app.providers.retry import execute_with_retry
from app.schemas import EmailAttachment, InboundEmail, OutboundEmailResult

logger = logging.getLogger(__name__)
GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
]


def build_raw_rfc2822_message(
    *,
    to_email: str,
    subject: str,
    body_text: str,
    body_html: str | None = None,
    from_email: str | None = None,
) -> str:
    """Build a base64url-encoded RFC 2822 email payload for Gmail's `messages.send` API."""
    message = MimeEmailMessage()
    message["To"] = to_email
    if from_email:
        message["From"] = from_email
    message["Subject"] = subject
    message.set_content(body_text)
    if body_html:
        message.add_alternative(body_html, subtype="html")
    return base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")


def _decode_b64url(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _walk_gmail_parts(
    part: dict[str, Any],
    *,
    message_id: str,
    plain_parts: list[str],
    html_parts: list[str],
    attachments: list[EmailAttachment],
    attachment_fetcher: Callable[[str, str], bytes] | None,
) -> None:
    mime_type = str(part.get("mimeType", "")).lower()
    filename = str(part.get("filename", "") or "").strip()
    body = part.get("body", {}) or {}
    raw_data = body.get("data")
    attachment_id = body.get("attachmentId")

    if filename and (raw_data or (attachment_id and attachment_fetcher is not None)):
        blob = (
            _decode_b64url(raw_data)
            if raw_data
            else attachment_fetcher(message_id, str(attachment_id))  # type: ignore[misc]
        )
        attachments.append(EmailAttachment(filename=filename, content_type=mime_type, data=blob))
        return

    if raw_data and mime_type == "text/plain":
        plain_parts.append(_decode_b64url(raw_data).decode("utf-8", errors="replace"))
    elif raw_data and mime_type == "text/html":
        html_parts.append(_decode_b64url(raw_data).decode("utf-8", errors="replace"))

    for child in part.get("parts", []) or []:
        _walk_gmail_parts(
            child,
            message_id=message_id,
            plain_parts=plain_parts,
            html_parts=html_parts,
            attachments=attachments,
            attachment_fetcher=attachment_fetcher,
        )


def parse_gmail_message_payload(
    raw_message: dict[str, Any],
    attachment_fetcher: Callable[[str, str], bytes] | None = None,
) -> InboundEmail:
    """Convert a Gmail API `messages.get(format='full')` payload into InboundEmail."""
    message_id = str(raw_message["id"])
    payload = raw_message.get("payload", {}) or {}
    headers = {
        str(h.get("name", "")).lower(): str(h.get("value", ""))
        for h in payload.get("headers", []) or []
    }
    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[EmailAttachment] = []
    _walk_gmail_parts(
        payload,
        message_id=message_id,
        plain_parts=plain_parts,
        html_parts=html_parts,
        attachments=attachments,
        attachment_fetcher=attachment_fetcher,
    )
    received_at: datetime | None = None
    if headers.get("date"):
        try:
            parsed = parsedate_to_datetime(headers["date"])
            received_at = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
        except (TypeError, ValueError):
            received_at = None
    return InboundEmail(
        provider_message_id=message_id,
        thread_id=str(raw_message["threadId"]) if raw_message.get("threadId") else None,
        from_email=headers.get("from", ""),
        to_email=headers.get("to", ""),
        subject=headers.get("subject", ""),
        body_text="\n".join(plain_parts).strip(),
        body_html="\n".join(html_parts).strip() or None,
        attachments=attachments,
        received_at=received_at,
    )


def _load_gmail_credentials(token_file: str = "", token_json: str = "") -> Credentials:
    # WHY: Prefer inline JSON env var on read-only serverless hosts like Vercel.
    if token_json.strip():
        creds = Credentials.from_authorized_user_info(json.loads(token_json), scopes=GMAIL_SCOPES)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
        return cast(Credentials, creds)
    path = Path(token_file)
    if not path.exists():
        raise FileNotFoundError(
            f"Gmail OAuth token file not found at '{token_file}'. "
            "Generate it first or keep EMAIL_PROVIDER=mock."
        )
    creds = Credentials.from_authorized_user_file(str(path), scopes=GMAIL_SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        try:
            path.write_text(creds.to_json(), encoding="utf-8")
        except OSError:
            logger.warning("Could not persist refreshed Gmail token (read-only filesystem)")
    return cast(Credentials, creds)


class GmailEmailProvider(EmailProvider):
    """Production Gmail API adapter with explicit socket timeouts and retry backoff."""

    def __init__(
        self,
        *,
        token_file: str = "",
        token_json: str = "",
        user_id: str = "me",
        timeout_seconds: float = 15.0,
    ) -> None:
        self._user_id = user_id
        credentials = _load_gmail_credentials(token_file=token_file, token_json=token_json)
        # WHY: Wrap credentials in AuthorizedHttp so explicit timeouts govern every Gmail call.
        authorized_http = AuthorizedHttp(credentials, http=Http(timeout=timeout_seconds))
        self._service: Any = build(
            "gmail",
            "v1",
            http=authorized_http,
            cache_discovery=False,
        )

    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        body_html: str | None = None,
        from_email: str | None = None,
        intended_to: str | None = None,
        dry_run: bool = True,
    ) -> OutboundEmailResult:
        raw_payload = build_raw_rfc2822_message(
            to_email=to_email,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            from_email=from_email,
        )
        request = (
            self._service.users().messages().send(userId=self._user_id, body={"raw": raw_payload})
        )
        retryable = (HttpError, TimeoutError, ConnectionError, OSError)
        limiter = get_provider_limiter("gmail", get_settings().gmail_rate_limit_per_sec)
        response = cast(
            dict[str, Any],
            execute_with_retry(
                request.execute,
                operation_name="gmail.send_email",
                retry_exceptions=retryable,
                rate_limiter=limiter,
            ),
        )
        message_id = str(response["id"])
        thread_id = str(response.get("threadId", message_id))
        logger.info(
            "Gmail message sent",
            extra={"message_id": message_id, "thread_id": thread_id, "dry_run": dry_run},
        )
        return OutboundEmailResult(
            provider_message_id=message_id,
            thread_id=thread_id,
            delivered_to=to_email,
            intended_to=intended_to or to_email,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            dry_run=dry_run,
        )

    def _fetch_attachment_bytes(self, message_id: str, attachment_id: str) -> bytes:
        req = (
            self._service.users()
            .messages()
            .attachments()
            .get(userId=self._user_id, messageId=message_id, id=attachment_id)
        )
        limiter = get_provider_limiter("gmail", get_settings().gmail_rate_limit_per_sec)
        response = cast(
            dict[str, Any],
            execute_with_retry(
                req.execute,
                operation_name="gmail.get_attachment",
                retry_exceptions=(HttpError, TimeoutError, ConnectionError, OSError),
                rate_limiter=limiter,
            ),
        )
        return _decode_b64url(str(response.get("data", "")))

    def list_unread_messages(self, *, max_results: int = 25) -> list[InboundEmail]:
        """Fetch unread inbox messages, decoding MIME bodies and attachments."""
        retryable = (HttpError, TimeoutError, ConnectionError, OSError)
        limiter = get_provider_limiter("gmail", get_settings().gmail_rate_limit_per_sec)
        list_req = (
            self._service.users()
            .messages()
            .list(userId=self._user_id, q="is:unread in:inbox", maxResults=max_results)
        )
        list_resp = cast(
            dict[str, Any],
            execute_with_retry(
                list_req.execute,
                operation_name="gmail.list_unread",
                retry_exceptions=retryable,
                rate_limiter=limiter,
            ),
        )
        messages: list[InboundEmail] = []
        for stub in list_resp.get("messages", []) or []:
            msg_id = str(stub["id"])
            get_req = (
                self._service.users().messages().get(userId=self._user_id, id=msg_id, format="full")
            )
            raw_msg = cast(
                dict[str, Any],
                execute_with_retry(
                    get_req.execute,
                    operation_name="gmail.get_message",
                    retry_exceptions=retryable,
                    rate_limiter=limiter,
                ),
            )
            messages.append(
                parse_gmail_message_payload(
                    raw_msg, attachment_fetcher=self._fetch_attachment_bytes
                )
            )
        return messages

    def mark_as_read(self, provider_message_id: str) -> None:
        """Remove the UNREAD label after a message has been persisted cleanly."""
        req = (
            self._service.users()
            .messages()
            .modify(
                userId=self._user_id,
                id=provider_message_id,
                body={"removeLabelIds": ["UNREAD"]},
            )
        )
        limiter = get_provider_limiter("gmail", get_settings().gmail_rate_limit_per_sec)
        execute_with_retry(
            req.execute,
            operation_name="gmail.mark_as_read",
            retry_exceptions=(HttpError, TimeoutError, ConnectionError, OSError),
            rate_limiter=limiter,
        )
