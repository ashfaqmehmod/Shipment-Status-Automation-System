"""Abstract provider interfaces so external services stay swappable."""

from abc import ABC, abstractmethod

from app.schemas import InboundEmail, LLMExtractionResult, OutboundEmailResult, SheetRow


class SheetProvider(ABC):
    """Contract for spreadsheet backends (Google Sheets, Excel Online, in-memory mocks)."""

    @abstractmethod
    def ensure_headers(self) -> None:
        """Ensure row 1 contains the canonical SHEET_COLUMNS header row."""

    @abstractmethod
    def read_rows(self) -> list[tuple[int, SheetRow]]:
        """Return `(1_based_row_index, SheetRow)` pairs for all non-empty data rows."""

    @abstractmethod
    def update_row(self, row_index: int, row: SheetRow) -> None:
        """Overwrite the cells of an existing 1-based data row."""

    @abstractmethod
    def append_row(self, row: SheetRow) -> int:
        """Append a new data row and return its assigned 1-based row index."""


class EmailProvider(ABC):
    """Contract for email providers (Gmail in Phase 2/3, Outlook later)."""

    @abstractmethod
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
        """Send an email and return delivery identifiers and metadata."""

    @abstractmethod
    def list_unread_messages(self, *, max_results: int = 25) -> list[InboundEmail]:
        """Fetch recent unread inbound messages with decoded bodies and attachments."""

    @abstractmethod
    def mark_as_read(self, provider_message_id: str) -> None:
        """Mark an inbound message as processed/read so it is not re-polled."""


class LLMProvider(ABC):
    """Contract for LLM extraction providers (Anthropic in Phase 3)."""

    @abstractmethod
    def extract_container_updates(
        self,
        *,
        subject: str,
        body_text: str,
        attachment_text: str = "",
        known_containers: list[str],
    ) -> LLMExtractionResult:
        """Extract strictly validated container updates from cleaned email text."""
