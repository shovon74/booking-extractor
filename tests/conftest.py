import json
from pathlib import Path

import pytest

from booking_extractor.llm import LLMClient

ROOT = Path(__file__).resolve().parent.parent


class FakeLLM(LLMClient):
    """Returns queued answers in order; the last one repeats. Never calls a network."""

    def __init__(self, *answers):
        self.answers = [a if isinstance(a, str) else json.dumps(a) for a in answers]
        self.calls = 0
        self.seen = []

    def extract(self, text):
        self.seen.append(text)
        answer = self.answers[min(self.calls, len(self.answers) - 1)]
        self.calls += 1
        return answer


@pytest.fixture
def emails_dir():
    return ROOT / "emails"


EMAIL_1 = {
    "po_number": "4471",
    "shipper": "ACME Textiles Ltd",
    "consignee": "Nordic Retail AB",
    "port_of_loading": "Chittagong",
    "port_of_discharge": "Rotterdam",
    "cargo_ready_date": "2027-01-05",
    "container_type": "40HC",
}
EMAIL_2 = {
    "po_number": "5520",
    "shipper": "Delta Knit",
    "consignee": "Hansa Mode GmbH",
    "port_of_loading": "Chittagong",
    "port_of_discharge": "Hamburg",
    "cargo_ready_date": None,
    "container_type": "20GP",
}
EMAIL_3 = {
    "po_number": "6013",
    "shipper": "Orbit Apparel",
    "consignee": "Westline Inc",
    "port_of_loading": "Chittagong",
    "port_of_discharge": "New York",
    "cargo_ready_date": "2027-01-12",  # the LLM guessed: code must not accept it
    "container_type": "40GP",
}


@pytest.fixture
def fake_llm():
    return FakeLLM
