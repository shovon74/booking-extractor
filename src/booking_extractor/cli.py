"""Command line entry: run the pipeline, print masked reports and the accuracy summary."""

import argparse
import importlib.util
import json
import logging
import sys
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

from .llm import GeminiClient, LLMClient
from .pipeline import Result, load_emails, process_email
from .safety import install_log_masking, mask_text
from .schema import FIELDS, MISSING, NEEDS_REVIEW, OK

load_dotenv()  # real environment variables win over .env

DEFAULT_EXPECTED = Path(__file__).resolve().parents[2] / "tests" / "expected.py"


def emit(text: str) -> None:
    """Every printed line goes through the masker."""
    print(mask_text(text))


def format_result(r: Result) -> str:
    values = {f: r.fields[f].value for f in FIELDS}
    out = [f"=== {r.name} ===", json.dumps(values, indent=2), "Field status:"]
    out += [f"  {f}: {r.fields[f].status} - {r.fields[f].reason}" for f in FIELDS]
    if r.warnings:
        out.append("Warnings (for human review):")
        out += [f"  - Possible prompt injection: {w}" for w in r.warnings]
    if r.draft:
        out += ["Follow-up draft (not sent):", "-" * 40, r.draft, "-" * 40]
    return "\n".join(out)


def is_correct(expected: str, got) -> bool:
    """MISSING/NEEDS_REVIEW expectations match the status; others need ok + same value."""
    if expected == "MISSING":
        return got.status == MISSING
    if expected == "NEEDS_REVIEW":
        return got.status == NEEDS_REVIEW
    return got.status == OK and got.value == expected


def accuracy(results: list[Result], expected: dict) -> dict[str, tuple[int, int]]:
    table = {}
    for f in FIELDS:
        scored = [(expected[r.name][f], r.fields[f]) for r in results if r.name in expected]
        table[f] = (sum(is_correct(e, g) for e, g in scored), len(scored))
    return table


def format_accuracy(table: dict[str, tuple[int, int]]) -> str:
    out = ["=== Accuracy summary ==="]
    for f, (ok, total) in table.items():
        pct = 100 * ok / total if total else 0
        out.append(f"  {f:<18} {ok}/{total}  {pct:.0f}%")
    return "\n".join(out)


def load_expected(path: Path) -> Optional[dict]:
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("expected", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.EXPECTED


def main(argv: Optional[list[str]] = None, llm: Optional[LLMClient] = None) -> int:
    parser = argparse.ArgumentParser(prog="booking_extractor", description="Extract booking data from emails.")
    parser.add_argument("--emails", default="emails", help="folder with .txt emails (default: emails/)")
    parser.add_argument("--expected", default=str(DEFAULT_EXPECTED), help="ground-truth file for the accuracy summary")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
    install_log_masking()

    emails = load_emails(Path(args.emails))
    if not emails:
        emit(f"No .txt files found in {args.emails}")
        return 1
    if llm is None:
        try:
            llm = GeminiClient()
        except RuntimeError as exc:
            emit(f"Error: {exc}")
            return 2

    results = [process_email(e, llm) for e in emails]
    for r in results:
        emit(format_result(r))
        emit("")

    expected = load_expected(Path(args.expected))
    if expected is None:
        emit(f"Accuracy summary skipped: {args.expected} not found")
    else:
        emit(format_accuracy(accuracy(results, expected)))
    return 0
