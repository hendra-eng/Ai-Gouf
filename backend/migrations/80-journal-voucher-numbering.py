"""Run once during maintenance, after migrations 1–79 and DB backup. Safe to rerun."""
from pathlib import Path
import sys
from dotenv import load_dotenv
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / ".env")
from db_client import engine
from sqlalchemy import text

if __name__ == "__main__":
    with engine.begin() as conn:
        with conn.connection.cursor() as cursor:
            cursor.execute(Path(__file__).with_suffix(".sql").read_text())
        rows = conn.execute(text("SELECT source_kind, count(voucher_no) AS numbered, count(*) FILTER (WHERE company_id IS NULL) AS no_company FROM zafeb_journal_vouchers GROUP BY source_kind ORDER BY source_kind")).all()
        for row in rows:
            print(row)
    print("Journal voucher migration committed successfully.")
