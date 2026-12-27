"""Extract plain text from PDF, Excel (.xlsx/.xlsm), CSV, and TXT email attachments."""

import logging
from collections.abc import Sequence
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook
from pypdf import PdfReader

from app.schemas import EmailAttachment

logger = logging.getLogger(__name__)
_TEXT_EXTENSIONS = {".csv", ".txt"}
_EXCEL_EXTENSIONS = {".xlsx", ".xlsm"}


def _format_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def extract_pdf_text(data: bytes) -> str:
    """Extract concatenated page text from a PDF byte stream."""
    reader = PdfReader(BytesIO(data))
    pages = [(page.extract_text() or "").strip() for page in reader.pages]
    return "\n".join(page for page in pages if page)


def extract_excel_text(data: bytes) -> str:
    """Extract rows from an Excel workbook formatted as pipe-separated lines."""
    workbook = load_workbook(BytesIO(data), data_only=True, read_only=True)
    lines: list[str] = []
    try:
        for sheet in workbook.worksheets:
            for row in sheet.iter_rows(values_only=True):
                cells = [_format_cell(cell) for cell in row]
                non_empty = [cell for cell in cells if cell]
                if non_empty:
                    lines.append(" | ".join(non_empty))
    finally:
        workbook.close()
    return "\n".join(lines)


def _parse_single_attachment(attachment: EmailAttachment) -> str | None:
    suffix = Path(attachment.filename).suffix.lower()
    if suffix == ".pdf":
        return extract_pdf_text(attachment.data)
    if suffix in _EXCEL_EXTENSIONS:
        return extract_excel_text(attachment.data)
    if suffix in _TEXT_EXTENSIONS:
        return attachment.data.decode("utf-8", errors="replace").strip()
    return None


def extract_attachments_text(attachments: Sequence[EmailAttachment]) -> tuple[str, int]:
    """Parse supported attachments, skipping corrupt or unsupported files safely."""
    sections: list[str] = []
    parsed_count = 0
    for attachment in attachments:
        try:
            text = _parse_single_attachment(attachment)
        except Exception:
            # WHY: Never drop an entire email if one attachment is corrupt or password-locked.
            logger.warning(
                "Failed to parse email attachment",
                extra={"attachment_filename": attachment.filename},
                exc_info=True,
            )
            continue
        if text is None or not text.strip():
            continue
        parsed_count += 1
        sections.append(f"[Attachment: {attachment.filename}]\n{text.strip()}")
    return "\n\n".join(sections), parsed_count
