"""CSV and Excel (.xlsx) report generators for container exports."""

import csv
from collections.abc import Sequence
from datetime import date
from io import BytesIO, StringIO

from openpyxl import Workbook
from openpyxl.styles import Font

from app.models import Container
from app.schemas import SHEET_COLUMNS, compute_days_to_port


def _container_to_export_row(container: Container, *, today: date | None) -> list[str | int | None]:
    days = compute_days_to_port(container.eta, container.status, today)
    return [
        container.container_no,
        container.bl_no or "",
        container.shipping_line or "",
        container.agent_email or "",
        container.vessel or "",
        container.origin or "",
        container.eta.isoformat() if container.eta else "",
        container.status,
        days if days is not None else "",
        container.last_checked.isoformat() if container.last_checked else "",
        container.last_emailed.isoformat() if container.last_emailed else "",
        container.source_email_id or "",
        f"{container.confidence:.2f}" if container.confidence is not None else "",
        "true" if container.locked_by_human else "false",
        container.notes or "",
    ]


def export_containers_csv(
    containers: Sequence[Container],
    *,
    today: date | None = None,
) -> bytes:
    """Serialize active containers to UTF-8 CSV bytes."""
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(SHEET_COLUMNS)
    for container in containers:
        writer.writerow(_container_to_export_row(container, today=today))
    return buffer.getvalue().encode("utf-8")


def export_containers_excel(
    containers: Sequence[Container],
    *,
    today: date | None = None,
) -> bytes:
    """Serialize active containers to an Excel `.xlsx` workbook with bold headers."""
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Containers"
    sheet.append(list(SHEET_COLUMNS))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for container in containers:
        sheet.append(_container_to_export_row(container, today=today))
    for column_cells in sheet.columns:
        max_len = max(len(str(c.value or "")) for c in column_cells)
        col_letter = column_cells[0].column_letter
        sheet.column_dimensions[col_letter].width = min(max(max_len + 2, 12), 40)
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
