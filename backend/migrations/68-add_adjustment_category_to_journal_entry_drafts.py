"""
migrations/68-add_adjustment_category_to_journal_entry_drafts.py
================================================================
Kategori adjustment + penanda jurnal pembalik (reversal) di Journal Entry.

  Kolom BARU di financial_transaction_journal_entry_drafts:
       adjustment_category  varchar(30) NULL   -- Accrual / Depreciation / Prepaid / Deferred / Reclass / Tax / Other
       reversal_of          varchar(100) NULL  -- nomor JE asal, kalau jurnal ini adalah jurnal pembalik otomatis
  + index parsial adjustment_category untuk filter/ringkasan per klien.

Hanya klasifikasi: tidak mengubah angka GL / TB / laporan. Jurnal lama dibiarkan (NULL).

WAJIB dijalankan SEBELUM backend baru dipakai (ORM sudah membaca kolom baru).
AMAN DIPANGGIL BERKALI-KALI (idempoten).

Cara pakai:
    cd backend
    venv\\Scripts\\python migrations\\68-add_adjustment_category_to_journal_entry_drafts.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from dotenv import load_dotenv
    load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

from sqlalchemy import inspect

from _history import catat_history
from db_client import engine

TABEL = "financial_transaction_journal_entry_drafts"
KOLOM = {
    "adjustment_category": "VARCHAR(30)",
    "reversal_of": "VARCHAR(100)",
}
INDEX = "idx_je_drafts_adjustment_category"


def _jalankan_sql(connection, label: str, sql: str) -> bool:
    raw = connection.connection
    try:
        with raw.cursor() as cur:
            cur.execute(sql)
        raw.commit()
        print(f"✅ {label} siap.")
        return True
    except Exception as e:
        raw.rollback()
        print(f"❌ Gagal {label}: {e}")
        return False


def main() -> int:
    print("=" * 60)
    print("🔄 MIGRATION: kategori adjustment + jurnal pembalik (JE drafts)")
    print("=" * 60)

    hasil = {}
    with engine.connect() as connection:
        insp = inspect(connection)
        if TABEL not in insp.get_table_names():
            print(f"❌ Tabel {TABEL} belum ada -- jalankan dulu migrations/10-create_financial_transaction_journal_entry_tables.py.")
            return 1

        kolom_ada = {c["name"] for c in insp.get_columns(TABEL)}
        for nama, tipe in KOLOM.items():
            if nama in kolom_ada:
                print(f"⏭️  Kolom '{nama}' sudah ada, skip.")
                hasil[f"kolom {nama}"] = True
            else:
                hasil[f"kolom {nama}"] = _jalankan_sql(
                    connection, f"kolom {nama}",
                    f"ALTER TABLE {TABEL} ADD COLUMN {nama} {tipe} NULL;",
                )

        hasil[f"index {INDEX}"] = _jalankan_sql(
            connection, f"index {INDEX}",
            f"CREATE INDEX IF NOT EXISTS {INDEX} ON {TABEL} (management_client_id, adjustment_category) "
            f"WHERE is_adjustment AND deleted_at IS NULL;",
        )

    print()
    print("=" * 60)
    for k, v in hasil.items():
        print(f"{k:<40}: {'✅' if v else '❌'}")
    print("=" * 60)

    if all(hasil.values()):
        print("✅ Migration berhasil!")
        catat_history(Path(__file__).name)
        return 0
    print("⚠️  Ada langkah yang gagal. Periksa error di atas.")
    return 1


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
