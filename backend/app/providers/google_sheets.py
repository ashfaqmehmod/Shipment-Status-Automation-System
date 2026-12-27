"""Google Sheets API v4 implementation of SheetProvider."""

import json
import logging
import re
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, cast

from google.oauth2 import service_account
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from httplib2 import Http

from app.config import get_settings
from app.providers.base import SheetProvider
from app.providers.rate_limit import get_provider_limiter
from app.providers.retry import execute_with_retry
from app.schemas import SHEET_COLUMNS, SheetRow

logger = logging.getLogger(__name__)
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
_ROW_RANGE_PATTERN = re.compile(r"!(?:[A-Z]+)(\d+):")


def _parse_date(raw: str) -> date | None:
    cleaned = raw.strip()
    if not cleaned:
        return None
    return date.fromisoformat(cleaned)


def _parse_datetime(raw: str) -> datetime | None:
    cleaned = raw.strip()
    if not cleaned:
        return None
    parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _parse_decimal(raw: str) -> Decimal | None:
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid decimal value '{raw}'") from exc


def _parse_bool(raw: str) -> bool:
    return raw.strip().lower() in {"true", "1", "yes", "y"}


def _parse_int(raw: str) -> int | None:
    cleaned = raw.strip()
    return int(cleaned) if cleaned else None


def _blank_to_none(raw: str) -> str | None:
    cleaned = raw.strip()
    return cleaned if cleaned else None


def deserialize_sheet_row(values: list[str], headers: list[str]) -> SheetRow:
    """Convert raw spreadsheet cell strings into a validated SheetRow."""
    mapped = {
        headers[idx].strip().lower(): values[idx] if idx < len(values) else ""
        for idx in range(len(headers))
    }
    return SheetRow(
        container_no=mapped.get("container_no", ""),
        bl_no=_blank_to_none(mapped.get("bl_no", "")),
        shipping_line=_blank_to_none(mapped.get("shipping_line", "")),
        agent_email=_blank_to_none(mapped.get("agent_email", "")),
        vessel=_blank_to_none(mapped.get("vessel", "")),
        origin=_blank_to_none(mapped.get("origin", "")),
        eta=_parse_date(mapped.get("eta", "")),
        status=mapped.get("status", ""),
        days_to_port=_parse_int(mapped.get("days_to_port", "")),
        last_checked=_parse_datetime(mapped.get("last_checked", "")),
        last_emailed=_parse_datetime(mapped.get("last_emailed", "")),
        source_email_id=_blank_to_none(mapped.get("source_email_id", "")),
        confidence=_parse_decimal(mapped.get("confidence", "")),
        locked_by_human=_parse_bool(mapped.get("locked_by_human", "")),
        notes=_blank_to_none(mapped.get("notes", "")),
    )


def serialize_sheet_row(row: SheetRow) -> list[str]:
    """Convert a SheetRow into canonical cell strings matching SHEET_COLUMNS order."""
    last_checked = row.last_checked.astimezone(UTC).isoformat() if row.last_checked else ""
    last_emailed = row.last_emailed.astimezone(UTC).isoformat() if row.last_emailed else ""
    return [
        row.container_no,
        row.bl_no or "",
        row.shipping_line or "",
        row.agent_email or "",
        row.vessel or "",
        row.origin or "",
        row.eta.isoformat() if row.eta else "",
        row.status,
        str(row.days_to_port) if row.days_to_port is not None else "",
        last_checked,
        last_emailed,
        row.source_email_id or "",
        f"{row.confidence:.2f}" if row.confidence is not None else "",
        "true" if row.locked_by_human else "false",
        row.notes or "",
    ]


