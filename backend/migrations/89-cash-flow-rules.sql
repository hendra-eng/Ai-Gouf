-- 89-cash-flow-rules.sql
-- Aturan arus kas bawaan yang belum ada. Akun tanpa aturan sendiri ikut aturan umum, dan akibatnya:
--   * akumulasi penyusutan dengan kode std_asset_noncurrent_accumulated_depreciation_* ikut "aset tidak lancar lain", sehingga
--     penyusutan muncul sebagai kas masuk dari investasi di Cash Flow metode tidak langsung (seharusnya penyesuaian non-kas);
--   * persediaan / piutang / uang muka khusus hotel, restoran, dan dagang (kode ind_*) tidak punya baris.
-- Jurnal dan saldo tidak berubah. Tahun buku yang sudah ditutup tetap memakai mapping bekunya. Aman dijalankan berkali-kali.

INSERT INTO management_fs_mapping_rules (standard_account_code, cash_flow_category, cash_flow_line, equity_component, note_key, description) VALUES
    ('std_asset_noncurrent_accumulated_depreciation', 'NON_CASH',  'Depreciation and amortisation',              NULL, 'fixed_assets', 'Akumulasi penyusutan (kontra), kode lain'),
    ('std_asset_noncurrent_accumulated_amortisation', 'NON_CASH',  'Depreciation and amortisation',              NULL, 'fixed_assets', 'Akumulasi amortisasi (kontra), kode lain'),
    ('std_asset_noncurrent_tax_deferred',             'NON_CASH',  'Deferred tax',                               NULL, 'taxation',     'Aset pajak tangguhan'),
    ('std_liability_noncurrent_tax_deferred',         'NON_CASH',  'Deferred tax',                               NULL, 'taxation',     'Liabilitas pajak tangguhan'),
    ('ind_i_inventory',                               'OPERATING', '(Increase)/decrease in inventories',         NULL, 'inventories',  'Persediaan (hotel / restoran)'),
    ('ind_g_inventory',                               'OPERATING', '(Increase)/decrease in inventories',         NULL, 'inventories',  'Persediaan (dagang)'),
    ('ind_i_receivable',                              'OPERATING', '(Increase)/decrease in trade receivables',   NULL, 'receivables',  'Piutang tamu / OTA'),
    ('ind_i_liability_guest_deposit',                 'OPERATING', 'Increase/(decrease) in contract liabilities', NULL, 'accruals',    'Deposit tamu'),
    ('ind_g_liability_customer_deposit',              'OPERATING', 'Increase/(decrease) in contract liabilities', NULL, 'accruals',    'Uang muka pelanggan')
ON CONFLICT (standard_account_code) DO NOTHING;

-- Klien yang pernah menekan "Apply defaults" menyimpan salinan aturan lama. Hanya salinan yang persis sama dengan aturan lama yang dibetulkan;
-- pilihan yang diatur sendiri tidak disentuh.
UPDATE management_client_fs_mappings m
   SET cash_flow_category = r.cash_flow_category, cash_flow_line = r.cash_flow_line, note_key = CASE WHEN m.note_key = lama.note_key THEN r.note_key ELSE m.note_key END
  FROM management_client_coa c
  JOIN management_fs_mapping_rules r ON r.standard_account_code IN ('std_asset_noncurrent_accumulated_depreciation', 'std_asset_noncurrent_accumulated_amortisation',
                                                                    'std_asset_noncurrent_tax_deferred', 'std_liability_noncurrent_tax_deferred')
   AND (lower(c.standard_account_code) = r.standard_account_code OR starts_with(lower(c.standard_account_code), r.standard_account_code || '_'))
  JOIN management_fs_mapping_rules lama ON lama.standard_account_code = CASE WHEN r.standard_account_code LIKE 'std_asset%' THEN 'std_asset_noncurrent' ELSE 'std_liability_noncurrent' END
 WHERE m.coa_id = c.id AND m.cash_flow_category = lama.cash_flow_category AND m.cash_flow_line = lama.cash_flow_line;
