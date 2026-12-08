
import os
import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash

app = Flask(__name__)
app.secret_key = "approval-ui-local-secret"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DAY4_DIR = os.path.dirname(BASE_DIR)

TASK2_DB = os.path.join(
    DAY4_DIR,
    "Task2_Personalised_Email_Drafting",
    "outputs",
    "task2_emails.db"
)

DB_PATH = os.path.join(BASE_DIR, "outputs", "approval.db")
RUN_ID = "run_2026_001"


def connect(db_path):
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

    with connect(DB_PATH) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS approval_decisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email_id INTEGER NOT NULL,
                company TEXT NOT NULL,
                reviewer TEXT NOT NULL,
                decision TEXT NOT NULL,
                reason TEXT,
                decided_at TEXT NOT NULL,
                UNIQUE(email_id, decision)
            )
        """)


def get_drafts():
    if not os.path.exists(TASK2_DB):
        raise FileNotFoundError(
            f"Task 2 database not found: {TASK2_DB}"
        )

    with connect(TASK2_DB) as con:
        columns = [
            row["name"]
            for row in con.execute(
                "PRAGMA table_info(email_drafts)"
            ).fetchall()
        ]

        required = {
            "id", "company", "subject", "body", "status", "run_id"
        }

        if not required.issubset(set(columns)):
            raise RuntimeError(
                "The email_drafts table does not contain the expected columns."
            )

        rows = con.execute("""
            SELECT id, company, subject, body, status, run_id
            FROM email_drafts
            WHERE run_id = ?
            ORDER BY id
        """, (RUN_ID,)).fetchall()

    return [dict(row) for row in rows]


def get_research_summary(company):
    research_db = os.path.join(
        DAY4_DIR, "Task1_Research_Step", "outputs", "research.db"
    )

    if not os.path.exists(research_db):
        return "Research summary unavailable."

    with connect(research_db) as con:
        row = con.execute("""
            SELECT notes, status
            FROM research_notes
            WHERE company = ? AND run_id = ?
            ORDER BY id DESC LIMIT 1
        """, (company, RUN_ID)).fetchone()

    if not row or row["status"] != "RESEARCHED":
        return "No research available."

    return row["notes"]


@app.route("/")
def index():
    try:
        emails = get_drafts()
    except Exception as exc:
        return f"Unable to load drafts: {exc}", 500

    with connect(DB_PATH) as con:
        decisions = {
            row["email_id"]: row["decision"]
            for row in con.execute("""
                SELECT email_id, decision
                FROM approval_decisions
                WHERE id IN (
                    SELECT MAX(id)
                    FROM approval_decisions
                    GROUP BY email_id
                )
            """).fetchall()
        }

    for email in emails:
        email["research_summary"] = get_research_summary(
            email["company"]
        )
        email["decision"] = decisions.get(email["id"], "PENDING")

    return render_template("index.html", emails=emails)


@app.route("/approve/<int:email_id>", methods=["POST"])
def approve(email_id):
    reviewer = request.form.get("reviewer", "").strip()
    if not reviewer:
        flash("Please enter the reviewer name.", "error")
        return redirect(url_for("index"))

    emails = get_drafts()
    email = next((e for e in emails if e["id"] == email_id), None)

    if not email:
        flash("Email not found.", "error")
        return redirect(url_for("index"))

    if email["status"] != "DRAFT":
        flash("Only DRAFT emails can be approved.", "error")
        return redirect(url_for("index"))

    with connect(DB_PATH) as con:
        con.execute("""
            INSERT OR IGNORE INTO approval_decisions
            (email_id, company, reviewer, decision, reason, decided_at)
            VALUES (?, ?, ?, 'APPROVED', ?, ?)
        """, (
            email_id, email["company"], reviewer,
            "Approved without changes",
            datetime.now().isoformat(timespec="seconds")
        ))

    with connect(TASK2_DB) as con:
        con.execute("""
            UPDATE email_drafts
            SET status = 'APPROVED'
            WHERE id = ? AND run_id = ? AND status = 'DRAFT'
        """, (email_id, RUN_ID))

    flash(f"{email['company']} approved.", "success")
    return redirect(url_for("index"))


@app.route("/edit-approve/<int:email_id>", methods=["POST"])
def edit_approve(email_id):
    reviewer = request.form.get("reviewer", "").strip()
    subject = request.form.get("subject", "").strip()
    body = request.form.get("body", "").strip()

    if not reviewer or not subject or not body:
        flash("Reviewer, subject and body are required.", "error")
        return redirect(url_for("index"))

    with connect(TASK2_DB) as con:
        cursor = con.execute("""
            UPDATE email_drafts
            SET subject = ?, body = ?, status = 'APPROVED'
            WHERE id = ? AND run_id = ? AND status = 'DRAFT'
        """, (subject, body, email_id, RUN_ID))

        if cursor.rowcount != 1:
            flash("Email is not an editable DRAFT.", "error")
            return redirect(url_for("index"))

        email = con.execute("""
            SELECT company FROM email_drafts WHERE id = ?
        """, (email_id,)).fetchone()

    with connect(DB_PATH) as con:
        con.execute("""
            INSERT OR IGNORE INTO approval_decisions
            (email_id, company, reviewer, decision, reason, decided_at)
            VALUES (?, ?, ?, 'APPROVED', ?, ?)
        """, (
            email_id, email["company"], reviewer,
            "Edited subject/body and approved",
            datetime.now().isoformat(timespec="seconds")
        ))

    flash("Edited email approved successfully.", "success")
    return redirect(url_for("index"))


@app.route("/reject/<int:email_id>", methods=["POST"])
def reject(email_id):
    reviewer = request.form.get("reviewer", "").strip()
    reason = request.form.get("reason", "").strip()

    if not reviewer or not reason:
        flash("Reviewer and rejection reason are required.", "error")
        return redirect(url_for("index"))

    emails = get_drafts()
    email = next((e for e in emails if e["id"] == email_id), None)

    if not email or email["status"] != "DRAFT":
        flash("Only DRAFT emails can be rejected.", "error")
        return redirect(url_for("index"))

    with connect(DB_PATH) as con:
        con.execute("""
            INSERT OR IGNORE INTO approval_decisions
            (email_id, company, reviewer, decision, reason, decided_at)
            VALUES (?, ?, ?, 'REJECTED', ?, ?)
        """, (
            email_id, email["company"], reviewer, reason,
            datetime.now().isoformat(timespec="seconds")
        ))

    with connect(TASK2_DB) as con:
        con.execute("""
            UPDATE email_drafts
            SET status = 'REJECTED'
            WHERE id = ? AND run_id = ? AND status = 'DRAFT'
        """, (email_id, RUN_ID))

    flash(f"{email['company']} rejected.", "success")
    return redirect(url_for("index"))


if __name__ == "__main__":
    initialize_database()
    app.run(debug=True)