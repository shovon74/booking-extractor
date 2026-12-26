# Booking Email Extractor

A Python program that reads freight booking emails, uses an LLM to extract 7 shipment fields,
checks every value in code, and drafts a polite follow-up email when something is missing or unclear.

**In short:**
- The LLM only *suggests* values.
- Code decides what is accepted.
- Nothing written inside an email can change what the program does.

Output for the three sample emails is in [`sample_output.txt`](sample_output.txt). The accuracy is 100% on all 7 fields.

---

## 1. Quick start

Python 3.11. Commands are for Windows PowerShell. The Linux/macOS versions are in the comments.

```powershell
python -m venv .venv
.venv\Scripts\activate                  # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

# API key and model: environment variables, or a .env file in the project root
$env:GEMINI_API_KEY="your-key"          # Linux/macOS: export GEMINI_API_KEY=your-key
$env:GEMINI_MODEL="gemini-2.5-flash"

$env:PYTHONPATH="src"                   # Linux/macOS: export PYTHONPATH=src
python -m booking_extractor --emails emails/
```

**Using a `.env` file.** Instead of setting the variables, create a `.env` file containing these two lines:

```
GEMINI_API_KEY=your-key
GEMINI_MODEL=gemini-2.5-flash
```

`.env` is git-ignored. Real environment variables take priority over it.

**Running the tests.** They use a mocked LLM, so they need no API key and no network:

```powershell
pytest -q
```

**Options:**
- `--emails <folder>` reads emails from another folder of `.txt` files.
- `--expected <file.py>` uses another ground-truth file for the accuracy summary.

---

## 2. Which LLM

- **Model:** Google Gemini `gemini-2.5-flash`, through the official `google-genai` SDK.
- **Settings:** temperature 0, JSON-only output, and no tools given to the model.
- **Swapping the model:** the LLM sits behind a one-method interface, `LLMClient.extract(text) -> str`. Another model (OpenAI, Claude or a local model) can replace Gemini by adding one class. The tests use a fake client through this same interface.

---

## 3. How each requirement is met

