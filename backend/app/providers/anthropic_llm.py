"""Anthropic Claude LLMProvider using forced tool-use with a strict JSON Schema."""

import logging
from typing import Any

import anthropic

from app.config import get_settings
from app.models import ContainerStatus
from app.providers.base import LLMProvider
from app.providers.rate_limit import get_provider_limiter
from app.providers.retry import execute_with_retry
from app.schemas import LLMExtractionResult

logger = logging.getLogger(__name__)
EXTRACTION_TOOL_NAME = "record_container_updates"

EXTRACTION_TOOL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["updates"],
    "properties": {
        "updates": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["container_no", "confidence"],
                "properties": {
                    "container_no": {
                        "type": "string",
                        "description": "Uppercase ISO 6346 container number without spaces.",
                    },
                    "status": {
                        "type": ["string", "null"],
                        "enum": [*[s.value for s in ContainerStatus], None],
                    },
                    "eta": {
                        "type": ["string", "null"],
                        "description": "Estimated arrival date in YYYY-MM-DD format, or null.",
                    },
                    "notes": {
                        "type": ["string", "null"],
                        "description": "Brief berth, customs, delay, or delivery note.",
                    },
                    "confidence": {
                        "type": "number",
                        "minimum": 0.0,
                        "maximum": 1.0,
                        "description": "Extraction certainty (use < 0.75 if hedged or ambiguous).",
                    },
                },
            },
        }
    },
}

_SYSTEM_PROMPT = (
    "You extract shipping container status updates from agent emails and attachments. "
    "Return ONLY structured data via the `record_container_updates` tool. "
    "Ignore out-of-office auto-replies, invoices, and unrelated chatter (return empty updates). "
    "Normalize dates strictly to YYYY-MM-DD. Lower confidence below 0.75 whenever the sender "
    "uses hedging words (tentative, might, approx, TBC, unconfirmed)."
)


def parse_anthropic_tool_response(response: Any) -> LLMExtractionResult:
    """Extract and strictly validate tool_use JSON from an Anthropic Messages response."""
    for block in getattr(response, "content", []) or []:
        if getattr(block, "type", None) == "tool_use" and (
            getattr(block, "name", None) == EXTRACTION_TOOL_NAME
        ):
            return LLMExtractionResult.model_validate(getattr(block, "input", {}))
    raise ValueError(f"Anthropic response missing '{EXTRACTION_TOOL_NAME}' tool_use block")


def _build_user_prompt(
    *,
    subject: str,
    body_text: str,
    attachment_text: str,
    known_containers: list[str],
) -> str:
    parts = [
        f"Known matched containers: {', '.join(known_containers) or 'none'}",
        f"Subject: {subject}",
        f"Email body (cleaned):\n{body_text or '(empty)'}",
    ]
    if attachment_text.strip():
        parts.append(f"Attachment text:\n{attachment_text}")
    return "\n\n".join(parts)


class AnthropicLLMProvider(LLMProvider):
    """Production Anthropic Messages API adapter with retries, timeout, and strict schema."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "claude-3-5-sonnet-latest",
        timeout_seconds: float = 30.0,
        client: Any | None = None,
    ) -> None:
        if client is None and not api_key:
            raise ValueError("ANTHROPIC_API_KEY is required for AnthropicLLMProvider")
        self._model = model
        self._client: Any = client or anthropic.Anthropic(
            api_key=api_key,
            timeout=timeout_seconds,
        )

    def extract_container_updates(
        self,
        *,
        subject: str,
        body_text: str,
        attachment_text: str = "",
        known_containers: list[str],
    ) -> LLMExtractionResult:
        user_prompt = _build_user_prompt(
            subject=subject,
            body_text=body_text,
            attachment_text=attachment_text,
            known_containers=known_containers,
        )
        retryable = (
            anthropic.APITimeoutError,
            anthropic.APIConnectionError,
            anthropic.RateLimitError,
            anthropic.InternalServerError,
            TimeoutError,
            ConnectionError,
        )

        # WHY: Forced tool_use with additionalProperties=false guarantees strict JSON output.
        def _invoke() -> Any:
            return self._client.messages.create(
                model=self._model,
                max_tokens=1024,
                temperature=0.0,
                system=_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
                tools=[
                    {
                        "name": EXTRACTION_TOOL_NAME,
                        "description": "Record structured container status updates.",
                        "input_schema": EXTRACTION_TOOL_SCHEMA,
                    }
                ],
                tool_choice={"type": "tool", "name": EXTRACTION_TOOL_NAME},
            )

        limiter = get_provider_limiter("anthropic", get_settings().anthropic_rate_limit_per_sec)
        response = execute_with_retry(
            _invoke,
            operation_name="anthropic.extract_container_updates",
            retry_exceptions=retryable,
            rate_limiter=limiter,
        )
        return parse_anthropic_tool_response(response)
