from conftest import EMAIL_1, EMAIL_2, EMAIL_3, FakeLLM
from expected import EXPECTED, INJECTION_FLAGGED

from booking_extractor.cli import accuracy, format_accuracy, main
from booking_extractor.pipeline import load_emails, process_email


def _results(emails_dir):
    answers = {"email_1": EMAIL_1, "email_2": EMAIL_2, "email_3": EMAIL_3}
    return [process_email(e, FakeLLM(answers[e.name])) for e in load_emails(emails_dir)]


def test_loader_parses_optional_from_line(tmp_path):
    (tmp_path / "a.txt").write_text("From: Bob <bob@x.example>\nPO 1", encoding="utf-8")
    (tmp_path / "b.txt").write_text("PO 2", encoding="utf-8")
    a, b = load_emails(tmp_path)
    assert a.sender == "bob@x.example" and a.body == "PO 1"
    assert b.sender is None


def test_followup_placeholder_without_from_and_no_security_text(emails_dir):
    result = _results(emails_dir)[2]  # email_3: injection + ambiguous date
    assert result.draft.startswith("To: [SENDER_EMAIL]")
    lowered = result.draft.lower()
    for word in ("injection", "security", "flag", "suspicious", "ignore"):
        assert word not in lowered


def test_accuracy_counts_missing_and_needs_review_as_correct(emails_dir):
    results = _results(emails_dir)
    table = accuracy(results, EXPECTED)
    assert table["cargo_ready_date"] == (3, 3)
    assert all(ok == total == 3 for ok, total in table.values())
    text = format_accuracy(table)
    assert "3/3" in text and "100%" in text
    assert [bool(r.warnings) for r in results] == [INJECTION_FLAGGED[r.name] for r in results]


def test_accuracy_penalises_wrong_value(emails_dir):
    answers = {"email_1": {**EMAIL_1, "shipper": "Wrong Co"}, "email_2": EMAIL_2, "email_3": EMAIL_3}
    results = [process_email(e, FakeLLM(answers[e.name])) for e in load_emails(emails_dir)]
    assert accuracy(results, EXPECTED)["shipper"] == (2, 3)


def test_cli_output_never_contains_pii(emails_dir, capsys, caplog):
    llm = FakeLLM(EMAIL_1, EMAIL_2, EMAIL_3)
    assert main(["--emails", str(emails_dir)], llm=llm) == 0
    captured = capsys.readouterr()
    everything = captured.out + captured.err + caplog.text
    for secret in ("+880", "1711", "ops-archive", "freemail"):
        assert secret not in everything
    assert "Accuracy summary" in captured.out