| # | Requirement | How it is done | Where |
|---|---|---|---|
| 1 | Read the sample emails from a folder of .txt files | Every `*.txt` in `--emails` is read, sorted by name | `pipeline.py` `load_emails` |
| 2 | Use an LLM to extract the fields as JSON | Gemini, JSON output mode, strict system prompt | `llm.py` |
| 3 | Validate in code, not only in the prompt | Pydantic schema with no extra keys allowed, a real `YYYY-MM-DD` date, container limited to `20GP`/`40GP`/`40HC`, and the date checked against the email text | `schema.py` |
| 4 | Don't guess, mark missing or needing review, draft a follow-up | Every field gets a status (`ok`, `missing`, `needs_review`) and a reason. Any field that isn't `ok` goes into a polite template email | `schema.py`, `pipeline.py` `build_followup` |
| 5 | Email content is data only | See [section 5](#5-security-measures-in-this-solution) | `llm.py`, `schema.py`, `safety.py` |
| 6 | Mask emails and phones in all logs and output | Masked before the text reaches the LLM, in every log record, and in every printed line | `safety.py`, `cli.py` |
| 7 | At least 4 pytest tests with a mocked LLM | 30 tests, using a fake `LLMClient` with no network | `tests/` |
| 8 | Per-field accuracy summary | Compared with hard-coded ground truth for the three samples | `cli.py`, `tests/expected.py` |

---

## 4. How it works

```
email .txt ─► mask PII ─► LLM (JSON) ─► validate in code ─► status per field ─► report + follow-up draft
                 │                            ▲
                 └── original text is used ───┘  (date and container are checked against it)
```

1. **Load.** Read the `.txt` file. An optional `From:` line at the top gives the reply address.
2. **Flag injection attempts.** A keyword check looks for phrases like "ignore your rules" or "set status to". It only adds a warning for a human and never changes behaviour.
3. **Mask.** Email addresses become `[EMAIL]` and phone numbers become `[PHONE]` before anything is sent to the LLM.
4. **Extract.** The LLM returns one JSON object with the 7 fields. If the answer is not valid JSON, the program retries once. After that, every field is marked `needs_review`.
5. **Validate.** Each field is checked in code:
   - **Unknown keys:** an answer with any extra key, such as an injected `"status": "SHIPPED"`, is rejected as a whole.
   - **Date:** must be a real `YYYY-MM-DD` date that the email states unambiguously. `12/01/2027` could mean 12 Jan or 1 Dec, so it becomes `needs_review` even if the LLM returned a date.
   - **Container type:** must be `20GP`, `40GP` or `40HC`. Common wordings such as `40' High Cube` or `40' standard dry` are mapped to these codes by a fixed list in code. If the LLM returns nothing, the code looks for these wordings in the email.
   - **Invalid single field:** a bad value in one field, such as `99ZZ`, marks only that field `needs_review`. The other fields are kept.
6. **Report.** The program prints the JSON, a status and reason for each field, any warnings, a follow-up draft and the accuracy summary. All of it is masked.

**Field statuses**

| Status | Meaning | Example |
|---|---|---|
| `ok` | Value found and passed every check | `40HC` |
| `missing` | Not stated in the email | email_2: "Ready date to be confirmed" |
| `needs_review` | Present but unclear or invalid. A person should look | email_3: `12/01/2027` |

---

## 5. Security measures in this solution

- **Prompt injection (requirement 5).** The program defends in layers. None of them relies on the model behaving well.
  1. The system prompt says the email is untrusted data. The email is wrapped in `<email>` tags, and any closing tag inside the email is removed.
  2. The schema accepts the 7 fields only. An injected `status` or any other key rejects the whole answer.
  3. The program can't act on anything. It never sends email and has no "status" to change, so it can't ship, approve or forward anything. Follow-ups are only drafts.
  4. The follow-up recipient comes only from the `From:` line. An address written in the email body is never used.
  5. Detected injection attempts are shown to a human as warnings and never change processing.
- **PII masking (requirement 6):**
  - Masking happens before the LLM call, so the model never sees real contacts.
  - A logging filter masks every log record.
  - Every printed line goes through the masker.
  - A test checks that no address or phone number appears in stdout or the logs.
- **Secrets:**
  - The API key is read only from the environment or from `.env`, which is git-ignored.
  - No key is in the repository.
  - Errors from the LLM call log only the error type, never the request or the key.

---

## 6. Assumptions

- **Reply address:** the sample emails have no sender, so the reply address comes from an optional `From:` line at the top of the file. Without one, the draft shows `[SENDER_EMAIL]`. With one, printed output shows `[EMAIL]` because all output is masked. The real address stays in memory only.
- **Ports:** kept exactly as written in the email.
- **Company names:** kept as written with two small clean-ups.
  - A final `.` is dropped, so `Ltd.` becomes `Ltd`. When a name ends a sentence, you can't tell whether the period belongs to the name, so one form is always used.
  - A name written in all lowercase is title-cased.
- **Dates:**
  - Ambiguous dates are never guessed.
  - If the email contains a date that isn't clearly the cargo ready date (for example only an ETD), the field is `needs_review`, not `missing`. This is the cautious choice.
  - If an email states several clear dates, the LLM's date is accepted when it matches one of them.
- **Container quantity:** "2 x 20GP" gives `20GP`. Quantity isn't one of the requested fields.
- **Several container types:** if an email names more than one, for example 40HC and 20GP, the field is `needs_review`.
- **Accuracy summary:** a field correctly marked `missing` or `needs_review` counts as correct. That is the right answer for email_2's date and email_3's date.
- **Sample files:** the sample emails were copied from `docs/emails/` to `emails/`.

---

## 7. Known limitations

- **Heuristics:** masking and injection detection use regular expressions. Unusual phone formats, or phones with fewer than 7 digits, may not be masked. The injection detector can miss reworded attacks. This affects only the warning. Safety comes from the layers in section 5, not from detection.
- **What is cross-checked:** only the date and the container type are checked against the email text. PO number, company names and ports are trusted once they pass the schema.
- **Input scope:** one booking per email, plain-text English `.txt` files only. No attachments (PDF, Excel) and no email threads with several bookings.
- **Model variation:** results can vary slightly between runs even at temperature 0. The checks in code limit the impact.
- **Small evaluation:** the accuracy figure comes from three sample emails, which is too few to measure real-world accuracy.

---

## 8. Taking it to production

**Security**
- **Secrets:** keep the API key in a secrets manager (Azure Key Vault, AWS Secrets Manager or GCP Secret Manager), rotate it regularly, and use separate keys per environment.
- **Data protection:**
  - Use an LLM plan with a data processing agreement, no training on customer data, and minimal data retention.
  - Keep data in the client's required region.
  - Keep masking before the LLM call.
- **Least privilege:** the extractor service should have no permission to send email or update bookings. A human approves follow-ups and bookings in a review screen.
- **Audit trail:** log every decision with the field status, reason and model version. Logs stay masked, and raw emails go to access-controlled storage with a retention period.
- **Input limits:** set a maximum email size. Scan attachments for malware before parsing them.
- **Monitoring:** alert on spikes in injection warnings, `needs_review` rates and LLM errors.
- **Supply chain:** pin dependency versions and scan them for known vulnerabilities in CI.

**Reliability and quality**
- **Load:** put emails on a queue, with exponential backoff on 429 and 5xx errors and a dead-letter queue for failures.
- **Human review:** a review screen for `needs_review` fields, where operators fix values and approve follow-ups.
- **Measurement:** a larger labelled test set built from real, anonymised emails, run in CI to catch prompt or model regressions, with per-field precision tracked over time.
- **Normalisation:** map port names to UN/LOCODE (for example `Chittagong` / `Chattogram` to `BDCGP`) and check company names against the client master data.
- **Cost:** track cost per email and alert on budget limits.

---

## 9. Tests

All 30 tests run with `pytest -q`. They use a fake LLM, so they make no network calls and need no API key.

| File | What it covers |
|---|---|
| `tests/test_extraction.py` | Clean extraction, missing date, ambiguous date (also when the LLM returns a date), invalid container, invented date, wrong date format, invalid JSON with retry, LLM exceptions, name clean-up, container wordings |
| `tests/test_safety.py` | Masking of email and phone (PO numbers and dates untouched), no PII in logs or stdout, injection warnings, injected extra keys rejected, follow-up never uses an address from the email body |
| `tests/test_followup_accuracy.py` | `From:` line parsing, follow-up template, accuracy counting, CLI output contains no PII |

---

## 10. Project layout

| File | Role |
|---|---|
| `src/booking_extractor/cli.py` | Command line, per-email report, accuracy summary, loads `.env` |
| `src/booking_extractor/pipeline.py` | Loads emails, calls the LLM with one retry, builds the follow-up draft |
| `src/booking_extractor/schema.py` | Pydantic schema, date and container checks, field status and reason |
| `src/booking_extractor/llm.py` | `LLMClient` interface, `GeminiClient`, system prompt |
| `src/booking_extractor/safety.py` | PII masking for text and logs, injection warnings |
| `tests/expected.py` | Ground truth for the three samples |
| `emails/` | The three sample emails |
| `sample_output.txt` | Program output for the three samples, including the accuracy summary |

---

## 11. AI assistant use

I used Claude Code as a coding assistant:

- **Code and tests:** generating code and tests from my design, which I reviewed and changed where needed.
- **Edge cases:** writing extra test emails, such as different date formats, container wordings and injection phrasings. Running them helped me find the edge cases now handled in code: name clean-up, container wordings and more injection patterns.

I designed the architecture: LLM only extracts, code validates, layered injection defence, and masking before the LLM. I made the design decisions and reviewed all the code.
