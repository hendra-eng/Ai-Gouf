"""
migrations/86-import-packages.py
==================================
Import Center: satu file (banyak sheet) untuk semua modul transaksi. Menambah tabel tx_import_center_packages dan kolom
package_id di tx_import_center_batches. Tidak mengubah data yang sudah ada.

Jalankan SETELAH 74 dan SEBELUM menyalakan backend versi baru (kolomnya dibaca aplikasi). Aman dipanggil berkali-kali.

    cd backend
    venv/bin/python migrations/86-import-packages.py
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "86-import-packages.sql"):
        return 1
    print("✅ Import Center siap menerima satu file untuk semua modul.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