class GoogleSheetProvider(SheetProvider):
    """Production Google Sheets adapter with timeouts, retries, and structured logging."""

    def __init__(
        self,
        *,
        spreadsheet_id: str,
        worksheet_name: str,
        service_account_file: str = "",
        service_account_json: str = "",
        timeout_seconds: float = 15.0,
    ) -> None:
        if not spreadsheet_id:
            raise ValueError("GOOGLE_SHEETS_SPREADSHEET_ID is required for GoogleSheetProvider")
        self._spreadsheet_id = spreadsheet_id
        self._worksheet_name = worksheet_name
        # WHY: Prefer inline JSON env var on read-only serverless hosts like Vercel.
        if service_account_json.strip():
            credentials = service_account.Credentials.from_service_account_info(
                json.loads(service_account_json), scopes=SCOPES
            )
        else:
            credentials = service_account.Credentials.from_service_account_file(
                service_account_file, scopes=SCOPES
            )
        # WHY: googleapiclient forbids passing both `credentials` and `http`; wrap credentials
        # inside AuthorizedHttp so explicit socket timeouts apply to every Sheets API call.
        authorized_http = AuthorizedHttp(credentials, http=Http(timeout=timeout_seconds))
        self._service: Any = build(
            "sheets",
            "v4",
            http=authorized_http,
            cache_discovery=False,
        )

    def _range(self, cell_range: str) -> str:
        return f"'{self._worksheet_name}'!{cell_range}"

    def _call(self, operation_name: str, request: Any) -> dict[str, Any]:
        retryable = (HttpError, TimeoutError, ConnectionError, OSError)
        limiter = get_provider_limiter("google_sheets", get_settings().sheets_rate_limit_per_sec)
        result = execute_with_retry(
            request.execute,
            operation_name=f"google_sheets.{operation_name}",
            retry_exceptions=retryable,
            rate_limiter=limiter,
        )
        return cast(dict[str, Any], result)

    def ensure_headers(self) -> None:
        req = (
            self._service.spreadsheets()
            .values()
            .get(spreadsheetId=self._spreadsheet_id, range=self._range("A1:O1"))
        )
        result = self._call("get_headers", req)
        existing = result.get("values", [[]])[0]
        if [cell.strip().lower() for cell in existing] == list(SHEET_COLUMNS):
            return
        update_req = (
            self._service.spreadsheets()
            .values()
            .update(
                spreadsheetId=self._spreadsheet_id,
                range=self._range("A1:O1"),
                valueInputOption="RAW",
                body={"values": [list(SHEET_COLUMNS)]},
            )
        )
        self._call("set_headers", update_req)

    def read_rows(self) -> list[tuple[int, SheetRow]]:
        req = (
            self._service.spreadsheets()
            .values()
            .get(spreadsheetId=self._spreadsheet_id, range=self._range("A1:O"))
        )
        values: list[list[str]] = self._call("read_rows", req).get("values", [])
        if len(values) < 2:
            return []
        headers = values[0]
        parsed: list[tuple[int, SheetRow]] = []
        for idx, raw_row in enumerate(values[1:], start=2):
            if not any(cell.strip() for cell in raw_row):
                continue
            parsed.append((idx, deserialize_sheet_row(raw_row, headers)))
        return parsed

    def update_row(self, row_index: int, row: SheetRow) -> None:
        req = (
            self._service.spreadsheets()
            .values()
            .update(
                spreadsheetId=self._spreadsheet_id,
                range=self._range(f"A{row_index}:O{row_index}"),
                valueInputOption="RAW",
                body={"values": [serialize_sheet_row(row)]},
            )
        )
        self._call("update_row", req)

    def append_row(self, row: SheetRow) -> int:
        req = (
            self._service.spreadsheets()
            .values()
            .append(
                spreadsheetId=self._spreadsheet_id,
                range=self._range("A:O"),
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [serialize_sheet_row(row)]},
            )
        )
        response = self._call("append_row", req)
        updated_range = response.get("updates", {}).get("updatedRange", "")
        match = _ROW_RANGE_PATTERN.search(updated_range)
        if not match:
            raise RuntimeError(f"Could not parse row index from Sheets range: '{updated_range}'")
        return int(match.group(1))
