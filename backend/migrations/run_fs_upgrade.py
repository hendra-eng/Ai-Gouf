"""
migrations/run_fs_upgrade.py
==============================
Satu perintah untuk semua migration Financial Statements tahap 1-5 (81 s.d. 85) dalam urutan yang benar.

Aman dipanggil berkali-kali: yang sudah pernah dijalankan hanya diperiksa ulang. Berhenti di langkah pertama yang gagal;
perbaiki lalu jalankan lagi dari awal.

    1. Hentikan backend.
    2. cd backend
       venv\\Scripts\\python migrations\\run_fs_upgrade.py
    3. Nyalakan backend versi baru.
"""

import subprocess
import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
LANGKAH = [
    ("81-sales-period-lock-partial-paid.py", "Kunci periode untuk invoice yang dibayar sebagian / lunas"),
    ("82-gl-entries.py --skema", "Buku besar permanen: tabel"),
    ("83-dimensions.py", "Cabang, departemen, proyek, cost center"),
    ("82-gl-entries.py", "Buku besar permanen: isi dari jurnal posted (paling lama)"),  # membaca kolom dari 83
    ("84-mapping-versions.py", "Mapping & laporan beku saat tutup buku"),
    ("85-monthly-balances.py", "Saldo bulanan"),
]


def main() -> int:
    for i, (nama, arti) in enumerate(LANGKAH, 1):
        print(f"\n===== {i}/{len(LANGKAH)}  {nama} -- {arti}", flush=True)
        if subprocess.call([sys.executable, str(DIR / nama.split()[0]), *nama.split()[1:]], cwd=str(DIR.parent)) != 0:
            print(f"\n❌ Berhenti di {nama}. Langkah sesudahnya belum dijalankan. JANGAN nyalakan backend versi baru dulu.")
            return 1
    print("\n✅ Semua selesai. Nyalakan backend.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
