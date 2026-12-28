# Riverton Invoice Audit

A Streamlit application that reconciles a contractor invoice against Sitetracker
job and purchase-order exports, highlights amounts that should be disputed or
reviewed internally, and drafts an AP dispute email.

The app requires a named person to approve the exact email contents before the
email tool can record a send. The send is simulated; it does not deliver mail.

## Features

- Reconciles invoice lines against Sitetracker jobs and PO lines.
- Categorizes each line as:
  - **OK to pay**
  - **Check internally**
  - **Dispute** or **Dispute excess**
- Calculates invoice totals and disputed, held, and payable amounts.
- Filters line details by site and decision.
- Generates a VP summary and subcontractor dispute email.
- Optionally uses OpenAI to draft the summary and email.
- Falls back to a deterministic template if no API key is configured or an AI
  draft fails or introduces unsupported amounts.
- Shows an audit log of simulated sends.
- Enforces a human approval gate that invalidates approval after any email edit.

## Project Structure

```text
app.py                 Streamlit dashboard and approval workflow
reconciler.py          CSV loading and invoice reconciliation logic
email_writer.py        Template and optional OpenAI draft generation
email_tool.py          Approval gate and simulated send tool
test_numbers.py        Core reconciliation and approval tests
requirements.txt       Python dependencies
data/
  CorridorLine_Invoice_MAR2026.csv
  sitetracker_jobs_export.csv
  sitetracker_po_lines_export.csv
outbox.log             Audit log of simulated sends
```

## Reconciliation Rules

A line is disputed or held when one or more of these checks applies:

- The job is missing from Sitetracker.
- The job belongs to a different vendor.
- The job is cancelled or unassigned.
- The job is scheduled or otherwise unfinished.
- The job has no PO line.
- The billed work item differs from the PO work item.
- The billed quantity or rate exceeds the PO quantity or rate.

An in-progress job that already has an end or completion date is marked
**Check internally**. Other completed, matching jobs are marked **OK to pay**.

## Setup

### 1. Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Configure optional AI drafting

AI drafting is optional. If no API key is configured, the app uses the built-in
template automatically.

Create a `.env` file in the project root:

```dotenv
OPENAI_API_KEY=your-api-key
OPENAI_MODEL=gpt-4o-mini
```

`OPENAI_MODEL` is optional and defaults to `gpt-4o-mini`.

Never commit API keys or other secrets. Add `.env` to `.gitignore` if it is not
already ignored.

### 3. Run the app

```bash
streamlit run app.py
```

Open the local URL shown by Streamlit, normally
`http://localhost:8501`.

## Using the app

1. Review the headline, invoice KPIs, disputed-amount chart, and line detail
   tables.
2. Filter the line detail by site or decision tab.
3. Review the generated VP summary and dispute email.
4. Edit the subject or body if needed.
5. Enter the approver's name and select **Approve**.
6. Select **Send email** to simulate sending the approved message.

Editing the subject or body after approval invalidates the approval. The user
must approve the exact revised text again. An approval can also only be used once.

## Email behavior and safety

`send_email` in `email_tool.py` is a stub. It:

- Creates a short simulated message ID.
- Appends the recipient, subject, and body to `outbox.log`.
- Returns a simulated sent status.

It does not connect to an SMTP server or send real email.

The AI draft is checked against reconciliation values before use. If the AI
response is incomplete or contains an unsupported dollar amount, the app uses
the template draft instead.

## Data

The app reads the bundled CSV files in `data/`:

- `CorridorLine_Invoice_MAR2026.csv`
- `sitetracker_jobs_export.csv`
- `sitetracker_po_lines_export.csv`

The reconciliation implementation expects the invoice's header rows and table
layout to remain compatible with the bundled file. Job references are normalized
to values such as `JOB-04401`.

To use new exports, update the file paths in `app.py` and `reconciler.py` or
replace the CSV files while preserving the required columns.

## Tests

Run the test suite from the project root:

```bash
pytest -q
```

The tests cover job-reference normalization, reconciliation totals and headline
data, template number accuracy, and approval-gate behavior.
