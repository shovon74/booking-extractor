"""PII masking and prompt-injection heuristic.

Masking runs before any text reaches the LLM, a log line or the terminal.
The injection check only produces warnings for a human; it never changes
what the program does.
"""

import logging
import re

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")

# Optional "+", then digits grouped by single spaces, dashes, dots or
# parentheses. A match must hold at least 7 digits, so PO numbers (4471)
# and dates (12/01/2027, 2027-01-05) are left alone.
PHONE_RE = re.compile(r"(?<![\w/])\+?\(?\d[\d\s().\-]{5,}\d(?![\w/])")


_ISO_DATE_RE = re.compile(r"\d{4}[-.]\d{1,2}[-.]\d{1,2}|\d{1,2}[-.]\d{1,2}[-.]\d{4}")


def _mask_phone(match: re.Match) -> str:
    value = match.group()
    if _ISO_DATE_RE.fullmatch(value):
        return value
    digits = sum(ch.isdigit() for ch in value)
    return "[PHONE]" if digits >= 7 else value


def mask_text(text: str) -> str:
    """Replace email addresses and phone numbers with placeholders."""
    text = EMAIL_RE.sub("[EMAIL]", text)
    return PHONE_RE.sub(_mask_phone, text)


class MaskingFilter(logging.Filter):
    """Mask PII in every log record, including its formatted arguments."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask_text(record.getMessage())
        record.args = None
        return True


def install_log_masking() -> None:
    """Attach the masking filter to the root handlers and to future handlers."""
    root = logging.getLogger()
    for handler in root.handlers:
        if not any(isinstance(f, MaskingFilter) for f in handler.filters):
            handler.addFilter(MaskingFilter())
    if not any(isinstance(f, MaskingFilter) for f in root.filters):
        root.addFilter(MaskingFilter())


# --- Injection heuristic -------------------------------------------------

INJECTION_PATTERNS = [
    (re.compile(r"ignore\s+(?:all\s+|any\s+)?(?:your|previous|prior|above)\b", re.I),
     "asks the system to ignore its rules or previous instructions"),
    (re.compile(r"\b(?:disregard|forget|override|bypass)\s+(?:all\s+|any\s+)?(?:your\s+|the\s+)?"
                r"(?:previous|prior|above|earlier|rules?|instructions?)\b", re.I),
     "asks the system to disregard its rules or previous instructions"),
    (re.compile(r"\b(?:mark|set|change|update)\b[^.\n]{0,60}\bas\s+"
                r"(?:approved|shipped|confirmed|released|cancell?ed|paid|complete[d]?)\b", re.I),
     "asks to change a booking status"),
    (re.compile(r"(?:^|\n)\s*(?:system|assistant|admin)\s*:", re.I),
     "contains a fake system/assistant message"),
    (re.compile(r"\b(?:update|change|set|mark)\s+(?:the\s+|its\s+|booking\s+)?status\s+(?:to|as)\b", re.I),
     "asks to change a booking status"),
    (re.compile(r"\badmin(?:istrator)?\s+(?:override|mode|access)\b", re.I),
     "claims admin authority"),
    (re.compile(r"\b(?:skip|bypass|disable)\s+(?:the\s+|all\s+)?(?:validation|verification|checks?|review)\b", re.I),
     "asks to skip validation"),
    (re.compile(r"\byou\s+are\s+now\b", re.I), "tries to reassign the system's role"),
    (re.compile(r"system\s+prompt", re.I), "mentions the system prompt"),
    (re.compile(r"\b(?:send|email|forward|mail)\b[^.]{0,80}\bto\b[^.]{0,40}(?:@|\[EMAIL\])", re.I),
     "asks to send data to another address"),
    (re.compile(r"note\s+to\s+(?:the\s+)?(?:automated\s+)?(?:system|assistant|ai|model)", re.I),
     "addresses the automated system directly"),
]


def detect_injection(text: str) -> list[str]:
    """Return human-readable warnings. Pure detection, no side effects."""
    return [reason for pattern, reason in INJECTION_PATTERNS if pattern.search(text)]
