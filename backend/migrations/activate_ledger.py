"""
migrations/activate_ledger.py
===============================
Memindahkan laporan Financial Statements ke buku besar permanen untuk SEMUA klien sekaligus. Sama dengan menekan
"Check now" lalu "Use the ledger for reports" di halaman Ledger Check, satu per satu.

    cd backend
    venv/bin/python migrations/activate_ledger.py          hanya memeriksa, tidak mengubah apa pun
    venv/bin/python migrations/activate_ledger.py --yes    memindahkan klien yang cocok 100%

Klien yang masih punya selisih atau jurnal tidak seimbang DILEWATI dan tetap memakai cara lama, jadi laporannya tidak
berubah. Aman dipanggil berkali-kali, backend tidak perlu dimatikan. Membatalkan: halaman Ledger Check > Go back to the
modules.
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR.parent))

OLEH = {"id": None, "nama": "System (activate_ledger)"}


def main() -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv(dotenv_path=DIR.parent / ".env")
    except ImportError:
        pass
    from modules.financial_statements import gl_ledger

    if not gl_ledger.siap():
        print("❌ Buku besar belum terpasang. Jalankan dulu: python migrations/run_fs_upgrade.py")
        return 1
    pindah = "--yes" in sys.argv
    jumlah = {"aktif": 0, "siap": 0, "lewat": 0, "gagal": 0}
    klien = gl_ledger.daftar_klien()
    for i, (kid, nama) in enumerate(klien, 1):
        awal = f"[{i}/{len(klien)}] {nama}:"
        try:
            sudah = gl_ledger.ringkasan(kid).get("mode") == "active"
            cek = gl_ledger.periksa(kid)
            bersih = cek["matched"] and not cek["unbalanced_documents"]
            if not bersih:
                jumlah["lewat"] += 1
                print(f"⚠️  {awal} dilewati, {cek['different_documents']} dokumen berbeda, {cek['unbalanced_documents']} jurnal tidak seimbang, "
                      f"{cek['different_months']} saldo bulanan berbeda{' (SUDAH AKTIF, buka Ledger Check)' if sudah else ''}")
            elif sudah:
                jumlah["aktif"] += 1
                print(f"✅ {awal} sudah memakai buku besar")
            elif pindah:
                gl_ledger.ubah_mode(kid, "active", OLEH)
                jumlah["aktif"] += 1
                print(f"✅ {awal} dipindahkan ({cek['ledger_lines']} baris cocok)")
            else:
                jumlah["siap"] += 1
                print(f"✅ {awal} cocok, siap dipindahkan ({cek['ledger_lines']} baris)")
        except Exception as e:  # noqa: BLE001
            jumlah["gagal"] += 1
            print(f"❌ {awal} {e}")
    print(f"\n{jumlah['aktif']} memakai buku besar, {jumlah['siap']} siap dipindahkan, {jumlah['lewat']} dilewati, {jumlah['gagal']} gagal.")
    if not pindah and jumlah["siap"]:
        print("Belum ada yang diubah. Untuk memindahkan yang siap: tambahkan --yes")
    return 1 if jumlah["gagal"] else 0


if __name__ == "__main__":
    sys.exit(main())
