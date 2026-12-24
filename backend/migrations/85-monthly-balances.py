"""
migrations/85-monthly-balances.py
===================================
Tahap 5 Financial Statements: saldo per akun per bulan (`gl_monthly_balances`), diperbarui bersama setiap posting.

Laporan klien yang buku besarnya sudah "active" membaca saldo bulanan ini, bukan seluruh jurnal. Klien "shadow" tidak
berubah. Jalankan SETELAH 82. Aman dipanggil berkali-kali (saldonya dihitung ulang dari buku besar).

    cd backend
    venv\\Scripts\\python migrations\\85-monthly-balances.py
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "85-monthly-balances.sql"):
        return 1
    from modules.financial_statements import gl_ledger, saldo_bulanan
    beda = 0
    for kid, nama in gl_ledger.daftar_klien():
        n = saldo_bulanan.periksa(kid)
        beda += bool(n)
        if n:
            print(f"❌ {nama}: {n} saldo bulanan tidak sama dengan buku besar")
    if beda:
        return 1
    print("✅ Saldo bulanan siap dan sama dengan buku besar untuk semua klien.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
