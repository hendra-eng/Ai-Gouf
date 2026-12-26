"""
migrations/87-control-accounts.py
===================================
Akun kontrol (AR, AP, Fixed Assets, Inventory) dan rincian AR / AP dari Journal Entry: 5 tabel baru dan 1 kolom baru
(nama vendor / customer di baris jurnal). Jurnal, saldo, dan laporan yang sudah ada tidak berubah.

Jalankan SETELAH 86 dan SEBELUM backend versi baru dinyalakan. Aman dipanggil berkali-kali.

    cd backend
    venv\\Scripts\\python migrations\\87-control-accounts.py
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "87-control-accounts.sql"):
        return 1
    print("✅ Tabel akun kontrol dan rincian AR / AP siap. Jurnal dan saldo tidak berubah.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
