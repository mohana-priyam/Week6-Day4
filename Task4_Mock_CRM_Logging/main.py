
import os
import sqlite3
from datetime import datetime, date

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DAY4_DIR = os.path.dirname(BASE_DIR)

TASK2_DB = os.path.join(
    DAY4_DIR,
    "Task2_Personalised_Email_Drafting",
    "outputs",
    "task2_emails.db"
)

TASK3_DB = os.path.join(
    DAY4_DIR,
    "Task3_Approval_UI",
    "outputs",
    "approval.db"
)

OUTPUT_DIR = os.path.join(BASE_DIR, "outputs")

CRM_DB = os.path.join(OUTPUT_DIR, "crm.db")
SENT_FILE = os.path.join(OUTPUT_DIR, "sent_emails.txt")
AUDIT_FILE = os.path.join(OUTPUT_DIR, "audit_log.txt")

RUN_ID = "run_2026_001"
SENDER = "admin@mockcompany.com"
DAILY_LIMIT = 20


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    return con


# --------------------------------------------------
# AUDIT LOG
# --------------------------------------------------

def audit(message):
    timestamp = datetime.now().isoformat(timespec="seconds")

    line = (
        f"[{timestamp}] "
        f"[RUN: {RUN_ID}] "
        f"{message}"
    )

    print(line)

    with open(AUDIT_FILE, "a", encoding="utf-8") as file:
        file.write(line + "\n")


# --------------------------------------------------
# INITIALIZE CRM DATABASE
# --------------------------------------------------

def initialize_crm():

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    with connect(CRM_DB) as con:

        con.execute("""
            CREATE TABLE IF NOT EXISTS crm_activities (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                prospect_id INTEGER NOT NULL,

                email_subject TEXT NOT NULL,

                body TEXT NOT NULL,

                sent_at TEXT NOT NULL,

                run_id TEXT NOT NULL,

                sender TEXT NOT NULL,

                UNIQUE(prospect_id, run_id)
            )
        """)

    audit("CRM database initialized")


# --------------------------------------------------
# GET APPROVAL DECISION
# --------------------------------------------------

def get_decision(email_id):

    with connect(TASK3_DB) as con:

        row = con.execute("""
            SELECT decision
            FROM approval_decisions
            WHERE email_id = ?
            ORDER BY id DESC
            LIMIT 1
        """, (email_id,)).fetchone()

    if row:
        return row["decision"]

    return None


# --------------------------------------------------
# DAILY SENDER LIMIT
# --------------------------------------------------

def daily_sent_count():

    today = date.today().isoformat()

    with connect(CRM_DB) as con:

        row = con.execute("""
            SELECT COUNT(*) AS total
            FROM crm_activities
            WHERE sender = ?
            AND substr(sent_at, 1, 10) = ?
        """, (SENDER, today)).fetchone()

    return row["total"]


# --------------------------------------------------
# MOCK EMAIL SENDER
# --------------------------------------------------

