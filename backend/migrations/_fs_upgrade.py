"""Bagian yang sama untuk migration Financial Statements 83, 84, 85: jalankan 1 file SQL dalam 1 transaksi."""

import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent


def siapkan():
    """sys.path + .env, lalu kembalikan db_client."""
    for p in (str(DIR.parent), str(DIR)):
        if p not in sys.path:
            sys.path.insert(0, p)
    try:
        from dotenv import load_dotenv
        load_dotenv(dotenv_path=DIR.parent / ".env")
    except ImportError:
        pass
    import db_client
    return db_client


def jalankan_sql(dbc, nama: str, lanjutan=None) -> bool:
    raw = dbc.engine.raw_connection()
    try:
        with raw.cursor() as cur:
            # Lebih baik gagal cepat daripada menahan semua transaksi pengguna sambil menunggu tabel yang sedang dipakai.
            cur.execute("SET LOCAL lock_timeout = '15s'")
            cur.execute((DIR / nama).read_text(encoding="utf-8"))
            if lanjutan:
                lanjutan(cur)
        raw.commit()
        return True
    except Exception as e:  # noqa: BLE001
        raw.rollback()
        print(f"❌ {nama} gagal, tidak ada yang berubah: {e}")
        if "lock timeout" in str(e):
            print("   Tabelnya sedang dipakai. Hentikan backend dulu, lalu jalankan lagi.")
        return False
    finally:
        raw.close()
