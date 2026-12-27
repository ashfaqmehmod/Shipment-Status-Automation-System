"""Deterministic mock implementations of Sheet, Email, and LLM providers."""

import re
from datetime import date, datetime

from app.models import ContainerStatus
from app.providers.base import EmailProvider, LLMProvider, SheetProvider
from app.schemas import (
    SHEET_COLUMNS,
    ExtractedContainerUpdate,
    InboundEmail,
    LLMExtractionResult,
    OutboundEmailResult,
    SheetRow,
)

# Matches ISO 6346 container codes including spaced or hyphenated variants like `MSKU 123456-7`.
_CONTAINER_CODE_RE = re.compile(r"\b([A-Z]{4})[\s-]?(\d{6})[\s-]?(\d)\b")
_IGNORE_SUBJECT_RE = re.compile(
    r"\b(?:out of office|auto[- ]?reply|automatic reply|vacation|invoice|payment reminder|"
    r"billing statement|unsubscribe|newsletter)\b",
    re.IGNORECASE,
)
_IGNORE_BODY_RE = re.compile(
    r"\b(?:i am out of the office|currently out of office|annual leave|on vacation|"
    r"auto[- ]?generated invoice|please remit payment|accounts receivable)\b",
    re.IGNORECASE,
)
_HEDGE_RE = re.compile(
    r"\b(?:tentative(?:ly)?|might|maybe|approx(?:imately)?|tbc|tbd|unconfirmed|"
    r"not sure|not confirmed|estimated only|could be)\b",
    re.IGNORECASE,
)
_STATUS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        ContainerStatus.DELIVERED.value,
        re.compile(
            r"\b(?:delivered|empty return(?:ed)?|signed pod|gate[- ]?out to consignee|"
            r"completed delivery|received at warehouse)\b",
            re.IGNORECASE,
        ),
    ),
    (
        ContainerStatus.AT_PORT.value,
        re.compile(
            r"\b(?:at port|berthed|discharged|arrived at (?:port|terminal|berth)|"
            r"landed at|vessel arrived|waiting for pickup)\b",
            re.IGNORECASE,
        ),
    ),
    (
        ContainerStatus.APPROACHING_PORT.value,
        re.compile(
            r"\b(?:approaching(?: port)?|near(?:ing)? port|entering port|final approach|"
            r"pilot booked|arriving (?:soon|tomorrow|in \d+ days?))\b",
            re.IGNORECASE,
        ),
    ),
    (
        ContainerStatus.DELAYED.value,
        re.compile(
            r"\b(?:delayed|rolled over|rollover|late|pushed back|postponed|"
            r"congestion delay|weather delay|behind schedule|rescheduled)\b",
            re.IGNORECASE,
        ),
    ),
    (
        ContainerStatus.IN_TRANSIT.value,
        re.compile(
            r"\b(?:in transit|on the water|at sea|departed|sailed|underway|"
            r"en route|transshipped|on schedule|vessel sailing)\b",
            re.IGNORECASE,
        ),
    ),
    (
        ContainerStatus.PENDING.value,
        re.compile(r"\b(?:pending|awaiting booking|not yet departed|gate[- ]?in pending)\b", re.I),
    ),
)
_MONTHS = (
    "jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    "jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
)
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_DMY_MONTH_RE = re.compile(rf"\b(\d{{1,2}})[\s-]({_MONTHS})[\s,-]+(\d{{2,4}})\b", re.IGNORECASE)
_MDY_MONTH_RE = re.compile(rf"\b({_MONTHS})\s+(\d{{1,2}}),?\s+(\d{{4}})\b", re.IGNORECASE)
_SLASH_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")


def _extract_codes(text: str) -> list[str]:
    seen: list[str] = []
    for prefix, middle, check in _CONTAINER_CODE_RE.findall(text.upper()):
        code = f"{prefix}{middle}{check}"
        if code not in seen:
            seen.append(code)
    return seen


def _detect_status(text: str) -> str | None:
    for status_value, pattern in _STATUS_PATTERNS:
        if pattern.search(text):
            return status_value
    return None


def _try_parse_date_token(raw: str, formats: tuple[str, ...]) -> date | None:
    for fmt in formats:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _detect_eta(text: str) -> date | None:
    iso_match = _ISO_DATE_RE.search(text)
    if iso_match:
        parsed = _try_parse_date_token(iso_match.group(1), ("%Y-%m-%d",))
        if parsed:
            return parsed

    dmy_match = _DMY_MONTH_RE.search(text)
    if dmy_match:
        day_s, mon_s, yr_s = dmy_match.groups()
        year_full = f"20{yr_s}" if len(yr_s) == 2 else yr_s
        token = f"{day_s} {mon_s[:3]} {year_full}"
        parsed = _try_parse_date_token(token, ("%d %b %Y",))
        if parsed:
            return parsed

    mdy_match = _MDY_MONTH_RE.search(text)
    if mdy_match:
        mon_s, day_s, yr_s = mdy_match.groups()
        parsed = _try_parse_date_token(f"{mon_s[:3]} {day_s} {yr_s}", ("%b %d %Y",))
        if parsed:
            return parsed

    slash_match = _SLASH_DATE_RE.search(text)
    if slash_match:
        raw = slash_match.group(0)
        return _try_parse_date_token(raw, ("%m/%d/%Y", "%d/%m/%Y"))
    return None


