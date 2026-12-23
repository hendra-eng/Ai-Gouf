"""Transactional migration. Run during maintenance after backing up DB.
Keeps all rows and historical purchase numbers; only never-finalized deleted drafts release numbers.
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1] / ".env")
from db_client import engine
from sqlalchemy import text

def main():
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE financial_transaction_purchase_transaction_lines ADD COLUMN IF NOT EXISTS input_unit_price numeric(24,6)"))
        # The old uniqueness constraint is removed only inside the same transaction as its replacement.
        conn.execute(text("LOCK TABLE financial_transaction_purchase_transactions IN ACCESS EXCLUSIVE MODE"))
        conn.execute(text("ALTER TABLE financial_transaction_purchase_transactions DROP CONSTRAINT IF EXISTS uq_purchase_transactions_client_no"))
        conn.execute(text("DROP INDEX IF EXISTS uq_purchase_transactions_client_no"))
        conn.execute(text("""CREATE UNIQUE INDEX uq_purchase_transactions_client_no
        ON financial_transaction_purchase_transactions (client_id, purchase_no)
        WHERE NOT (deleted_at IS NOT NULL AND status = 'draft' AND posted_at IS NULL AND posting_date IS NULL AND journal_entry_id IS NULL AND approved_at IS NULL AND is_opening_balance IS FALSE)"""))
    print("Purchase migration committed successfully.")

if __name__ == "__main__":
    main()
