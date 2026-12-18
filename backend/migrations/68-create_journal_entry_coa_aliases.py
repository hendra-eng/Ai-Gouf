"""
migrations/68-create_journal_entry_coa_aliases.py
=================================================
Menambah 1 tabel BARU untuk pemetaan akun PERMANEN di tab "Source Data" Journal Entry:

  - financial_transaction_journal_entry_coa_aliases : 1 baris = 1 pemetaan "kode akun di file -> acc_no COA"
    per company (management_clients). Dibuat saat user menekan Apply di modal "Match Accounts" dengan opsi
    "Remember these mappings" aktif; dipakai otomatis saat upload file berikutnya dan saat Re-check / Create Journal.

WAJIB dijalankan SEBELUM fitur ini dipakai. Kalau belum dijalankan, upload dan pemetaan per file TETAP jalan
(pemetaan permanen hanya dilewati diam-diam).

AMAN DIPANGGIL BERKALI-KALI (idempoten) -- tabel yang sudah ada di-skip.

Cara pakai:
    cd backend
    venv\\Scripts\\python migrations\\68-create_journal_entry_coa_aliases.py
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
from sqlalchemy.exc import OperationalError, ProgrammingError

from _history import catat_history
from db_client import engine


def _tabel_ada(connection, table: str) -> bool:
    return table in inspect(connection).get_table_names()


def _buat_tabel_jika_belum_ada(connection, table_name: str, orm_class) -> bool:
    if _tabel_ada(connection, table_name):
        print(f"⏭️  Tabel '{table_name}' sudah ada, skip.")
        return True
    try:
        from db_client import Base
        Base.metadata.create_all(bind=connection.engine, tables=[orm_class.__table__])
        connection.commit()
        print(f"✅ Tabel '{table_name}' berhasil dibuat.")
        return True
    except (OperationalError, ProgrammingError) as e:
        msg = str(e).lower()
        if "already exists" in msg:
            print(f"⏭️  Tabel '{table_name}' sudah ada (terdeteksi via error), skip.")
            return True
        print(f"❌ Gagal buat tabel '{table_name}': {e}")
        connection.rollback()
        return False


def main() -> int:
    print("=" * 60)
    print("🔄 MIGRATION: buat tabel journal_entry_coa_aliases")
    print("=" * 60)

    from db_client import JournalEntryCoaAlias

    hasil = {}
    with engine.connect() as connection:
        hasil["buat tabel financial_transaction_journal_entry_coa_aliases"] = _buat_tabel_jika_belum_ada(
            connection, "financial_transaction_journal_entry_coa_aliases", JournalEntryCoaAlias
        )

    print()
    print("=" * 60)
    print("📋 RINGKASAN MIGRATION")
    print("=" * 60)
    for k, v in hasil.items():
        print(f"{k:<70}: {'✅' if v else '❌'}")
    print("=" * 60)

    if all(hasil.values()):
        print("✅ SEMUA migration berhasil!")
        catat_history(Path(__file__).name)
        return 0
    print("⚠️  Ada migration yang gagal. Periksa error di atas.")
    return 1


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())