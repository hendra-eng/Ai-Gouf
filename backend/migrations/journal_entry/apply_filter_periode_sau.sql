-- apply_filter_periode_sau.sql
-- Menyalakan filter periode dari NAMA FILE di template Journal Entry SAU yang SUDAH ADA di database
-- (seed_template_sau_multi_format_journal_entry.sql memakai ON CONFLICT DO NOTHING, jadi menjalankan seed
-- ulang TIDAK mengubah template lama). Aman dijalankan ulang.
--   * SEMUA template SAU ([1] Kas Kasir, [2] Cash Receipt/Payment, [3] Accrue AP, [4] Sales, [5] Rekap Gaji)
--     -> "jika_ada": nama file memuat bulan+tahun -> hanya jurnal di periode itu yang diambil; tidak memuat ->
--     semua diambil. Rekap gaji (kumulatif Jan..Des) diberi nama per bulan: REKAP_GAJI_SAU_202606.xlsx.
--     Nama file gaji lama yang memuat tanggal dibuat (10-06-2026) akan ditolak dgn pesan jelas.
--   * template yang flag-nya sudah "jika_ada" / true tidak diubah; yang false (dari versi apply sebelumnya) dinyalakan
-- PENTING: deploy dulu journal_entry_import_v1.py versi baru + restart backend SEBELUM menjalankan ini.
UPDATE financial_transaction_journal_entry_import_templates t
SET mapping_rules = jsonb_set(
        t.mapping_rules, '{filter_periode_nama_file}', '"jika_ada"'::jsonb),
    edited_at = now()
WHERE upper(coalesce(t.client_code, '')) = 'SAU'
  AND t.deleted_at IS NULL
  AND (NOT (t.mapping_rules ? 'filter_periode_nama_file')
       OR t.mapping_rules->'filter_periode_nama_file' = 'false'::jsonb)
RETURNING t.sheet_name, t.mapping_rules->>'format_type' AS format_type,
          t.mapping_rules->>'filter_periode_nama_file' AS filter_periode_nama_file;
