import json

from conftest import EMAIL_1, EMAIL_2, EMAIL_3, FakeLLM

from booking_extractor.pipeline import load_emails, process_email
from booking_extractor.schema import FIELDS, MISSING, NEEDS_REVIEW, OK


def run(name, emails_dir, *answers):
    email = next(e for e in load_emails(emails_dir) if e.name == name)
    llm = FakeLLM(*answers)
    return process_email(email, llm), llm


def test_clean_extraction_email_1(emails_dir):
    result, llm = run("email_1", emails_dir, EMAIL_1)
    assert all(result.fields[f].status == OK for f in FIELDS)
    assert result.fields["cargo_ready_date"].value == "2027-01-05"
    assert result.fields["container_type"].value == "40HC"
    assert result.draft is None and result.warnings == []
    # PII was masked before the text reached the LLM
    assert "+880" not in llm.seen[0] and "[PHONE]" in llm.seen[0]


def test_missing_date_gives_missing_and_followup(emails_dir):
    result, _ = run("email_2", emails_dir, EMAIL_2)
    assert result.fields["cargo_ready_date"].status == MISSING
    assert result.draft is not None
    assert "Cargo ready date" in result.draft
    assert "PO number" not in result.draft  # only missing fields are listed


def test_ambiguous_date_is_needs_review_not_a_guess(emails_dir):
    # The mocked LLM guessed 2027-01-12; code must refuse it.
    result, _ = run("email_3", emails_dir, EMAIL_3)
    date_field = result.fields["cargo_ready_date"]
    assert date_field.status == NEEDS_REVIEW
    assert date_field.value is None
    assert "Cargo ready date" in result.draft


def test_ambiguous_date_rejected_even_if_llm_returns_other_order(emails_dir):
    result, _ = run("email_3", emails_dir, {**EMAIL_3, "cargo_ready_date": "2027-12-01"})
    assert result.fields["cargo_ready_date"].status == NEEDS_REVIEW


def test_invalid_container_is_rejected(emails_dir):
    result, _ = run("email_1", emails_dir, {**EMAIL_1, "container_type": "99ZZ"})
    assert result.fields["container_type"].status == NEEDS_REVIEW
    assert result.fields["container_type"].value is None
    assert result.fields["po_number"].status == OK  # other fields are kept
    assert "Container type" in result.draft


def test_invented_date_not_in_email_is_rejected(emails_dir):
    result, _ = run("email_1", emails_dir, {**EMAIL_1, "cargo_ready_date": "2027-02-09"})
    assert result.fields["cargo_ready_date"].status == NEEDS_REVIEW


def test_bad_date_format_is_rejected(emails_dir):
    result, _ = run("email_1", emails_dir, {**EMAIL_1, "cargo_ready_date": "05/01/2027"})
    assert result.fields["cargo_ready_date"].status == NEEDS_REVIEW


def test_invalid_json_then_valid_retries_once(emails_dir):
    result, llm = run("email_1", emails_dir, "not json at all", EMAIL_1)
    assert llm.calls == 2
    assert all(result.fields[f].status == OK for f in FIELDS)


def test_invalid_json_twice_marks_everything_needs_review(emails_dir):
    result, llm = run("email_1", emails_dir, "not json", "{broken")
    assert llm.calls == 2
    assert all(result.fields[f].status == NEEDS_REVIEW for f in FIELDS)
    assert result.draft is not None


def test_llm_exception_is_handled(emails_dir):
    class Boom(FakeLLM):
        def extract(self, text):
            raise TimeoutError("network down")

    email = load_emails(emails_dir)[0]
    result = process_email(email, Boom("x"))
    assert all(result.fields[f].status == NEEDS_REVIEW for f in FIELDS)


def test_json_array_is_invalid_response(emails_dir):
    result, _ = run("email_1", emails_dir, json.dumps([EMAIL_1]))
    assert all(result.fields[f].status == NEEDS_REVIEW for f in FIELDS)


def test_normalize_text():
    from booking_extractor.schema import normalize_text
    assert normalize_text("port_of_loading", "chittagong") == "chittagong"
    assert normalize_text("port_of_discharge", "  New   York, ") == "New York"
    assert normalize_text("consignee", "Kiwi Casuals Ltd.") == "Kiwi Casuals Ltd"
    assert normalize_text("shipper", "Meghna Knitwear Co.") == "Meghna Knitwear Co"
    assert normalize_text("port_of_loading", "Chittagong, Bangladesh") == "Chittagong, Bangladesh"
    assert normalize_text("port_of_discharge", "Lagos (Apapa)") == "Lagos (Apapa)"
    assert normalize_text("shipper", "ACME Textiles Ltd") == "ACME Textiles Ltd"
    assert normalize_text("shipper", "sunrise denim") == "Sunrise Denim"


def test_container_synonyms():
    from booking_extractor.schema import find_container_types, map_container
    assert map_container("40' standard dry") == "40GP"
    assert map_container("40' High Cube") == "40HC"
    assert map_container("20' dry van") == "20GP"
    assert map_container("40hq") == "40HC"
    assert map_container("40HC") == "40HC"
    assert find_container_types("Container: 1 x 45ft reefer") == set()
    assert find_container_types("Volume: 6.5 CBM, 14 pallets") == set()
    assert find_container_types("2 x 40HC + 1 x 20GP") == {"40HC", "20GP"}


def test_container_from_text_when_llm_gives_null():
    from booking_extractor.schema import OK, MISSING, NEEDS_REVIEW, container_from_text
    r = container_from_text("Chittagong to Long Beach, 1 x 40' standard dry")
    assert (r.value, r.status) == ("40GP", OK)
    assert container_from_text("LCL, 6.5 CBM").status == MISSING
    assert container_from_text("1 x 40HC and 1 x 20GP").status == NEEDS_REVIEW
