import json
import os
import re

RECIPIENT = "ap@corridorline.example"

SYSTEM_PROMPT = """You are an accounts-payable analyst at Riverton Broadband Partners.
You write two things from a reconciliation that code has already done:
1. A short summary for Riverton's VP of Construction.
2. A dispute email to the subcontractor, Corridor Line Construction.

Hard rules:
- Use only numbers that appear in the input. Never add, round or recalculate. Copy amounts exactly as written.
- Lines marked "Check internally" are an internal question. Do not mention them in the email to the vendor.
- You cannot send email. You only draft it.

VP summary: at most 5 short lines starting with "- ". Line 1 is the headline site, its amount, and that none of its jobs is finished. Then the amount to dispute and its share, the amount to check internally, the amount safe to pay, and one recommended action.

Email: firm, factual, polite. Open with the invoice number and the amount on hold. List each disputed line on its own line (job ref, site, work item, amount, reason), grouped as: work not finished, cancelled job, quantity above PO. Say the undisputed balance will be paid on normal terms. Ask for a corrected invoice or completion evidence. Sign off as "Accounts Payable, Riverton Broadband Partners".

Reply in exactly this format:
<summary>...</summary>
<subject>...</subject>
<email>...</email>"""


def money(x) -> str:
    return f"${x:,.2f}"


def build_input(df, t) -> dict:
    flagged = df[df["Decision"] != "OK to pay"]
    h = t["headline"]
    return {
        "invoice": t["invoice_no"], "period": t["period"], "po": t["po_reference"],
        "invoice_total": money(t["invoice_total"]), "dispute": money(t["disputed"]),
        "dispute_pct": f"{t['disputed_pct']}%", "check_internally": money(t["check"]),
        "ok_to_pay": money(t["ok_to_pay"]),
        "headline": {"site": h["site"], "amount": money(h["amount"]), "jobs": h["jobs"],
                     "statuses": h["statuses"]} if h else None,
        "lines": [{"job_ref": r["Job Ref"], "site": r["Site"], "work_item": r["Work Item"],
                   "status": r["Status"], "decision": r["Decision"],
                   "amount": money(r["Disputed"] or r["Check Internally"]), "reason": r["Reason"]}
                  for _, r in flagged.iterrows()],
    }


def unknown_amounts(text, data) -> list:
    """Dollar figures in the draft that are not in the reconciliation results."""
    allowed = set(re.findall(r"\$[\d,]+\.\d{2}", json.dumps(data)))
    found = re.findall(r"\$[\d,]+(?:\.\d{2})?", text)
    return [f for f in found if (f if "." in f else f + ".00") not in allowed]


def template_draft(df, t) -> dict:
    h = t["headline"]
    d = df[df["Decision"].str.startswith("Dispute")]
    summary = "\n".join([
        f"- {h['site']}: {money(h['amount'])} billed across {h['jobs']} jobs. None is finished in Sitetracker." if h else "- See disputed lines below.",
        f"- Dispute {money(t['disputed'])} ({t['disputed_pct']}% of the invoice).",
        f"- Check internally: {money(t['check'])} (In Progress jobs that already have completion dates).",
        f"- Safe to pay now: {money(t['ok_to_pay'])}.",
        f"- Recommended: hold {money(t['disputed'])} and send the dispute below.",
    ])
    groups = [
        ("Work not finished according to Sitetracker", d[d["Status"].isin(["Scheduled", "Unassigned", "In Progress"])]),
        ("Job cancelled", d[d["Status"] == "Cancelled"]),
        ("Quantity above the purchase order", d[d["Status"] == "Completed"]),
    ]
    lines = ["Hello Corridor Line team,", "",
             f"We have reviewed invoice {t['invoice_no']} ({t['period']}, {t['po_reference']}) against our job records. "
             f"We are holding {money(t['disputed'])} for the lines below. The rest of the invoice will be processed on normal terms."]
    for title, rows in groups:
        if len(rows):
            lines += ["", f"{title}:"]
            lines += [f"- {r['Job Ref']} | {r['Site']} | {r['Work Item']} | {money(r['Disputed'])} | {r['Reason']}"
                      for _, r in rows.iterrows()]
    lines += ["", "Please send a corrected invoice, or completion evidence (photos, as-builts or signed tickets) "
                  "for any line you believe is complete.", "", "Thank you,", "Accounts Payable, Riverton Broadband Partners"]
    return {"summary": summary,
            "subject": f"Invoice {t['invoice_no']}: {money(t['disputed'])} on hold pending review",
            "body": "\n".join(lines)}


def ai_draft(data) -> dict:
    from openai import OpenAI
    client = OpenAI()
    resp = client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        temperature=0.2,
        messages=[{"role": "system", "content": SYSTEM_PROMPT},
                  {"role": "user", "content": json.dumps(data, indent=2)}],
    )
    text = resp.choices[0].message.content or ""

    def grab(tag):
        m = re.search(rf"<{tag}>\s*(.*?)\s*</{tag}>", text, re.S)
        return m.group(1).strip() if m else ""
    return {"summary": grab("summary"), "subject": grab("subject"), "body": grab("email")}


def write_draft(df, t) -> dict:
    """AI draft if a key is set and the draft passes the number check; template otherwise."""
    data = build_input(df, t)
    note = "No OPENAI_API_KEY found, so the built-in template was used."
    if os.getenv("OPENAI_API_KEY"):
        try:
            out = ai_draft(data)
            if not all(out.values()):
                note = "The AI reply was incomplete, so the template was used."
            elif unknown_amounts(out["summary"] + out["body"], data):
                note = "The AI used a number that isn't in the data, so the template was used."
            else:
                return {**out, "to": RECIPIENT, "source": "AI", "note": "Written by AI. Every figure was checked against the results."}
        except Exception as e:
            note = f"The AI call failed ({type(e).__name__}), so the template was used."
    return {**template_draft(df, t), "to": RECIPIENT, "source": "Template", "note": note}