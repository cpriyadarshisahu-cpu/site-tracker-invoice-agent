import hashlib
import json
import uuid
from datetime import datetime
from pathlib import Path

OUTBOX = Path(__file__).parent / "outbox.log"


def send_email(to: str, subject: str, body: str) -> dict:
    """Stub from send_email_tool_spec.md. It does not send mail: it logs and returns success."""
    message_id = f"msg_{uuid.uuid4().hex[:4]}"
    record = {"time": datetime.now().isoformat(timespec="seconds"), "message_id": message_id,
              "to": to, "subject": subject, "body": body}
    with OUTBOX.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    print(f"[send_email] {message_id} -> {to}: {subject}")
    return {"status": "sent", "message_id": message_id}


# ---------------- The approval gate ----------------
# The AI never gets send_email. The only way to call it is send_if_approved(),
# which refuses unless a named person approved this exact message.

class NotApproved(Exception):
    pass


def fingerprint(to, subject, body) -> str:
    return hashlib.sha256(f"{to}|{subject}|{body}".encode()).hexdigest()


def approve(to, subject, body, approver) -> dict:
    if not approver.strip():
        raise NotApproved("Type your name before approving.")
    return {"fingerprint": fingerprint(to, subject, body), "by": approver.strip(),
            "at": datetime.now().strftime("%H:%M:%S"), "used": False}


def send_if_approved(approval, to, subject, body) -> dict:
    if not approval:
        raise NotApproved("No approval on record. Nothing was sent.")
    if approval["used"]:
        raise NotApproved("This approval was already used. Approve again to resend.")
    if approval["fingerprint"] != fingerprint(to, subject, body):
        raise NotApproved("The email changed after it was approved. Approve it again.")
    result = send_email(to, subject, body)
    approval["used"] = True
    return result