"""Jinja2 rendering and subject-line builders for outbound inquiry emails."""

from collections.abc import Sequence
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.models import Container

_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "worker" / "templates"
_MAX_SUBJECT_LENGTH = 450

_TEXT_ENV = Environment(
    loader=FileSystemLoader(str(_TEMPLATES_DIR)),
    autoescape=False,
    trim_blocks=True,
    lstrip_blocks=True,
)
# WHY: Enable HTML autoescaping so untrusted container notes/vessel names cannot inject markup.
_HTML_ENV = Environment(
    loader=FileSystemLoader(str(_TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


def build_inquiry_subject(containers: Sequence[Container], *, dry_run: bool) -> str:
    """Build email subject listing container numbers and BL numbers with length guard."""
    prefix = "[DRY RUN] Status Update Request: " if dry_run else "Status Update Request: "
    labels = [f"{c.container_no} (BL: {c.bl_no or 'N/A'})" for c in containers]

    included: list[str] = []
    for index, label in enumerate(labels):
        remaining = len(labels) - (index + 1)
        suffix = f" (+{remaining} more)" if remaining > 0 else ""
        candidate = prefix + ", ".join([*included, label]) + suffix
        if included and len(candidate) > _MAX_SUBJECT_LENGTH:
            return prefix + ", ".join(included) + f" (+{len(labels) - index} more)"
        included.append(label)

    return prefix + ", ".join(included)


def render_outbound_inquiry(
    containers: Sequence[Container],
    *,
    agent_name: str | None,
    intended_email: str,
    company_name: str,
    dry_run: bool,
) -> tuple[str, str, str]:
    """Return `(subject, body_text, body_html)` for one agent's container group."""
    subject = build_inquiry_subject(containers, dry_run=dry_run)
    context = {
        "containers": list(containers),
        "agent_name": agent_name,
        "intended_email": intended_email,
        "company_name": company_name,
        "dry_run": dry_run,
    }
    body_text = _TEXT_ENV.get_template("outbound_inquiry.txt.j2").render(**context).strip()
    body_html = _HTML_ENV.get_template("outbound_inquiry.html.j2").render(**context).strip()
    return subject, body_text, body_html
