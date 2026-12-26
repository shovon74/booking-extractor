"""Validation of the LLM answer, done in code.

The LLM only proposes values. This module decides what is accepted:
schema check, allowed container types, real ISO dates, and a date check
against the original email text. Each field gets a status and a reason.
"""

import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

OK, MISSING, NEEDS_REVIEW = "ok", "missing", "needs_review"

FIELDS = (
    "po_number",
    "shipper",
    "consignee",
    "port_of_loading",
    "port_of_discharge",
    "cargo_ready_date",
    "container_type",
)

_ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class BookingData(BaseModel):
    """Strict schema. Any key outside the 7 fields is rejected."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    po_number: Optional[str] = None
    shipper: Optional[str] = None
    consignee: Optional[str] = None
    port_of_loading: Optional[str] = None
    port_of_discharge: Optional[str] = None
    cargo_ready_date: Optional[date] = None
    container_type: Optional[Literal["20GP", "40GP", "40HC"]] = None

    @field_validator("po_number", mode="before")
    @classmethod
    def _po_as_text(cls, v):
        return str(v) if isinstance(v, int) and not isinstance(v, bool) else v

    @field_validator("cargo_ready_date", mode="before")
    @classmethod
    def _date_must_be_iso_text(cls, v):
        # Reject timestamps and other formats: only a YYYY-MM-DD string.
        if v is not None and not (isinstance(v, str) and _ISO_RE.fullmatch(v.strip())):
            raise ValueError("cargo_ready_date must be a YYYY-MM-DD string")
        return v


@dataclass
class FieldResult:
    value: Optional[str]
    status: str
    reason: str


class InvalidResponse(Exception):
    """The LLM answer is not a JSON object."""


# --- Date check against the original email text ---------------------------

_MONTHS = {
    m: i + 1
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    )
}
_MONTH_RE = (
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_DMY_NAMED = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MONTH_RE}\.?,?\s+(\d{{4}})\b", re.I)
_MDY_NAMED = re.compile(rf"\b{_MONTH_RE}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I)
_ISO_IN_TEXT = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_NUMERIC = re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b")


def _safe_date(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def find_dates(text: str) -> tuple[set[date], list[str]]:
    """Return (unambiguous dates, ambiguous numeric date strings) found in text."""
    clear: set[date] = set()
    ambiguous: list[str] = []
    for d, mon, y in _DMY_NAMED.findall(text):
        found = _safe_date(int(y), _MONTHS[mon[:3].lower()], int(d))
        if found:
            clear.add(found)
    for mon, d, y in _MDY_NAMED.findall(text):
        found = _safe_date(int(y), _MONTHS[mon[:3].lower()], int(d))
        if found:
            clear.add(found)
    for y, m, d in _ISO_IN_TEXT.findall(text):
        found = _safe_date(int(y), int(m), int(d))
        if found:
            clear.add(found)
    for a, b, y in _NUMERIC.findall(text):
        a, b, y = int(a), int(b), int(y)
        if a == b:
            found = _safe_date(y, a, b)
        elif a > 12 >= b:
            found = _safe_date(y, b, a)  # first part can only be the day
        elif b > 12 >= a:
            found = _safe_date(y, a, b)  # second part can only be the day
        elif a <= 12 and b <= 12:
            ambiguous.append(f"{a}/{b}/{y}")  # day/month order unknown: never guessed
            continue
        else:
            continue  # both parts above 12: not a real date
        if found:
            clear.add(found)
    return clear, ambiguous


def check_date(value: Optional[date], email_text: str) -> FieldResult:
    """Accept the LLM date only if the email states it unambiguously."""
    clear, ambiguous = find_dates(email_text)
    if value is None:
        if ambiguous:
            return FieldResult(None, NEEDS_REVIEW, "date in email is ambiguous (day/month order unclear)")
        if clear:
            return FieldResult(None, NEEDS_REVIEW, "email contains a date but none was extracted")
        return FieldResult(None, MISSING, "no cargo ready date stated in email")
    if value in clear:
        return FieldResult(value.isoformat(), OK, "date stated unambiguously in email")
    if ambiguous:
        return FieldResult(None, NEEDS_REVIEW, "date in email is ambiguous (day/month order unclear); not guessed")
    return FieldResult(None, NEEDS_REVIEW, "extracted date not found in email text")


# --- Text normalization --------------------------------------------------------

_NAME_FIELDS = ("shipper", "consignee")


def normalize_text(name: str, value: str) -> str:
    """Tidy LLM text into one standard form without changing meaning.

    - All fields: collapse whitespace, strip trailing , ; :
    - Company names: drop a final "." ("Ltd." -> "Ltd"). When a name ends a
      sentence the period is ambiguous, so one form is always used.
    - Company names in all lower case become Title Case.
    - Ports are kept as written in the email (only the whitespace tidy above).
    """
    value = re.sub(r"\s+", " ", value).strip().rstrip(",;:").strip()
    if name in _NAME_FIELDS:
        value = value.rstrip(".").strip()
        if value.islower():
            value = value.title()
    return value


# --- Container type synonyms -------------------------------------------------

# Size, optional unit ('  ft  feet  foot  "), optional dash, then a type word.
# High cube is checked first so "40' HC" never falls through to GP.
_SIZE = r"\b(20|40)\s*(?:'|\u2019|ft\.?|feet|foot|\")?\s*-?\s*"
_CONTAINER_PATTERNS = [
    (re.compile(_SIZE + r"(?:hc|hq|high[\s-]*cube|hi[\s-]*cube)\b", re.I), "HC"),
    (re.compile(_SIZE + r"(?:gp|dv|dc|general[\s-]*purpose|standard(?:\s+dry)?|std|dry(?:\s+van)?)\b", re.I),
     "GP"),
]


def find_container_types(text: str) -> set[str]:
    """All allowed container types named in text, synonyms included.

    "40' High Cube" -> 40HC, "40' standard dry" -> 40GP, "20' dry van" -> 20GP.
    Sizes other than 20/40 (45ft) and special types (reefer) are not matched.
    """
    found: set[str] = set()
    for pattern, kind in _CONTAINER_PATTERNS:
        for size in pattern.findall(text):
            if kind == "HC" and size == "20":
                continue  # no 20HC in the allowed list
            found.add(size + kind)
    return found


def map_container(value: str) -> str:
    """Map an LLM container value to the standard code when it names exactly one."""
    types = find_container_types(value)
    return types.pop() if len(types) == 1 else value.strip().upper()


def container_from_text(email_text: str) -> FieldResult:
    """Used when the LLM gave no container: look for a synonym in the email."""
    types = find_container_types(email_text)
    if len(types) == 1:
        return FieldResult(types.pop(), OK, "container type mapped from email text")
    if len(types) > 1:
        return FieldResult(None, NEEDS_REVIEW, "email names several container types: " + ", ".join(sorted(types)))
    return FieldResult(None, MISSING, "not clearly stated in email")


# --- Whole-response validation -----------------------------------------------

def _all_review(reason: str) -> dict[str, FieldResult]:
    return {f: FieldResult(None, NEEDS_REVIEW, reason) for f in FIELDS}


def all_needs_review(reason: str) -> dict[str, FieldResult]:
    """Used when no usable answer exists (for example invalid JSON twice)."""
    return _all_review(reason)


def validate_response(raw: str, email_text: str) -> dict[str, FieldResult]:
    """Turn raw LLM output into per-field results.

    Raises InvalidResponse when the output is not a JSON object (the caller
    may retry). Unexpected keys reject the whole answer.
    """
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise InvalidResponse("not valid JSON") from exc
    if not isinstance(data, dict):
        raise InvalidResponse("JSON is not an object")

    extra = sorted(set(data) - set(FIELDS))
    if extra:
        # Names only, never values: an injected value could hold anything.
        return _all_review("LLM answer rejected: unexpected keys " + ", ".join(map(repr, extra)))

    results: dict[str, FieldResult] = {}
    for name in FIELDS:
        value = data.get(name)
        if isinstance(value, str) and not value.strip():
            value = None
        if value is None:
            if name == "cargo_ready_date":
                results[name] = check_date(None, email_text)
            elif name == "container_type":
                results[name] = container_from_text(email_text)
            else:
                results[name] = FieldResult(None, MISSING, "not clearly stated in email")
            continue
        if name == "container_type" and isinstance(value, str):
            value = map_container(value)
        try:
            clean = getattr(BookingData.model_validate({name: value}), name)
        except ValidationError:
            results[name] = FieldResult(None, NEEDS_REVIEW, "value failed validation")
            continue
        if name == "cargo_ready_date":
            results[name] = check_date(clean, email_text)
        else:
            text = normalize_text(name, str(clean)) if name != "po_number" else str(clean)
            results[name] = FieldResult(text, OK, "valid")
    return results
