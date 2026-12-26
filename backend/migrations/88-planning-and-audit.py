"""
migrations/88-planning-and-audit.py
===================================
Tempat simpan Budget & Forecast dan Audit Center: 6 tabel baru.
Jurnal, saldo, dan laporan yang sudah ada tidak berubah.

Jalankan SETELAH 87 dan SEBELUM backend versi baru dinyalakan. Aman dipanggil berkali-kali.

    cd backend
    venv\\Scripts\\python migrations\\88-planning-and-audit.py
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "88-planning-and-audit.sql"):
        return 1
    print("✅ Tabel anggaran dan audit siap. Jurnal dan saldo tidak berubah.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
