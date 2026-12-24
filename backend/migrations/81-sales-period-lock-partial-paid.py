"""
migrations/81-sales-period-lock-partial-paid.py
=================================================
Kunci periode Sales: samakan dengan status yang dibaca laporan keuangan.

General Ledger & Financial Statements membaca invoice berstatus Posted, Partial, DAN Paid, tetapi trigger kunci
periode dari migration 33 hanya memeriksa 'posted'. Akibatnya invoice Partial/Paid masih bisa dimasukkan, diubah,
atau dihapus di periode yang sudah ditutup. Migration 71 sudah menolak perubahan invoice yang telah dibukukan,
tetapi tidak menolak invoice Partial/Paid BARU di periode tertutup, dan mengecualikan invoice opening balance.

Perubahan (hanya mengganti isi 2 function; trigger, tabel, dan data tidak disentuh):
    fn_kunci_periode_sales           posted -> posted / partial / paid
    fn_kunci_periode_sales_mapping   idem

Perpindahan antar ketiga status itu (mis. Posted -> Paid karena dibayar tahun berikutnya) tidak mengubah jurnal
invoice, jadi TETAP BOLEH untuk invoice di periode tertutup.

Jalankan SETELAH 33. Kalau 33 dijalankan ulang, jalankan lagi file ini. AMAN DIPANGGIL BERKALI-KALI.

Cara pakai:
    cd backend
    venv\\Scripts\\python migrations\\81-sales-period-lock-partial-paid.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SQL = r"""
CREATE OR REPLACE FUNCTION fn_kunci_periode_sales() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_lama boolean := false;
    v_baru boolean := false;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        v_lama := COALESCE(lower(OLD.posting_status) IN ('posted', 'partial', 'paid'), false) AND OLD.deleted_at IS NULL;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        v_baru := COALESCE(lower(NEW.posting_status) IN ('posted', 'partial', 'paid'), false) AND NEW.deleted_at IS NULL;
    END IF;
    IF TG_OP = 'UPDATE' THEN
        IF (OLD.invoice_date, v_lama, OLD.management_client_id, OLD.dpp, OLD.ppn, OLD.gross_amount, OLD.cabang, OLD.project_name, OLD.invoice_no)
           IS NOT DISTINCT FROM
           (NEW.invoice_date, v_baru, NEW.management_client_id, NEW.dpp, NEW.ppn, NEW.gross_amount, NEW.cabang, NEW.project_name, NEW.invoice_no) THEN
            RETURN NEW;
        END IF;
    END IF;
    IF v_lama THEN
        PERFORM fn_tolak_periode_terkunci(OLD.management_client_id, OLD.invoice_date, 'Sales invoice ' || OLD.invoice_no);
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    IF v_baru THEN
        PERFORM fn_tolak_periode_terkunci(NEW.management_client_id, NEW.invoice_date, 'Sales invoice ' || NEW.invoice_no);
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION fn_kunci_periode_sales_mapping() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT i.management_client_id, i.invoice_date, i.invoice_no FROM financial_transaction_sales_invoices i
         WHERE i.id IN (CASE WHEN TG_OP <> 'INSERT' THEN OLD.invoice_id END, CASE WHEN TG_OP <> 'DELETE' THEN NEW.invoice_id END)
           AND lower(i.posting_status) IN ('posted', 'partial', 'paid') AND i.deleted_at IS NULL
    LOOP
        PERFORM fn_tolak_periode_terkunci(r.management_client_id, r.invoice_date, 'Sales invoice ' || r.invoice_no);
    END LOOP;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;
"""


def main() -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env")
    except ImportError:
        pass
    from _history import catat_history
    from db_client import engine

    # Cursor DBAPI mentah: '%' di plpgsql tidak dianggap placeholder. Satu transaksi.
    raw = engine.raw_connection()
    try:
        with raw.cursor() as cur:
            cur.execute("SELECT to_regprocedure('fn_kunci_periode_sales()') IS NOT NULL"
                        " AND to_regprocedure('fn_tolak_periode_terkunci(uuid,date,text)') IS NOT NULL")
            if not cur.fetchone()[0]:
                print("❌ Function kunci periode belum ada. Jalankan migration 33 dulu.")
                return 1
            cur.execute(SQL)
        raw.commit()
    except Exception as e:  # noqa: BLE001
        raw.rollback()
        print(f"❌ Gagal, tidak ada yang berubah: {e}")
        return 1
    finally:
        raw.close()
    print("✅ Kunci periode Sales sekarang mencakup Posted, Partial, dan Paid.")
    catat_history(Path(__file__).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
