import csv
import re

import pandas as pd

VENDOR = "Corridor Line Construction LLC"


def normalize_job_ref(ref) -> str:
    """'04401' -> 'JOB-04401', '4432-R2' -> 'JOB-04432'."""
    text = str(ref).strip().upper()
    text = re.sub(r"-R\d+$", "", text)      # drop revision suffix like -R2
    digits = re.sub(r"\D", "", text)         # keep only the digits
    return f"JOB-{int(digits):05d}" if digits else ""


def load_invoice(path):
    """Read the invoice: 6 header rows, then the table, then a total row."""
    with open(path, newline="", encoding="utf-8-sig") as invoice_file:
        reader = csv.reader(invoice_file)
        header = [next(reader, []) for _ in range(6)]
    info = {row[0]: row[1] for row in header if len(row) > 1 and row[0] and row[1]}

    inv = pd.read_csv(path, skiprows=6, dtype={"Job Ref": str})
    inv = inv.dropna(subset=["Job Ref"])     # drops the blank and INVOICE TOTAL rows
    for col in ["Qty", "Rate", "Line Total"]:
        inv[col] = pd.to_numeric(inv[col], errors="coerce")
    return info, inv


def run_reconciliation(invoice_path, jobs_path, po_path):
    info, inv = load_invoice(invoice_path)
    jobs = pd.read_csv(jobs_path, dtype=str).fillna("")
    po = pd.read_csv(po_path)

    inv["Job #"] = inv["Job Ref"].apply(normalize_job_ref)

    jobs = jobs.rename(columns={
        "sitetracker__Job_Number__c": "Job #",
        "sitetracker__Job_Status__c": "Status",
        "sitetracker__Vendor__r.Name": "Vendor",
        "sitetracker__Actual_End__c": "Actual End",
        "sitetracker__st_Job_Completion_Date__c": "Completion Date",
    })[["Job #", "Status", "Vendor", "Actual End", "Completion Date"]]

    po = po.rename(columns={
        "sitetracker__st_Job__r.sitetracker__Job_Number__c": "Job #",
        "Work_Item_Code__c": "PO Work Item",
        "sitetracker__Quantity__c": "PO Qty",
        "sitetracker__Unit_Price__c": "PO Rate",
    })[["Job #", "PO Work Item", "PO Qty", "PO Rate"]]

    df = inv.merge(jobs, on="Job #", how="left").merge(po, on="Job #", how="left")

    decisions, disputed, held, reasons = [], [], [], []
    for _, r in df.iterrows():
        status = r["Status"] if isinstance(r["Status"], str) and r["Status"] else "Not found"
        has_date = bool(str(r["Completion Date"]).strip() or str(r["Actual End"]).strip()) if status != "Not found" else False
        total, qty, rate = r["Line Total"], r["Qty"], r["Rate"]

        if status == "Not found":
            d, amt, h, why = "Dispute", total, 0, "Job not found in Sitetracker"
        elif r["Vendor"] != VENDOR:
            d, amt, h, why = "Dispute", total, 0, f"Job belongs to {r['Vendor']}"
        elif status == "Cancelled":
            d, amt, h, why = "Dispute", total, 0, "Job was cancelled"
        elif status == "Unassigned":
            d, amt, h, why = "Dispute", total, 0, "No crew assigned"
        elif status == "Scheduled":
            d, amt, h, why = "Dispute", total, 0, "Not started: job is Scheduled"
        elif status == "In Progress" and not has_date:
            d, amt, h, why = "Dispute", total, 0, "Not finished: In Progress, no completion date"
        elif status == "In Progress" and has_date:
            d, amt, h, why = "Check internally", 0, total, "In Progress but has a completion date"
        elif pd.isna(r["PO Qty"]):
            d, amt, h, why = "Dispute", total, 0, "No PO line for this job"
        elif r["PO Work Item"] != r["Work Item"]:
            d, amt, h, why = "Dispute", total, 0, f"Work item differs from PO ({r['PO Work Item']})"
        elif qty > r["PO Qty"]:
            d, amt, h = "Dispute excess", (qty - r["PO Qty"]) * min(rate, r["PO Rate"]), 0
            why = f"Billed {qty:g} vs PO {r['PO Qty']:g}"
        elif rate > r["PO Rate"]:
            d, amt, h, why = "Dispute excess", (rate - r["PO Rate"]) * qty, 0, f"Rate {rate} above PO {r['PO Rate']}"
        else:
            d, amt, h, why = "OK to pay", 0, 0, "Matches job and PO"

        decisions.append(d)
        disputed.append(round(float(amt), 2))
        held.append(round(float(h), 2))
        reasons.append(why)

    df["Status"] = df["Status"].replace("", "Not found").fillna("Not found")
    df["Decision"] = decisions
    df["Disputed"] = disputed
    df["Check Internally"] = held
    df["OK to Pay"] = (df["Line Total"] - df["Disputed"] - df["Check Internally"]).round(2)
    df["Reason"] = reasons

    df = df.rename(columns={"Location": "Site", "Qty": "Billed Qty"})
    df = df[["Job Ref", "Job #", "Site", "Work Item", "Status", "Billed Qty", "PO Qty",
             "Rate", "Line Total", "Decision", "Disputed", "Check Internally", "OK to Pay", "Reason"]]

    total = round(float(df["Line Total"].sum()), 2)
    totals = {
        "invoice_no": info.get("Invoice No", ""),
        "period": info.get("Period", ""),
        "po_reference": info.get("PO Reference", ""),
        "lines": len(df),
        "invoice_total": total,
        "disputed": round(float(df["Disputed"].sum()), 2),
        "check": round(float(df["Check Internally"].sum()), 2),
        "ok_to_pay": round(float(df["OK to Pay"].sum()), 2),
    }
    totals["disputed_pct"] = round(100 * totals["disputed"] / total, 1)
    totals["check_pct"] = round(100 * totals["check"] / total, 1)
    totals["ok_pct"] = round(100 * totals["ok_to_pay"] / total, 1)
    totals["headline"] = headline(df)
    return df, totals


def headline(df):
    """The site with the most money billed for unfinished work."""
    unfinished = df[(df["Decision"] == "Dispute") & (df["Status"] != "Completed")]
    if unfinished.empty:
        return None
    site = unfinished.groupby("Site")["Disputed"].sum().idxmax()
    rows = unfinished[unfinished["Site"] == site]
    return {
        "site": site,
        "amount": round(float(rows["Disputed"].sum()), 2),
        "jobs": len(rows),
        "all_jobs_at_site": int((df["Site"] == site).sum()),
        "statuses": rows["Status"].value_counts().to_dict(),
    }


if __name__ == "__main__":
    df, t = run_reconciliation("data/CorridorLine_Invoice_MAR2026.csv",
                               "data/sitetracker_jobs_export.csv",
                               "data/sitetracker_po_lines_export.csv")
    print(df[df["Decision"] != "OK to pay"][["Job Ref", "Status", "Decision", "Disputed", "Check Internally"]].to_string(index=False))
    for k, v in t.items():
        print(f"{k:15} {v}")