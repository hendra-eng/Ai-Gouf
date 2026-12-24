"""
migrations/84-mapping-versions.py
===================================
Tahap 4 Financial Statements: mapping & laporan dibekukan saat tutup buku, plus riwayat perubahan mapping.

Tahun yang SUDAH ditutup sebelum migration ini dibekukan dengan mapping HARI INI (mapping lama tidak pernah disimpan).
Kalau laba bersihnya beda dengan yang tercatat saat ditutup, tahun itu dicetak supaya bisa diperiksa.

Jalankan SETELAH 83. Aman dipanggil berkali-kali: tahun yang sudah punya snapshot dilewati.

    cd backend
    venv\\Scripts\\python migrations\\84-mapping-versions.py
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
from _fs_upgrade import jalankan_sql, siapkan  # noqa: E402


def main() -> int:
    dbc = siapkan()
    from _history import catat_history
    if not jalankan_sql(dbc, "84-mapping-versions.sql"):
        return 1
    print("✅ Tabel snapshot tutup buku & riwayat mapping siap.")

    from modules.financial_statements import fs_snapshot
    gagal = 0
    for nama, tahun, hasil in fs_snapshot.isi_tahun_lama():
        if isinstance(hasil, Exception):
            gagal += 1
            print(f"❌ {nama} FY {tahun}: {hasil}")
        elif abs(hasil) >= 0.01:
            print(f"⚠️  {nama} FY {tahun}: dibekukan, tetapi laba bersihnya sekarang beda {hasil:,.2f} dari saat ditutup. Periksa di Closed Years.")
        else:
            print(f"✅ {nama} FY {tahun}: dibekukan, laba bersih sama dengan saat ditutup.")
    if gagal:
        return 1
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
