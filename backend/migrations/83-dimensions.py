"""
migrations/83-dimensions.py
=============================
Tahap 3 Financial Statements: cabang, departemen, proyek, cost center untuk Purchase, Cash & Bank, Journal Entry,
Inventory; daftar dimensi per klien; penandaan dokumen yang sudah posted; baris arus kas langsung per akun.

Jalankan SETELAH 82 dan SEBELUM menyalakan backend versi baru (kolomnya dibaca aplikasi). Aman dipanggil berkali-kali.

    cd backend
    venv\\Scripts\\python migrations\\83-dimensions.py
"""

import importlib.util
import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def _pasang_ulang_penjaga(cur) -> None:
    """Dimensi di header Purchase & Cash & Bank ikut dilindungi penjaga transaksi posted (migration 71)."""
    cur.execute("SELECT to_regproc('tx_v5_guard_header') IS NOT NULL")
    if not cur.fetchone()[0]:
        return
    spec = importlib.util.spec_from_file_location("m71", DIR / "71-transaction-integrity.py")
    m71 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m71)
    for table, *args in m71.HEADERS:
        if table in ("financial_transaction_purchase_transactions", "financial_transaction_bank_cash_transactions"):
            nilai = ",".join("'" + v + "'" for v in args)
            cur.execute(f"DROP TRIGGER IF EXISTS trg_tx_v5_guard ON {table}")
            cur.execute(f"CREATE TRIGGER trg_tx_v5_guard BEFORE INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION tx_v5_guard_header({nilai})")


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "83-dimensions.sql", _pasang_ulang_penjaga):
        return 1
    print("✅ Kolom dimensi, daftar dimensi, dan penandaan dokumen posted siap.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
