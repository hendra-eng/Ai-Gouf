"""Read-only voucher check for JE and Cash & Bank; no migration and no posting.
Run in backend: python tests/check_journal_voucher_status.py --company "USHER BEYOND DESIGN"
"""
import argparse
import sys
from pathlib import Path
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / ".env")
from db_client import engine
from sqlalchemy import text

SQL = """
WITH headers AS (
 SELECT 'journal_entry' AS module, id, management_client_id AS company_id,
        lower(coalesce(status,'')) AS status, false AS expects_reversal
 FROM financial_transaction_journal_entry_drafts WHERE deleted_at IS NULL
 UNION ALL
 SELECT 'cash_bank', id, client_id, lower(coalesce(status,'')), 
        lower(coalesce(status,''))='reversed'
 FROM financial_transaction_bank_cash_transactions WHERE deleted_at IS NULL
)
SELECT coalesce(c.nama_client,'(No company)') AS company, h.module, h.status,
       count(*) AS total,
       count(v.voucher_no) AS issued,
       count(*) FILTER (WHERE v.voucher_no IS NULL AND h.status NOT IN ('posted','partial','paid','reversed')) AS not_posted,
       count(*) FILTER (WHERE v.voucher_no IS NULL AND h.status IN ('posted','partial','paid','reversed')) AS missing_posted,
       count(*) FILTER (WHERE h.expects_reversal AND r.voucher_no IS NULL) AS missing_reversal
FROM headers h
LEFT JOIN management_clients c ON c.id=h.company_id
LEFT JOIN zafeb_journal_vouchers v ON v.source_kind=h.module AND v.source_id=h.id
 AND v.company_id=h.company_id AND v.event='original'
LEFT JOIN zafeb_journal_vouchers r ON r.source_kind=h.module AND r.source_id=h.id
 AND r.company_id=h.company_id AND r.event='reversal'
WHERE (CAST(:company AS text) IS NULL OR lower(c.nama_client)=lower(CAST(:company AS text)))
GROUP BY c.nama_client,h.module,h.status
ORDER BY c.nama_client,h.module,h.status
"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company", help="Exact company name (case-insensitive).")
    args = parser.parse_args()
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text("SET TRANSACTION READ ONLY"))
            rows = conn.execute(text(SQL), {"company": args.company}).mappings().all()
    if not rows:
        print("No matching JE / Cash & Bank records. Check the company name.")
        return
    print("company | module | status | total | issued | not_posted | missing_posted | missing_reversal")
    for row in rows:
        print(" | ".join(str(value) for value in row.values()))
    issues = sum(row["missing_posted"] + row["missing_reversal"] for row in rows)
    print(f"Actual missing posted/reversal vouchers: {issues}")
    print("Read-only check completed. No data changed.")

if __name__ == "__main__":
    main()
