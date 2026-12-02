"""
scripts/backfill_mutation_reference.py
======================================
Isi kolom financial_transaction_bank_cash_mutations.reference untuk SEMUA mutasi yang sudah ter-upload
(sebelum migration 66), untuk SEMUA klien sekaligus, tanpa hapus & upload ulang di aplikasi.

Kenapa butuh file PDF: nomor referensi bank hanya ada di dokumen rekening koran. Aplikasi tidak menyimpan
file aslinya (hanya hasil bacaannya), jadi skrip membaca ulang file dari SATU folder di server.
Cukup kumpulkan semua file rekening koran yang pernah di-upload ke satu folder (boleh berisi subfolder;
nama file harus sama dengan yang di-upload). Skrip mencari sendiri statement + klien yang cocok.

Pencocokan aman: statement dicari lewat NAMA FILE, lalu tiap baris dicocokkan lewat row_hash (hash yang sama
dengan saat upload). Hanya mengisi mutasi yang referensinya masih kosong. TIDAK mengubah transaksi/jurnal.
Default DRY-RUN; tambahkan --apply untuk menyimpan.
Dengan --apply, file asli juga disimpan ke halaman Documents (butuh migration 67). Tambahkan --tanpa-dokumen untuk melewatinya.

Cara pakai (dari folder backend):
    venv/bin/python scripts/backfill_mutation_reference.py /path/folder_rekening_koran
    venv/bin/python scripts/backfill_mutation_reference.py /path/folder_rekening_koran --apply
Opsional, batasi satu klien:
    venv/bin/python scripts/backfill_mutation_reference.py /path/folder --client "PT YONISO MASIKARA"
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
from modules import document_files

EKSTENSI = (".pdf", ".xlsx", ".xls", ".csv")


def main(argv) -> int:
    terapkan = "--apply" in argv
    klien = None
    if "--client" in argv:
        i = argv.index("--client")
        klien = argv[i + 1] if i + 1 < len(argv) else None
    posisi = [a for j, a in enumerate(argv[1:], start=1) if not a.startswith("--") and not (klien and a == klien)]
    if len(posisi) != 1:
        print(__doc__)
        return 1
    folder = Path(posisi[0])
    if not folder.is_dir():
        print(f"Folder tidak ditemukan: {folder}")
        return 1
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in EKSTENSI)
    if not files:
        print(f"Tidak ada file rekening koran (.pdf/.xlsx/.xls/.csv) di {folder}")
        return 1
    print(f"{len(files)} file ditemukan di {folder}\n")

    total_isi = 0
    ditemukan = set()  # (client_id, file_name) yang file-nya ada di folder
    with Session(engine) as s:
        sql_st = """SELECT st.id::text AS id, st.client_id::text AS cid, st.bank_coa_id::text AS b, c.nama_client AS klien
                    FROM financial_transaction_bank_cash_statements st JOIN management_clients c ON c.id = st.client_id
                    WHERE st.file_name = :f AND st.deleted_at IS NULL"""
        if klien:
            sql_st += " AND upper(trim(c.nama_client)) = upper(trim(:k))"
        for f in files:
            stmts = s.execute(text(sql_st), {"f": f.name, "k": klien}).mappings().all()
            if not stmts:
                print(f"[lewati] {f.name}: tidak ada statement dengan nama file ini di database.")
                continue
            content = f.read_bytes()
            for st in stmts:
                ditemukan.add((st["cid"], f.name))
                if terapkan and "--tanpa-dokumen" not in argv:
                    # Daftarkan juga file asli ke halaman Documents (hash sama = tidak disimpan dobel).
                    document_files.simpan_file_dokumen_aman(
                        st["cid"], f.name, content, "Bank Statement", "bank_statement", None, "backfill", "Processed", "rekening-koran")
                try:
                    ex = bsp.ekstrak_rekening_koran(content, f.name, None, _kandidat_template(s, st["cid"], bsp.deteksi_tipe(f.name)))
                except bsp.ParserError as e:
                    print(f"[gagal]  {f.name} ({st['klien']}): {e.message}")
                    continue
                bsp.beri_hash(st["b"], ex["records"])
                # Cocokkan tiap baris PDF ke mutasi di database: utama lewat row_hash, cadangan lewat
                # (tanggal, debit, kredit, saldo) kalau hash beda (mis. aturan parser saat upload dulu beda).
                muts = s.execute(text("""SELECT id::text AS id, mutation_date, debit, credit, balance_after, row_hash, reference
                                         FROM financial_transaction_bank_cash_mutations
                                         WHERE client_id = :c AND statement_id = :s AND deleted_at IS NULL ORDER BY line_no"""),
                                 {"c": st["cid"], "s": st["id"]}).mappings().all()

                def kunci(d, db, kr, bal):
                    return (d, round(float(db or 0), 2), round(float(kr or 0), 2), None if bal is None else round(float(bal), 2))

                by_hash = {m["row_hash"]: m for m in muts if m["row_hash"]}
                by_key = {}
                for m in muts:
                    by_key.setdefault(kunci(m["mutation_date"], m["debit"], m["credit"], m["balance_after"]), []).append(m)
                terpakai = set()
                ada = [r for r in ex["records"] if r.get("date") is not None and (r.get("reference") or "").strip()]
                dari_hash = dari_kunci = tidak_ketemu = terisi = 0
                for r in ada:
                    m = by_hash.get(r.get("row_hash"))
                    metode = "hash"
                    if m is None or m["id"] in terpakai:
                        calon = by_key.get(kunci(r["date"], r["debit"], r["credit"], r["balance"]), [])
                        m = next((c for c in calon if c["id"] not in terpakai), None)
                        metode = "kunci"
                    if m is None:
                        tidak_ketemu += 1
                        continue
                    terpakai.add(m["id"])
                    if metode == "hash":
                        dari_hash += 1
                    else:
                        dari_kunci += 1
                    if (m["reference"] or "").strip():
                        continue
                    hasil = s.execute(text("""UPDATE financial_transaction_bank_cash_mutations SET reference = :r
                                              WHERE id = CAST(:i AS uuid) AND (reference IS NULL OR reference = '')"""),
                                      {"r": r["reference"].strip()[:255], "i": m["id"]})
                    terisi += hasil.rowcount
                total_isi += terisi
                print(f"[ok]     {st['klien']} | {f.name}: {len(ex['records'])} baris dibaca, {len(ada)} punya referensi "
                      f"({dari_hash} cocok lewat hash, {dari_kunci} lewat tanggal+nominal, {tidak_ketemu} tidak ketemu di database), "
                      f"{len(muts)} mutasi di database, {terisi} mutasi diisi.")

        # Statement di database yang file-nya tidak ada di folder (supaya kelihatan apa yang masih kurang).
        sql_semua = """SELECT st.client_id::text AS cid, c.nama_client AS klien, st.file_name
                       FROM financial_transaction_bank_cash_statements st JOIN management_clients c ON c.id = st.client_id
                       WHERE st.deleted_at IS NULL"""
        if klien:
            sql_semua += " AND upper(trim(c.nama_client)) = upper(trim(:k))"
        sql_semua += " ORDER BY c.nama_client, st.file_name"
        kurang = [r for r in s.execute(text(sql_semua), {"k": klien}).mappings() if (r["cid"], r["file_name"]) not in ditemukan]
        if kurang:
            print(f"\n{len(kurang)} statement di database yang file-nya TIDAK ada di folder (referensinya tetap kosong):")
            for r in kurang:
                print(f"   - {r['klien']} | {r['file_name']}")

        if terapkan:
            s.commit()
            print(f"\nSELESAI (disimpan): {total_isi} mutasi diisi.")
        else:
            s.rollback()
            print(f"\nDRY-RUN: {total_isi} mutasi AKAN diisi. Jalankan lagi dengan --apply untuk menyimpan.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))