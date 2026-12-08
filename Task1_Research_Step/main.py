import asyncio
import csv
import json
import sqlite3
import time
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "outputs"

PROSPECT_FILE = DATA_DIR / "prospects.csv"
COMPANY_FILE = DATA_DIR / "company_data.json"
DB_FILE = OUTPUT_DIR / "research.db"
AUDIT_FILE = OUTPUT_DIR / "audit_log.txt"
SUMMARY_FILE = OUTPUT_DIR / "task1_output.txt"

RUN_ID = "run_2026_001"
CONCURRENCY_LIMIT = 3

OUTPUT_DIR.mkdir(exist_ok=True)


# ------------------------------------------
# AUDIT LOG
# ------------------------------------------

def log(message):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] [RUN: {RUN_ID}] {message}"

    print(line)

    with open(AUDIT_FILE, "a", encoding="utf-8") as file:
        file.write(line + "\n")


# ------------------------------------------
# DATABASE
# ------------------------------------------

def initialize_database():
    connection = sqlite3.connect(DB_FILE)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS research_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT,
            company TEXT,
            contact_name TEXT,
            notes TEXT,
            status TEXT,
            created_at TEXT
        )
    """)

    # Make reruns of this run ID reproducible.
    connection.execute(
        "DELETE FROM research_notes WHERE run_id = ?",
        (RUN_ID,)
    )

    connection.commit()
    connection.close()

    log("Research database initialized")


def save_research(prospect, notes, status):
    connection = sqlite3.connect(DB_FILE)

    connection.execute("""
        INSERT INTO research_notes
        (run_id, company, contact_name, notes, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        RUN_ID,
        prospect["company"],
        prospect["contact_name"],
        json.dumps(notes),
        status,
        datetime.now().isoformat()
    ))

    connection.commit()
    connection.close()

    log(f"Research saved: {prospect['company']} | {status}")


# ------------------------------------------
# LOAD PROSPECTS
# ------------------------------------------

def load_prospects():
    with open(PROSPECT_FILE, "r", encoding="utf-8") as file:
        prospects = list(csv.DictReader(file))

    log(f"Loaded {len(prospects)} prospects")

    return prospects


# ------------------------------------------
# MOCK WEB SEARCH
# ------------------------------------------

with open(COMPANY_FILE, "r", encoding="utf-8") as file:
    COMPANY_DATA = json.load(file)


async def search_company(company):
    """
    Simulated web search.
    No real internet request is made.
    """

    await asyncio.sleep(0.5)

    return COMPANY_DATA.get(company)


# ------------------------------------------
# RESEARCH ONE PROSPECT
# ------------------------------------------

async def research_prospect(prospect, semaphore):
    async with semaphore:

        company = prospect["company"]

        log(f"Research started: {company}")

        try:
            result = await search_company(company)

            if result is None:
                notes = {
                    "message": "No research result found"
                }

                save_research(prospect, notes, "NO_RESEARCH")

                log(f"No research found: {company}")

                return "NO_RESEARCH"

            save_research(prospect, result, "FOUND")

            log(f"Research completed: {company}")

            return "FOUND"

        except Exception as error:
            log(f"Research failed: {company} | {error}")

            save_research(
                prospect,
                {"error": str(error)},
                "NO_RESEARCH"
            )

            return "NO_RESEARCH"


# ------------------------------------------
# RUN RESEARCH WITH CONCURRENCY LIMIT 3
# ------------------------------------------

async def run_research(prospects):
    semaphore = asyncio.Semaphore(CONCURRENCY_LIMIT)

    start = time.perf_counter()

    tasks = [
        research_prospect(prospect, semaphore)
        for prospect in prospects
    ]

    statuses = await asyncio.gather(*tasks)

    duration = time.perf_counter() - start

    researched = statuses.count("FOUND")
    missing = statuses.count("NO_RESEARCH")

    log(
        f"Research summary: {researched}/{len(prospects)} "
        f"prospects researched | {missing} no result"
    )

    log(f"Research duration: {duration:.2f} seconds")

    return researched, missing, duration


# ------------------------------------------
# MAIN
# ------------------------------------------

async def main():
    AUDIT_FILE.write_text("", encoding="utf-8")

    print("=" * 55)
    print("TASK 1: RESEARCH STEP")
    print("=" * 55)

    initialize_database()

    prospects = load_prospects()

    researched, missing, duration = await run_research(prospects)

    with open(SUMMARY_FILE, "w", encoding="utf-8") as file:
        file.write("TASK 1: RESEARCH STEP\n")
        file.write("=" * 45 + "\n")
        file.write(f"Run ID: {RUN_ID}\n")
        file.write(f"Total prospects: {len(prospects)}\n")
        file.write(f"Researched: {researched}/{len(prospects)}\n")
        file.write(f"No research result: {missing}\n")
        file.write(f"Concurrency limit: {CONCURRENCY_LIMIT}\n")
        file.write(f"Duration: {duration:.2f} seconds\n")
        file.write("Database: research.db\n")

    print("\n" + "=" * 55)
    print("TASK 1 COMPLETED")
    print("=" * 55)
    print(f"Researched {researched}/{len(prospects)} prospects")
    print(f"{missing} no result")
    print(f"Run ID: {RUN_ID}")
    print(f"Duration: {duration:.2f} seconds")
    print("Output saved successfully")


if __name__ == "__main__":
    asyncio.run(main())

