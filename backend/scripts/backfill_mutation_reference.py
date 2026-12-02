"""
scripts/backfill_mutation_reference.py
======================================
Isi kolom financial_transaction_bank_cash_mutations.reference untuk mutasi yang SUDAH ter-upload
(sebelum migration 66), dengan membaca ulang file PDF rekening koran aslinya.

Pencocokan aman: statement dicari lewat NAMA FILE, lalu tiap baris dicocokkan lewat row_hash
(hash yang sama dengan saat upload). Hanya mengisi mutasi yang referensinya masih kosong.
Tidak mengubah transaksi/jurnal apa pun. Default DRY-RUN; tambahkan --apply untuk menyimpan.

Cara pakai (di server, dari folder backend):
    venv/bin/python migrations/66-add_bank_cash_mutation_reference.py        # sekali
    venv/bin/python scripts/backfill_mutation_reference.py "PT YONISO MASIKARA" /path/folder_pdf
    venv/bin/python scripts/backfill_mutation_reference.py "PT YONISO MASIKARA" /path/folder_pdf --apply
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from dotenv import load_dotenv
    load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

from sqlalchemy import text
from sqlalchemy.orm import Session

from db_client import engine
from modules.transactions import bank_statement_parser as bsp
from modules.transactions.bank_cash_v1 import _kandidat_template


def main(argv) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    terapkan = "--apply" in argv
    if len(args) != 2:
        print(__doc__)
        return 1
    nama_klien, folder = args[0], Path(args[1])
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in (".pdf", ".xlsx", ".xls", ".csv"))
    if not files:
        print(f"Tidak ada file rekening koran di {folder}")
        return 1

    total_isi = 0
    with Session(engine) as s:
        cid = s.execute(text("SELECT id::text FROM management_clients WHERE deleted_at IS NULL AND upper(trim(nama_client)) = upper(trim(:n)) LIMIT 1"),
                        {"n": nama_klien}).scalar()
        if not cid:
            print(f"Klien '{nama_klien}' tidak ditemukan.")
            return 1
        for f in files:
            st = s.execute(text("""SELECT id::text AS id, bank_coa_id::text AS b FROM financial_transaction_bank_cash_statements
                                   WHERE client_id = :c AND file_name = :f AND deleted_at IS NULL ORDER BY created_at DESC LIMIT 1"""),
                           {"c": cid, "f": f.name}).mappings().first()
            if not st:
                print(f"[lewati] {f.name}: belum pernah di-upload untuk klien ini.")
                continue
            try:
                ex = bsp.ekstrak_rekening_koran(f.read_bytes(), f.name, None, _kandidat_template(s, cid, bsp.deteksi_tipe(f.name)))
            except bsp.ParserError as e:
                print(f"[gagal]  {f.name}: {e.message}")
                continue
            bsp.beri_hash(st["b"], ex["records"])
            ada = [r for r in ex["records"] if (r.get("reference") or "").strip() and r.get("row_hash")]
            terisi = 0
            for r in ada:
                hasil = s.execute(text("""UPDATE financial_transaction_bank_cash_mutations SET reference = :r
                                          WHERE client_id = :c AND statement_id = :s AND row_hash = :h
                                            AND deleted_at IS NULL AND (reference IS NULL OR reference = '')"""),
                                  {"r": r["reference"].strip()[:255], "c": cid, "s": st["id"], "h": r["row_hash"]})
                terisi += hasil.rowcount
            total_isi += terisi
            print(f"[ok]     {f.name}: {len(ex['records'])} baris dibaca, {len(ada)} punya referensi, {terisi} mutasi diisi.")
        if terapkan:
            s.commit()
            print(f"\nSELESAI (disimpan): {total_isi} mutasi diisi.")
        else:
            s.rollback()
            print(f"\nDRY-RUN: {total_isi} mutasi AKAN diisi. Jalankan lagi dengan --apply untuk menyimpan.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