def _split_segments_by_container(text: str) -> dict[str, str]:
    """Slice multi-container emails into per-container text spans (line or inline)."""
    segments: dict[str, list[str]] = {}
    for line in text.splitlines():
        codes = _extract_codes(line)
        if not codes:
            continue
        if len(codes) == 1:
            segments.setdefault(codes[0], []).append(line)
            continue
        # Handle inline mentions like "MSKU1234567 is At Port; CMAU7654321 delayed to 2027-01-10"
        matches = list(_CONTAINER_CODE_RE.finditer(line.upper()))
        for idx, match in enumerate(matches):
            code = "".join(match.groups())
            start = match.start()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(line)
            segments.setdefault(code, []).append(line[start:end].strip(" ;,"))
    return {code: " | ".join(parts) for code, parts in segments.items()}


def _build_update(container_no: str, segment: str) -> ExtractedContainerUpdate:
    status_val = _detect_status(segment)
    eta_val = _detect_eta(segment)
    is_hedged = bool(_HEDGE_RE.search(segment))
    if is_hedged:
        confidence = 0.55
    elif status_val and eta_val:
        confidence = 0.93
    elif status_val or eta_val:
        confidence = 0.85
    else:
        confidence = 0.45
    note = segment.strip()[:240] or None
    return ExtractedContainerUpdate(
        container_no=container_no,
        status=status_val,
        eta=eta_val,
        notes=note,
        confidence=confidence,
    )


class InMemorySheetProvider(SheetProvider):
    """Simulates a Google Sheet in memory using 1-based row indexing (row 1 = headers)."""

    def __init__(self) -> None:
        self._headers: list[str] = list(SHEET_COLUMNS)
        self._rows: dict[int, SheetRow] = {}
        self._next_row_index: int = 2

    def ensure_headers(self) -> None:
        self._headers = list(SHEET_COLUMNS)

    def read_rows(self) -> list[tuple[int, SheetRow]]:
        return [
            (row_index, row.model_copy(deep=True)) for row_index, row in sorted(self._rows.items())
        ]

    def update_row(self, row_index: int, row: SheetRow) -> None:
        if row_index < 2:
            raise ValueError(f"Invalid sheet data row index: {row_index}")
        self._rows[row_index] = row.model_copy(deep=True)
        self._next_row_index = max(self._next_row_index, row_index + 1)

    def append_row(self, row: SheetRow) -> int:
        row_index = self._next_row_index
        self._rows[row_index] = row.model_copy(deep=True)
        self._next_row_index += 1
        return row_index

    def seed_row(self, row: SheetRow) -> int:
        """Test helper that inserts a row as if a human typed it into the Sheet."""
        return self.append_row(row)

    def get_row_by_container(self, container_no: str) -> tuple[int, SheetRow] | None:
        """Test helper to locate a row by normalized container number."""
        target = container_no.strip().upper()
        for row_index, row in sorted(self._rows.items()):
            if row.container_no == target:
                return row_index, row.model_copy(deep=True)
        return None

    def edit_cell(self, container_no: str, field_name: str, value: object) -> None:
        """Test helper simulating a human editing a single cell in the Google Sheet."""
        found = self.get_row_by_container(container_no)
        if found is None:
            raise KeyError(f"Container {container_no} not found in sheet")
        row_index, row = found
        updated = row.model_copy(update={field_name: value})
        self._rows[row_index] = updated


class InMemoryEmailProvider(EmailProvider):
    """Captures outbound emails and serves seeded unread inbound messages in memory."""

    def __init__(self, *, fail_recipients: set[str] | None = None) -> None:
        self.sent_emails: list[OutboundEmailResult] = []
        self.inbox: list[InboundEmail] = []
        self.read_message_ids: set[str] = set()
        self._fail_recipients: set[str] = {r.strip().lower() for r in (fail_recipients or set())}
        self._counter = 0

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
        del from_email
        target_for_failure = (intended_to or to_email).strip().lower()
        if target_for_failure in self._fail_recipients:
            raise ConnectionError(f"Simulated email delivery failure for {target_for_failure}")
        self._counter += 1
        result = OutboundEmailResult(
            provider_message_id=f"mock-msg-{self._counter:04d}",
            thread_id=f"mock-thread-{self._counter:04d}",
            delivered_to=to_email,
            intended_to=intended_to or to_email,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            dry_run=dry_run,
        )
        self.sent_emails.append(result)
        return result

    def seed_inbound_email(self, email: InboundEmail) -> None:
        """Queue an unread inbound message for polling tests."""
        self.inbox.append(email.model_copy(deep=True))

    def list_unread_messages(self, *, max_results: int = 25) -> list[InboundEmail]:
        unread = [msg for msg in self.inbox if msg.provider_message_id not in self.read_message_ids]
        return [msg.model_copy(deep=True) for msg in unread[:max_results]]

    def mark_as_read(self, provider_message_id: str) -> None:
        self.read_message_ids.add(provider_message_id)


class RuleBasedMockLLMProvider(LLMProvider):
    """Deterministic parser mimicking structured LLM extraction for local dev and tests."""

    def extract_container_updates(
        self,
        *,
        subject: str,
        body_text: str,
        attachment_text: str = "",
        known_containers: list[str],
    ) -> LLMExtractionResult:
        combined = "\n".join(part for part in (body_text, attachment_text) if part.strip())
        if _IGNORE_SUBJECT_RE.search(subject) or _IGNORE_BODY_RE.search(combined):
            return LLMExtractionResult(updates=[])

        segments = _split_segments_by_container(combined)
        if segments:
            updates = [_build_update(code, seg) for code, seg in segments.items()]
            return LLMExtractionResult(updates=updates)

        # Fallback: single matched container referenced only via thread_id or subject/BL.
        if len(known_containers) == 1 and combined.strip():
            update = _build_update(known_containers[0], combined)
            if update.status is not None or update.eta is not None:
                return LLMExtractionResult(updates=[update])
        return LLMExtractionResult(updates=[])
