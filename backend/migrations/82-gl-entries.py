"""
migrations/82-gl-entries.py
=============================
Tahap 2 Financial Statements: buku besar permanen `gl_entries`.

  1. Menjalankan 82-gl-entries.sql (tabel, trigger penanda; tabel transaksi tidak diubah) dalam 1 transaksi.
  2. Mengisi gl_entries dari seluruh jurnal posted, SATU TRANSAKSI PER KLIEN, lalu membandingkannya dengan cara lama.

Setelah ini semua klien berada di mode "shadow": gl_entries ikut ditulis, tetapi laporan MASIH dibaca dari modul
transaksi seperti sebelumnya. Klien dipindah satu per satu lewat halaman Financial Statements > Ledger Check, dan
hanya bisa kalau selisihnya nol.

AMAN DIPANGGIL BERKALI-KALI: klien yang sudah terisi hanya disinkronkan & dibandingkan ulang; mode tidak berubah.
Jalankan saat aplikasi sepi, dan restart backend sesudahnya.

Cara termudah: migrations/run_fs_upgrade.py (urutan 82 --skema, 83, 82, 84, 85).

    cd backend
    venv\\Scripts\\python migrations\\82-gl-entries.py             semua klien
    venv\\Scripts\\python migrations\\82-gl-entries.py --skema     hanya tabel & trigger
"""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))
sys.path.insert(0, str(DIR.parent))


def main() -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv(dotenv_path=DIR.parent / ".env")
    except ImportError:
        pass
    from _history import catat_history
    import db_client as dbc
    from modules.financial_statements import gl_ledger

    raw = dbc.engine.raw_connection()
    try:
        with raw.cursor() as cur:
            cur.execute((DIR / "82-gl-entries.sql").read_text(encoding="utf-8"))
        raw.commit()
    except Exception as e:  # noqa: BLE001
        raw.rollback()
        print(f"❌ Skema gagal dipasang, tidak ada yang berubah: {e}")
        return 1
    finally:
        raw.close()
    print("✅ Tabel & trigger buku besar siap.")
    if "--skema" in sys.argv:
        catat_history(Path(__file__).name)
        return 0

    with dbc.engine.connect() as c:
        if not c.execute(dbc.text("SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND column_name = 'branch' "
                                  "AND table_name = 'financial_transaction_purchase_transactions'")).first():
            print("❌ Kolom dimensi (migration 83) belum ada. Jalankan: python migrations/run_fs_upgrade.py")
            return 1

    gagal = beda = 0
    klien = gl_ledger.daftar_klien()
    # Baris status dibuat dulu untuk semua klien: klien tanpa status dianggap klien baru oleh aplikasi.
    gl_ledger.siapkan_status(k for k, _ in klien)
    for i, (kid, nama) in enumerate(klien, 1):
        try:
            hasil = gl_ledger.sinkronkan(kid, alasan="backfill")
            cek = gl_ledger.periksa(kid)
        except Exception as e:  # noqa: BLE001
            gagal += 1
            print(f"❌ [{i}/{len(klien)}] {nama}: {e}")
            continue
        beda += 0 if cek["matched"] else 1
        print(f"{'✅' if cek['matched'] else '⚠️ '} [{i}/{len(klien)}] {nama}: {cek['ledger_lines']} baris, "
              f"{hasil['posted']} dokumen dicatat, {cek['different_documents']} dokumen berbeda, {cek['unbalanced_documents']} tidak seimbang")
    print(f"\n{len(klien)} klien, {beda} masih berbeda, {gagal} gagal. Laporan belum dipindahkan; lihat Financial Statements > Ledger Check.")
    if gagal:
        return 1
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
