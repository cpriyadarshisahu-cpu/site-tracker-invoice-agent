from email_tool import NotApproved, approve, send_if_approved
from email_writer import build_input, template_draft, unknown_amounts
from reconciler import normalize_job_ref, run_reconciliation

df, t = run_reconciliation("data/CorridorLine_Invoice_MAR2026.csv",
                           "data/sitetracker_jobs_export.csv",
                           "data/sitetracker_po_lines_export.csv")


def test_job_refs():
    assert normalize_job_ref("04401") == "JOB-04401"
    assert normalize_job_ref("4432-R2") == "JOB-04432"


def test_totals():
    assert t["invoice_total"] == 172929.50
    assert t["disputed"] == 45705.50
    assert t["check"] == 10472.50
    assert t["ok_to_pay"] == 116751.50


def test_headline():
    assert t["headline"]["site"] == "RVT-036 Two Rivers"
    assert t["headline"]["amount"] == 33747.00
    assert t["headline"]["jobs"] == 5


def test_template_has_only_real_numbers():
    d = template_draft(df, t)
    assert unknown_amounts(d["summary"] + d["body"], build_input(df, t)) == []


def test_gate_blocks():
    try:
        send_if_approved(None, "a", "b", "c")
        assert False
    except NotApproved:
        pass
    a = approve("a", "b", "c", "Priya")
    try:
        send_if_approved(a, "a", "b", "c changed")
        assert False
    except NotApproved:
        pass