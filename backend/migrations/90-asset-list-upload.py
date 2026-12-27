"""
migrations/90-asset-list-upload.py
===================================
Kolom untuk upload daftar aset di halaman Fixed Assets: akumulasi awal sampai tanggal berapa, dan asal upload tiap aset.
Hanya menambah kolom kosong. Aset, jurnal, dan saldo tidak berubah.

Jalankan SETELAH 89. Aman dipanggil berkali-kali.

    cd backend
    venv\\Scripts\\python migrations\\90-asset-list-upload.py
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "90-asset-list-upload.sql"):
        return 1
    print("✅ Upload daftar aset siap. Aset, jurnal, dan saldo tidak berubah.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
