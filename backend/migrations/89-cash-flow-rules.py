"""
migrations/89-cash-flow-rules.py
===================================
Aturan arus kas bawaan: penyusutan masuk penyesuaian non-kas (bukan investasi), persediaan hotel / dagang punya barisnya sendiri.
Jurnal, saldo, dan total laporan tidak berubah; hanya penempatan barisnya di Cash Flow.

Jalankan SETELAH 88. Aman dipanggil berkali-kali.

    cd backend
    venv\\Scripts\\python migrations\\89-cash-flow-rules.py
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "89-cash-flow-rules.sql"):
        return 1
    print("✅ Aturan arus kas siap. Jurnal dan saldo tidak berubah.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
