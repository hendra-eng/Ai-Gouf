"""
migrations/67-add_documents_file_columns.py
===========================================
Documents: kolom BARU di management_documents untuk menyimpan FILE ASLI di server:
file_path (TEXT), file_hash (VARCHAR 64), source (VARCHAR 60).

AMAN DIPANGGIL BERKALI-KALI (idempoten).

Cara pakai:
    cd backend
    venv/bin/python migrations/67-add_documents_file_columns.py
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

TABEL = "management_documents"
KOLOM = {"file_path": "TEXT", "file_hash": "VARCHAR(64)", "source": "VARCHAR(60)"}


def main() -> int:
    print("=" * 60)
    print("MIGRATION: kolom file asli di management_documents")
    print("=" * 60)
    with engine.connect() as connection:
        if TABEL not in inspect(connection).get_table_names():
            print(f"Tabel {TABEL} belum ada.")
            return 1
        ada = {c["name"] for c in inspect(connection).get_columns(TABEL)}
        raw = connection.connection
        for nama, tipe in KOLOM.items():
            if nama in ada:
                print(f"kolom {nama} sudah ada, skip.")
                continue
            try:
                with raw.cursor() as cur:
                    cur.execute(f"ALTER TABLE {TABEL} ADD COLUMN {nama} {tipe};")
                raw.commit()
                print(f"kolom {nama} siap.")
            except Exception as e:
                raw.rollback()
                print(f"Gagal menambah kolom {nama}: {e}")
                return 1
        try:
            with raw.cursor() as cur:
                cur.execute(f"CREATE INDEX IF NOT EXISTS idx_mgmt_documents_hash ON {TABEL} (client_id, file_hash);")
            raw.commit()
        except Exception as e:
            raw.rollback()
            print(f"Peringatan: index tidak dibuat: {e}")
    print("SEMUA migration berhasil!")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
