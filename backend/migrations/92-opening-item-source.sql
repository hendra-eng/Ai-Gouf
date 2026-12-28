-- Asal rincian saldo awal AR / AP, supaya data yang lebih lengkap menggantikan yang dibuat aplikasi. Dijalankan oleh 92-opening-item-source.py. Idempoten.
-- Hanya menambah kolom. Jurnal, saldo, dan laporan tidak berubah.

ALTER TABLE finance_opening_items ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'file';
ALTER TABLE finance_opening_items ADD COLUMN IF NOT EXISTS date_estimated boolean NOT NULL DEFAULT false;
ALTER TABLE finance_opening_items ADD COLUMN IF NOT EXISTS review text;
ALTER TABLE finance_opening_items DROP CONSTRAINT IF EXISTS finance_opening_items_source_check;
ALTER TABLE finance_opening_items ADD CONSTRAINT finance_opening_items_source_check CHECK (source IN ('file','ledger','journal'));
COMMENT ON COLUMN finance_opening_items.source IS 'file = daftar dari klien, ledger = disusun dari buku besar, journal = disusun dari pembayaran di jurnal';
COMMENT ON COLUMN finance_opening_items.review IS 'overpaid / no_bill / old = perlu diperiksa; NULL = tidak perlu atau sudah diperiksa';
