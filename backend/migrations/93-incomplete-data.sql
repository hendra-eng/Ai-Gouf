-- Data dari upload yang belum lengkap: invoice / bill saldo awal tanpa nomor, tanggal, atau nilai tetap diterima dan ditandai.
-- Dijalankan oleh 93-incomplete-data.py. Idempoten. Hanya menambah kolom dan melonggarkan dua aturan. Jurnal, saldo, dan laporan tidak berubah.

ALTER TABLE finance_opening_items ADD COLUMN IF NOT EXISTS missing text[] NOT NULL DEFAULT '{}';
ALTER TABLE finance_opening_items DROP CONSTRAINT IF EXISTS finance_opening_items_amount_check;
ALTER TABLE finance_opening_items ADD CONSTRAINT finance_opening_items_amount_check CHECK (amount <> 0 OR 'amount' = ANY (missing));
DROP INDEX IF EXISTS uq_finance_opening_items;
CREATE UNIQUE INDEX uq_finance_opening_items ON finance_opening_items (client_id, side, upper(party), upper(document_no), document_date)
    WHERE deleted_at IS NULL AND NOT ('number' = ANY (missing));
COMMENT ON COLUMN finance_opening_items.missing IS 'Isian yang kosong di file: number, date, amount. Ditampilkan sebagai (-) sampai file yang lebih lengkap diupload';
