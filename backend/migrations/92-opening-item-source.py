"""
migrations/92-opening-item-source.py
===================================
Menandai asal rincian saldo awal AR dan AP (daftar klien, buku besar, atau jurnal), supaya data yang lebih lengkap menggantikan
yang dibuat aplikasi tanpa dobel. Hanya menambah kolom. Jurnal, saldo, dan laporan tidak berubah.

Jalankan SETELAH 91. Aman dipanggil berkali-kali.

    cd backend
    venv\\Scripts\\python migrations\\92-opening-item-source.py
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "92-opening-item-source.sql"):
        return 1
    print("✅ Asal rincian saldo awal AR dan AP siap. Jurnal dan saldo tidak berubah.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
