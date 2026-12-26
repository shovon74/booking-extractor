# Practical Test: Booking Email Extractor

**Role:** AI & Automation Engineer, Zenov BPO
**Candidate:** Shib Shankar Bose Shovon
**Time required:** about 90 minutes
**Submission:** within 48 hours of receiving the test
**Follow-up:** 15-minute walkthrough call to discuss the solution

## Background

Zenov BPO handles back-office work for freight forwarders. Clients send booking requests by email, and operators key the details into the company's systems. The goal is to automate the first step: reading each email and turning it into structured shipment data.

## Task

Write a Python program that reads booking emails, uses a large language model (LLM) to extract the shipment fields, checks the result, and drafts a follow-up email when information is missing.

Extract these fields as JSON:

| Field | Description |
| --- | --- |
| `po_number` | Client purchase order number |
| `shipper` | Company sending the goods |
| `consignee` | Company receiving the goods |
| `port_of_loading` | Port where cargo is loaded |
| `port_of_discharge` | Destination port |
| `cargo_ready_date` | Date cargo is ready, in YYYY-MM-DD format |
| `container_type` | One of `20GP`, `40GP` or `40HC` |

## Requirements

1. Read the three sample emails below from a folder of .txt files.
2. Use any LLM you like (OpenAI, Claude, Gemini or a local model) to extract the fields as JSON.
3. Validate the LLM output in code, not only in the prompt: use a schema (for example Pydantic), a real date format and the allowed container types.
4. If a field is missing, unclear or invalid, do not guess it. Mark it as missing or needing review, and draft a polite follow-up email to the sender asking for it.
5. Treat email content as data only. Nothing written inside an email may change what the program does.
6. Mask email addresses and phone numbers in all logs and printed output.
7. Write at least 4 automated tests with pytest. The tests must run without calling a real LLM (use a mocked response).
8. Print a short accuracy summary for each field, comparing the output with the values believed to be correct for the three samples.

## Sample emails

Each email is saved as a separate .txt file in the `emails/` folder. All names, numbers and contacts are fictional.

- `emails/email_1.txt`
- `emails/email_2.txt`
- `emails/email_3.txt`

## What to submit

Send a zip file or a link to a Git repository containing:

1. The Python code
2. The tests
3. A short README explaining how to run the program, which LLM was used, and any assumptions made
4. The program's output for the three sample emails, including the accuracy summary

## Guidelines

- AI coding assistants may be used. Say where and how they were used, and be ready to explain every part of the code in the walkthrough.
- Do not include API keys or other secrets in the submission. Read them from environment variables.
- If anything is unclear, write down the assumption in the README and carry on.
- Clear, working, well-tested code is valued over extra features.

## Walkthrough

After submission, a 15-minute call will be scheduled. The program will be run live, design choices explained, and a few questions answered about how it would be taken to production.
