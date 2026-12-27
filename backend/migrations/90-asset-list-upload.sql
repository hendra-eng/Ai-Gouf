-- Upload daftar aset (Fixed Assets). Dijalankan oleh 90-asset-list-upload.py. Idempoten.
-- Hanya menambah kolom kosong; aset, jurnal, dan saldo yang ada tidak berubah.

-- Akumulasi awal aset sudah termasuk penyusutan s.d. tanggal ini (NULL = aturan lama: s.d. cut-off opening balance).
ALTER TABLE asset_fixed_assets ADD COLUMN IF NOT EXISTS opening_accumulated_date date;
-- Upload asal aset, supaya 1 upload yang salah bisa dibatalkan sekaligus.
ALTER TABLE asset_fixed_assets ADD COLUMN IF NOT EXISTS import_id uuid;
ALTER TABLE asset_fixed_assets ADD COLUMN IF NOT EXISTS import_name varchar(255);
CREATE INDEX IF NOT EXISTS idx_asset_fixed_assets_import ON asset_fixed_assets (client_id, import_id) WHERE import_id IS NOT NULL;
