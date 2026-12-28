import json

import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from email_tool import OUTBOX, NotApproved, approve, fingerprint, send_if_approved
from email_writer import money, write_draft
from reconciler import run_reconciliation

load_dotenv()
st.set_page_config(page_title="Riverton Invoice Audit", layout="wide")

# ---------- Look and feel ----------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
.stApp { background: #F6F7F9; }
header[data-testid="stHeader"] { display: none; }
.block-container { padding-top: 1.5rem; max-width: 1280px; }
.topbar { display:flex; justify-content:space-between; align-items:center; padding-bottom:14px;
          border-bottom:2px solid #1E2A44; margin-bottom:20px; }
.brand { font-size:22px; font-weight:700; color:#1E2A44; }
.brand span { font-weight:400; color:#4B5563; }
.meta { font-size:13px; color:#374151; background:#E9ECF1; padding:6px 12px; border-radius:8px; }
.hero { background:#FDECEC; border:1px solid #F3C2BE; border-left:6px solid #B42318; border-radius:14px;
        padding:22px 26px; margin-bottom:20px; }
.hero .amt { font-size:44px; font-weight:700; color:#9B1C14; line-height:1.1; }
.hero .line { font-size:19px; font-weight:600; color:#4A0E0A; margin-top:4px; }
.hero .sub { font-size:14px; color:#6B1F18; margin-top:6px; }
.cards { display:grid; grid-template-columns:repeat(4,1fr); gap:14px; margin-bottom:16px; }
.card { background:#fff; border:1px solid #DDE1E7; border-radius:12px; padding:16px 18px; }
.card .lbl { font-size:12px; font-weight:700; letter-spacing:.05em; }
.card .val { font-size:26px; font-weight:700; margin:4px 0; }
.card .note { font-size:13px; color:#4B5563; }
.bar { display:flex; height:34px; border-radius:8px; overflow:hidden; margin-bottom:24px;
       font-size:13px; font-weight:600; color:#fff; }
.bar div { display:flex; align-items:center; justify-content:center; white-space:nowrap; }
.panel { background:#fff; border:1px solid #DDE1E7; border-radius:12px; padding:18px 20px; margin-bottom:14px; }
.gate { background:#EAF1FB; border:1px solid #BFD3F2; border-radius:12px; padding:14px 18px; margin:8px 0 14px; }
</style>
""", unsafe_allow_html=True)

# ---------- Data ----------
@st.cache_data
def load():
    return run_reconciliation("data/CorridorLine_Invoice_MAR2026.csv",
                              "data/sitetracker_jobs_export.csv",
                              "data/sitetracker_po_lines_export.csv")

df, t = load()
h = t["headline"]

# ---------- Header ----------
st.markdown(f"""
<div class="topbar">
  <div class="brand">Riverton Broadband <span>| Invoice Audit</span></div>
  <div class="meta">Invoice {t['invoice_no']} · {t['po_reference']} · Corridor Line Construction · {t['lines']} lines</div>
</div>""", unsafe_allow_html=True)

# ---------- Hero ----------
if h:
    statuses = ", ".join(f"{n} {s}" for s, n in h["statuses"].items())
    st.markdown(f"""
<div class="hero">
  <div class="amt">{money(h['amount'])}</div>
  <div class="line">billed at site {h['site']}. None of its {h['jobs']} jobs is finished.</div>
  <div class="sub">Sitetracker status: {statuses}</div>
</div>""", unsafe_allow_html=True)

# ---------- KPI cards ----------
st.markdown(f"""
<div class="cards">
  <div class="card" style="border-top:4px solid #4B5563">
    <div class="lbl" style="color:#4B5563">INVOICE TOTAL</div>
    <div class="val" style="color:#111827">{money(t['invoice_total'])}</div>
    <div class="note">{t['lines']} lines</div></div>
  <div class="card" style="border-top:4px solid #1E7A4F">
    <div class="lbl" style="color:#1E6B45">OK TO PAY</div>
    <div class="val" style="color:#1E6B45">{money(t['ok_to_pay'])}</div>
    <div class="note">{t['ok_pct']}% of invoice</div></div>
  <div class="card" style="border-top:4px solid #B26A00">
    <div class="lbl" style="color:#8A5200">CHECK INTERNALLY</div>
    <div class="val" style="color:#8A5200">{money(t['check'])}</div>
    <div class="note">{(df['Decision']=='Check internally').sum()} lines · records disagree</div></div>
  <div class="card" style="border-top:4px solid #B42318">
    <div class="lbl" style="color:#9B1C14">DISPUTE</div>
    <div class="val" style="color:#9B1C14">{money(t['disputed'])}</div>
    <div class="note">{df['Decision'].str.startswith('Dispute').sum()} lines · {t['disputed_pct']}% of invoice</div></div>
</div>
<div class="bar">
  <div style="width:{t['ok_pct']}%;background:#1E7A4F">OK to pay {t['ok_pct']}%</div>
  <div style="width:{t['check_pct']}%;background:#9A5C00">{t['check_pct']}%</div>
  <div style="width:{t['disputed_pct']}%;background:#B42318">Dispute {t['disputed_pct']}%</div>
</div>""", unsafe_allow_html=True)

# ---------- Disputed by site ----------
by_site = (df[df["Disputed"] > 0].groupby("Site")["Disputed"].sum().sort_values())
fig = go.Figure(go.Bar(x=by_site.values, y=by_site.index, orientation="h", marker_color="#B42318",
                       text=[money(v) for v in by_site.values], textposition="outside", cliponaxis=False))
fig.update_layout(height=230, margin=dict(l=10, r=90, t=10, b=10), plot_bgcolor="white", paper_bgcolor="white",
                  xaxis=dict(visible=False, range=[0, by_site.max() * 1.25]), font=dict(family="Inter", size=13))
st.subheader("Disputed dollars by site", anchor=False)
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

# ---------- Line detail ----------
st.subheader("Line detail", anchor=False)
money_cols = {c: st.column_config.NumberColumn(format="$%.2f") for c in
              ["Rate", "Line Total", "Disputed", "Check Internally", "OK to Pay"]}
money_cols["Reason"] = st.column_config.TextColumn(width="large")

site = st.selectbox("Filter by site", ["All sites"] + sorted(df["Site"].unique().tolist()))
view = df if site == "All sites" else df[df["Site"] == site]

tabs = st.tabs([
    f"Dispute ({view['Decision'].str.startswith('Dispute').sum()})",
    f"Check internally ({(view['Decision']=='Check internally').sum()})",
    f"OK to pay ({(view['Decision']=='OK to pay').sum()})",
    f"All lines ({len(view)})",
])
show = ["Job Ref", "Site", "Work Item", "Status", "Billed Qty", "PO Qty", "Line Total",
        "Disputed", "Check Internally", "OK to Pay", "Reason"]
with tabs[0]:
    st.dataframe(view[view["Decision"].str.startswith("Dispute")][show], hide_index=True,
                 width="stretch", column_config=money_cols)
with tabs[1]:
    st.dataframe(view[view["Decision"] == "Check internally"][show], hide_index=True,
                 width="stretch", column_config=money_cols)
with tabs[2]:
    st.dataframe(view[view["Decision"] == "OK to pay"][show], hide_index=True,
                 width="stretch", column_config=money_cols)
with tabs[3]:
    st.dataframe(view[show + ["Decision"]], hide_index=True, width="stretch", column_config=money_cols)

# ---------- Email draft ----------
st.divider()
st.subheader("Dispute email", anchor=False)

if "draft" not in st.session_state:
    with st.spinner("Drafting the summary and email..."):
        st.session_state.draft = write_draft(df, t)
d = st.session_state.draft
st.caption(d["note"])

st.markdown("**Summary for the VP**")
st.markdown(f'<div class="panel" style="white-space:pre-line">{d["summary"]}</div>', unsafe_allow_html=True)

to = d["to"]
st.text_input("To", value=to, disabled=True)
subject = st.text_input("Subject", value=d["subject"], key="subject")
body = st.text_area("Body", value=d["body"], height=360, key="body")

# ---------- Approval gate ----------
st.markdown('<div class="gate"><b>Human approval required.</b> The AI cannot send. '
            'A named person approves this exact text, and any edit after approval cancels it.</div>',
            unsafe_allow_html=True)

approval = st.session_state.get("approval")
current = fingerprint(to, subject, body)

c1, c2, c3 = st.columns([2, 1, 1])
name = c1.text_input("Your name", key="approver", label_visibility="collapsed", placeholder="Your name (approver)")
if c2.button("Approve", width="stretch"):
    try:
        st.session_state.approval = approve(to, subject, body, name)
        st.session_state.pop("sent", None)
        st.rerun()
    except NotApproved as e:
        st.warning(str(e))

approved_now = bool(approval and approval["fingerprint"] == current and not approval["used"])
if c3.button("Send email", type="primary", width="stretch", disabled=not approved_now):
    try:
        st.session_state.sent = send_if_approved(approval, to, subject, body)
    except NotApproved as e:
        st.error(str(e))

if approved_now:
    st.success(f"Approved by {approval['by']} at {approval['at']}. Ready to send.")
elif approval and approval["fingerprint"] != current:
    st.warning("The email changed after approval. Approve it again before sending.")
elif not st.session_state.get("sent"):
    st.info("Not approved yet.")

if st.session_state.get("sent"):
    s = st.session_state.sent
    st.success(f"Sent (simulated). Status: {s['status']} · Message ID: {s['message_id']}")

with st.expander("Audit log: what send_email received"):
    if OUTBOX.exists():
        for line in reversed(OUTBOX.read_text(encoding="utf-8").strip().splitlines()[-5:]):
            st.json(json.loads(line))
    else:
        st.caption("Nothing sent yet.")