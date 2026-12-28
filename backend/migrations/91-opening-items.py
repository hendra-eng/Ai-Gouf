"""
migrations/91-opening-items.py
===================================
Tempat simpan invoice dan tagihan yang belum lunas per saldo awal (upload di halaman AR dan AP).
Hanya menambah tabel kosong. Jurnal, saldo, dan laporan tidak berubah.

Jalankan SETELAH 90. Aman dipanggil berkali-kali.

    cd backend
    venv\\Scripts\\python migrations\\91-opening-items.py
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "91-opening-items.sql"):
        return 1
    print("✅ Rincian saldo awal AR dan AP siap. Jurnal dan saldo tidak berubah.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
