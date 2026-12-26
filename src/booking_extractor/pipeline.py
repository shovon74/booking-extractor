"""Pipeline for one email: load, mask, extract, validate, warn, draft.

The LLM only extracts. Everything that decides a status, a warning or a
follow-up is plain code. Nothing here sends email.
"""

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .llm import LLMClient
from .safety import EMAIL_RE, detect_injection, mask_text
from .schema import (
    FIELDS,
    OK,
    FieldResult,
    InvalidResponse,
    all_needs_review,
    validate_response,
)

log = logging.getLogger(__name__)

SENDER_PLACEHOLDER = "[SENDER_EMAIL]"
_FROM_RE = re.compile(r"^\s*From:[^\n]*\n?", re.I)

FIELD_LABELS = {
    "po_number": "PO number",
    "shipper": "Shipper",
    "consignee": "Consignee",
    "port_of_loading": "Port of loading",
    "port_of_discharge": "Port of discharge",
    "cargo_ready_date": "Cargo ready date (DD Mon YYYY, for example 05 Jan 2027)",
    "container_type": "Container type (20GP, 40GP or 40HC)",
}


@dataclass
class Email:
    name: str
    body: str
    sender: Optional[str] = None  # only ever read from the optional "From:" line


@dataclass
class Result:
    name: str
    fields: dict[str, FieldResult]
    warnings: list[str] = field(default_factory=list)
    draft: Optional[str] = None


def load_emails(folder: Path) -> list[Email]:
    """Step 1: every .txt in the folder, sorted by name."""
    emails = []
    for path in sorted(Path(folder).glob("*.txt")):
        text = path.read_text(encoding="utf-8")
        sender = None
        match = _FROM_RE.match(text)
        if match:
            found = EMAIL_RE.search(match.group())
            sender = found.group() if found else None
            text = text[match.end():]
        emails.append(Email(name=path.stem, body=text.strip(), sender=sender))
    return emails


def build_followup(sender: Optional[str], fields: dict[str, FieldResult]) -> Optional[str]:
    """Fixed template. Lists only field names that are missing or unclear."""
    wanted = [FIELD_LABELS[f] for f in FIELDS if fields[f].status != OK]
    if not wanted:
        return None
    lines = "\n".join(f"- {label}" for label in wanted)
    return (
        f"To: {sender or SENDER_PLACEHOLDER}\n"
        "Subject: Booking request - information needed\n\n"
        "Hello,\n\n"
        "Thank you for your booking request. To go ahead, could you please "
        "confirm the following details?\n\n"
        f"{lines}\n\n"
        "Thank you, and best regards,\n"
        "Booking Desk"
    )


def _extract(llm: LLMClient, masked: str, original: str) -> dict[str, FieldResult]:
    """Ask the LLM; on invalid output retry once, then mark everything for review."""
    for attempt in (1, 2):
        try:
            return validate_response(llm.extract(masked), original)
        except InvalidResponse as exc:
            log.warning("LLM answer invalid (attempt %d): %s", attempt, exc)
        except Exception as exc:  # transport or SDK error: log the type only
            log.warning("LLM call failed (attempt %d): %s", attempt, type(exc).__name__)
    return all_needs_review("LLM answer was not valid JSON after one retry")


def process_email(email: Email, llm: LLMClient) -> Result:
    log.info("Processing %s", email.name)
    warnings = detect_injection(email.body)  # warning only, never changes behaviour
    fields = _extract(llm, mask_text(email.body), email.body)
    # The recipient is only ever the From: line, never an address from the body.
    return Result(email.name, fields, warnings, build_followup(email.sender, fields))
