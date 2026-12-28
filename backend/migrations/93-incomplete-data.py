"""
migrations/93-incomplete-data.py
===================================
Data upload yang belum lengkap tetap diterima dan ditandai (-), lalu diganti saat file yang lebih lengkap diupload. Hanya menambah kolom
dan melonggarkan dua aturan. Jurnal, saldo, dan laporan tidak berubah.

Jalankan SETELAH 92. Aman dipanggil berkali-kali.

    cd backend
    venv\\Scripts\\python migrations\\93-incomplete-data.py
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "93-incomplete-data.sql"):
        return 1
    print("✅ Upload dengan data yang belum lengkap siap dipakai. Jurnal dan saldo tidak berubah.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
