"""
scripts/impor_arsip_ke_documents.py
===================================
Masukkan SEMUA file yang sudah pernah di-upload (Sales, Purchase, Journal Entry, Bank & Cash) ke halaman
Documents, tanpa upload ulang di aplikasi.

Aplikasi dulu TIDAK menyimpan file aslinya, hanya hasil bacaannya (baris data). Jadi per file ada 2 jalur:
  1. File asli ADA di --folder (nama file sama persis)  -> file asli disimpan ke Documents.
  2. File asli TIDAK ada                                -> dibuat file Excel REKONSTRUKSI dari baris yang tersimpan di
     database, nama "<nama file> (rekonstruksi).xlsx", tag "rekonstruksi". Ini BUKAN file asli (kolom/format
     bisa beda), hanya arsip isi datanya.
Aman dijalankan berulang: dokumen yang sudah ada dilewati.

Cara pakai (dari folder backend, butuh migration 67):
    venv/bin/python scripts/impor_arsip_ke_documents.py                      # dry-run, hanya rekonstruksi
    venv/bin/python scripts/impor_arsip_ke_documents.py --folder /tmp/rk     # dry-run, pakai file asli bila ada
    venv/bin/python scripts/impor_arsip_ke_documents.py --folder /tmp/rk --apply
Opsional: --client "NAMA PT" untuk satu klien saja.
"""

import io
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from dotenv import load_dotenv
    load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

from openpyxl import Workbook
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from db_client import engine
from modules import document_files

P = "financial_transaction_"
# (label, tabel file, kolom klien, tabel baris, kolom FK baris, urutan, kategori, source)
JENIS = [
    ("Sales", P + "sales_source_files", "management_client_id", P + "sales_source_rows", "source_file_id", "row_no", "Invoice", "sales_import"),
    ("Purchase", P + "purchase_source_files", "management_client_id", P + "purchase_source_rows", "source_file_id", "row_no", "Invoice", "purchase_import"),
    ("Journal Entry", P + "journal_entry_source_files", "management_client_id", P + "journal_entry_source_rows", "source_file_id", "row_no", "Other", "journal_import"),
    ("Bank & Cash", P + "bank_cash_statements", "client_id", P + "bank_cash_mutations", "statement_id", "line_no", "Bank Statement", "bank_statement"),
]
BUANG = {"id", "client_id", "management_client_id", "source_file_id", "statement_id", "bank_coa_id", "matched_tx_id",
         "transaction_id", "row_hash", "confidence_notes", "reviewed_by_name"}
EKSTENSI = (".pdf", ".xlsx", ".xls", ".csv")


def _sel(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, UUID):
        return str(v)
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return v


def _buat_xlsx(baris, kolom):
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(kolom)
    for r in baris:
        ws.append([_sel(r.get(k)) for k in kolom])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def main(argv) -> int:
    terapkan = "--apply" in argv
    folder = klien = None
    if "--folder" in argv:
        i = argv.index("--folder")
        folder = Path(argv[i + 1]) if i + 1 < len(argv) else None
    if "--client" in argv:
        i = argv.index("--client")
        klien = argv[i + 1] if i + 1 < len(argv) else None
    asli = {}
    if folder:
        if not folder.is_dir():
            print(f"Folder tidak ditemukan: {folder}")
            return 1
        for p in folder.rglob("*"):
            if p.is_file() and p.suffix.lower() in EKSTENSI:
                asli.setdefault(p.name, p)
        print(f"{len(asli)} file asli ditemukan di {folder}\n")

    total = {"asli": 0, "rekonstruksi": 0, "sudah_ada": 0, "kosong": 0, "gagal": 0}
    with Session(engine) as s:
        insp = inspect(s.connection())
        tabel_ada = set(insp.get_table_names())
        for label, t_file, k_klien, t_baris, fk, urut, kategori, sumber in JENIS:
            if t_file not in tabel_ada or t_baris not in tabel_ada:
                print(f"[{label}] tabel belum ada, dilewati.")
                continue
            kol_file = {c["name"] for c in insp.get_columns(t_file)}
            sql = f"""SELECT f.*, c.nama_client AS _klien FROM {t_file} f JOIN management_clients c ON c.id = f.{k_klien}"""
            kond = []
            if "deleted_at" in kol_file:
                kond.append("f.deleted_at IS NULL")
            if klien:
                kond.append("upper(trim(c.nama_client)) = upper(trim(:k))")
            if kond:
                sql += " WHERE " + " AND ".join(kond)
            files = s.execute(text(sql), {"k": klien} if klien else {}).mappings().all()
            kol_baris = [c["name"] for c in insp.get_columns(t_baris)]
            kolom_out = [k for k in kol_baris if k not in BUANG and not k.endswith(("_at", "_by"))]
            has_del_baris = "deleted_at" in kol_baris
            print(f"[{label}] {len(files)} file tercatat di database.")
            for f in files:
                nama = f["file_name"]
                cid = str(f[k_klien])
                ada_asli = asli.get(nama)
                if ada_asli:
                    isi, nama_doc, tag, kind = ada_asli.read_bytes(), nama, None, "asli"
                else:
                    q = f"SELECT * FROM {t_baris} WHERE {fk} = :i" + (" AND deleted_at IS NULL" if has_del_baris else "")
                    if urut in kol_baris:
                        q += f" ORDER BY {urut}"
                    baris = [dict(r) for r in s.execute(text(q), {"i": str(f["id"])}).mappings()]
                    if not baris:
                        total["kosong"] += 1
                        print(f"   [kosong]  {f['_klien']} | {nama}: tidak ada baris tersimpan, dilewati.")
                        continue
                    isi = _buat_xlsx(baris, kolom_out)
                    nama_doc = f"{Path(nama).stem} (rekonstruksi).xlsx"
                    tag, kind = "rekonstruksi", "rekonstruksi"
                sudah = s.execute(text("""SELECT 1 FROM management_documents WHERE client_id = :c AND source = :s AND name = :n LIMIT 1"""),
                                  {"c": cid, "s": sumber, "n": nama_doc[:200]}).first()
                if sudah:
                    total["sudah_ada"] += 1
                    continue
                total[kind] += 1
                if terapkan:
                    hasil = document_files.simpan_file_dokumen_aman(
                        cid, nama_doc, isi, kategori, sumber, None, "impor arsip", "Processed",
                        ",".join(x for x in (label.lower().replace(" & ", "-").replace(" ", "-"), tag) if x))
                    if hasil is None:
                        total[kind] -= 1
                        total["gagal"] += 1
                        print(f"   [gagal]   {f['_klien']} | {nama_doc}")
            print()
    print(f"{'DISIMPAN' if terapkan else 'DRY-RUN (belum disimpan)'}: {total['asli']} file asli, {total['rekonstruksi']} file rekonstruksi, "
          f"{total['sudah_ada']} sudah ada, {total['kosong']} tanpa baris, {total['gagal']} gagal.")
    if not terapkan:
        print("Jalankan lagi dengan --apply untuk menyimpan.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