def mock_send(email):

    with connect(CRM_DB) as con:

        existing = con.execute("""
            SELECT id
            FROM crm_activities
            WHERE prospect_id = ?
            AND run_id = ?
        """, (email["id"], RUN_ID)).fetchone()

    if existing:
        audit(
            f"IDEMPOTENCY: {email['company']} already sent and logged"
        )
        return "DUPLICATE"

    if daily_sent_count() >= DAILY_LIMIT:
        audit(
            f"DAILY LIMIT REACHED: {SENDER} cannot send more emails"
        )
        return "LIMIT_REACHED"

    if email["status"] != "APPROVED":
        audit(
            f"BLOCKED: {email['company']} is not APPROVED"
        )
        return "BLOCKED"

    sent_at = datetime.now().isoformat(timespec="seconds")

    # Save mock sent email
    with open(SENT_FILE, "a", encoding="utf-8") as file:

        file.write("\n" + "=" * 60 + "\n")

        file.write(f"Company: {email['company']}\n")
        file.write(f"Sender: {SENDER}\n")
        file.write(f"Subject: {email['subject']}\n")
        file.write(f"Body:\n{email['body']}\n")
        file.write(f"Sent At: {sent_at}\n")
        file.write(f"Run ID: {RUN_ID}\n")

    # CRM activity insertion
    with connect(CRM_DB) as con:

        cursor = con.execute("""
            INSERT OR IGNORE INTO crm_activities
            (
                prospect_id,
                email_subject,
                body,
                sent_at,
                run_id,
                sender
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            email["id"],
            email["subject"],
            email["body"],
            sent_at,
            RUN_ID,
            SENDER
        ))

        if cursor.rowcount != 1:
            audit(
                f"IDEMPOTENCY: Duplicate CRM row prevented "
                f"for {email['company']}"
            )
            return "DUPLICATE"

    # Update email status only after CRM insertion
    with connect(TASK2_DB) as con:

        con.execute("""
            UPDATE email_drafts
            SET status = 'SENT'
            WHERE id = ?
            AND run_id = ?
            AND status = 'APPROVED'
        """, (email["id"], RUN_ID))

    audit(
        f"SENT + CRM LOGGED: {email['company']} "
        f"| Prospect ID: {email['id']}"
    )

    return "SENT"


# --------------------------------------------------
# PROCESS APPROVED EMAILS
# --------------------------------------------------

def process_emails():

    if not os.path.exists(TASK2_DB):
        raise FileNotFoundError(
            f"Task 2 database missing: {TASK2_DB}"
        )

    if not os.path.exists(TASK3_DB):
        raise FileNotFoundError(
            f"Task 3 approval database missing: {TASK3_DB}"
        )

    with connect(TASK2_DB) as con:

        emails = con.execute("""
            SELECT id, company, subject, body, status
            FROM email_drafts
            WHERE run_id = ?
            ORDER BY id
        """, (RUN_ID,)).fetchall()

    results = {
        "SENT": 0,
        "REJECTED": 0,
        "NOT_APPROVED": 0,
        "DUPLICATE": 0,
        "LIMIT_REACHED": 0,
        "BLOCKED": 0
    }

    audit(f"Loaded {len(emails)} email records")

    for email_row in emails:

        email = dict(email_row)
        decision = get_decision(email["id"])

        if decision == "REJECTED":
            results["REJECTED"] += 1

            audit(
                f"REJECTED: {email['company']} "
                f"| No CRM activity created"
            )

            continue

        if decision != "APPROVED":
            results["NOT_APPROVED"] += 1

            audit(
                f"SKIPPED: {email['company']} "
                f"| Approval required"
            )

            continue

        result = mock_send(email)

        if result in results:
            results[result] += 1

    print("\n" + "=" * 55)
    print("TASK 4: MOCK CRM LOGGING SUMMARY")
    print("=" * 55)

    for key, value in results.items():
        print(f"{key}: {value}")

    with connect(CRM_DB) as con:

        total = con.execute("""
            SELECT COUNT(*)
            FROM crm_activities
            WHERE run_id = ?
        """, (RUN_ID,)).fetchone()[0]

    print(f"\nTotal CRM activities for run: {total}")

    audit(
        f"PROCESS COMPLETED | CRM rows for run: {total}"
    )


# --------------------------------------------------
# VIEW CRM ACTIVITIES
# --------------------------------------------------

def show_crm_activities():

    print("\nCRM ACTIVITIES")

    with connect(CRM_DB) as con:

        rows = con.execute("""
            SELECT prospect_id, email_subject, sent_at, run_id
            FROM crm_activities
            WHERE run_id = ?
            ORDER BY id
        """, (RUN_ID,)).fetchall()

    for row in rows:
        print(
            f"Prospect ID: {row['prospect_id']} | "
            f"Subject: {row['email_subject']} | "
            f"Sent: {row['sent_at']} | "
            f"Run: {row['run_id']}"
        )


# --------------------------------------------------
# MAIN
# --------------------------------------------------

if __name__ == "__main__":

    print("=" * 55)
    print("TASK 4: MOCK CRM LOGGING")
    print("=" * 55)

    initialize_crm()

    process_emails()

    show_crm_activities()

    print("\nOutput folder:", OUTPUT_DIR)
    print("Task 4 completed.")

