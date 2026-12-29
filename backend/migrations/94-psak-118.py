"""
migrations/94-psak-118.py
==============================
Tempat simpan pengaturan PSAK 118 (kategori akun, aktivitas bisnis utama, ukuran kinerja). Hanya menambah tabel baru.
Jurnal, saldo, dan laporan lain tidak berubah.

Jalankan SETELAH 93. Aman dipanggil berkali-kali.

    cd backend
    venv\\Scripts\\python migrations\\94-psak-118.py
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "94-psak-118.sql"):
        return 1
    print("✅ PSAK 118 siap dipakai. Jurnal dan saldo tidak berubah.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
