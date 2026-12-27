"""Preprocessing helpers that strip HTML, quoted replies, and email signatures."""

import html
import re

_SCRIPT_STYLE_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_BLOCK_BREAK_RE = re.compile(r"<\s*(br|/?p|/?div|/?tr|/?li|/?h[1-6])\b[^>]*>", re.IGNORECASE)
_CELL_BREAK_RE = re.compile(r"<\s*/?(td|th)\b[^>]*>", re.IGNORECASE)
_ANY_TAG_RE = re.compile(r"<[^>]+>")

# WHY: Cut off replies before quoted history so stale statuses/ETAs are never re-extracted.
_GMAIL_QUOTE_RE = re.compile(r"^\s*On\s+.+?(?:\n.+?)?\bwrote:\s*$", re.IGNORECASE | re.MULTILINE)
_OUTLOOK_DIVIDER_RE = re.compile(
    r"^\s*-{2,}\s*(?:Original Message|Forwarded message)\s*-{2,}\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_OUTLOOK_HEADER_BLOCK_RE = re.compile(
    r"^\s*From:\s+.+\n\s*(?:Sent|Date):\s+.+$",
    re.IGNORECASE | re.MULTILINE,
)
_SIGNATURE_RE = re.compile(
    r"^(?:"
    r"--\s*$|"
    r"_{4,}\s*$|"
    r"(?:best|kind|warm)\s+regards\b.*|"
    r"regards,\s*$|"
    r"thanks\s*(?:&|and)\s*regards\b.*|"
    r"sincerely,\s*$|"
    r"sent\s+from\s+my\s+(?:iphone|ipad|android|mobile|blackberry)\b.*|"
    r"confidentiality\s+notice\b.*"
    r")",
    re.IGNORECASE | re.MULTILINE,
)


def html_to_text(raw_html: str) -> str:
    """Convert HTML email bodies (including table layouts) into clean readable plain text."""
    without_code = _SCRIPT_STYLE_RE.sub("", raw_html)
    with_cells = _CELL_BREAK_RE.sub(" | ", without_code)
    with_breaks = _BLOCK_BREAK_RE.sub("\n", with_cells)
    stripped = _ANY_TAG_RE.sub("", with_breaks)
    unescaped = html.unescape(stripped)
    lines = [re.sub(r"[ \t]+", " ", line).strip(" \t") for line in unescaped.splitlines()]
    cleaned_lines = [re.sub(r"(?:\s*\|\s*){2,}", " | ", line).strip(" |") for line in lines]
    return "\n".join(line for line in cleaned_lines if line)


def strip_quoted_replies(text: str) -> str:
    """Remove Gmail/Outlook reply chains and `>` quoted lines from email text."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    earliest_cut = len(normalized)
    for pattern in (_GMAIL_QUOTE_RE, _OUTLOOK_DIVIDER_RE, _OUTLOOK_HEADER_BLOCK_RE):
        match = pattern.search(normalized)
        if match and match.start() < earliest_cut:
            earliest_cut = match.start()
    truncated = normalized[:earliest_cut]
    non_quoted = [line for line in truncated.splitlines() if not line.lstrip().startswith(">")]
    return "\n".join(non_quoted).strip()


def strip_signature(text: str) -> str:
    """Remove common closing salutations, mobile footers, and legal disclaimers."""
    match = _SIGNATURE_RE.search(text)
    if match:
        return text[: match.start()].strip()
    return text.strip()


def clean_email_body(body_text: str, body_html: str | None = None) -> str:
    """Return normalized, quote-free, signature-free text ready for matching and LLM parsing."""
    source = body_text.strip()
    if not source and body_html:
        source = html_to_text(body_html)
    if not source:
        return ""
    without_quotes = strip_quoted_replies(source)
    return strip_signature(without_quotes)
