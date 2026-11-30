-- seed_template_abe_multi_format_bank_cash.sql
-- =============================================================
-- Template ekstraksi rekening koran (financial_transaction_bank_cash_import_templates)
-- + mapping rekening -> akun COA (financial_transaction_bank_cash_bank_mappings)
-- untuk klien ABE (PT Alafajores Bali Enak; di file bank tertulis "ALFAJORES BALI ENAK PT").
--
-- FORMAT: 1 baris template PER BENTUK FILE (file_type + column_signature_hash), persis yang dibaca
-- modules/transactions/bank_statement_extractor.py (Bank Feed Cash & Bank).
--
-- Template & signature DIHASILKAN dari ekstraksi 4 file contoh Juni 2026 (semua 'verified' 100%):
--   key                    tipe   metode  status     baris   file contoh
--   bca_pdf                PDF    words   verified     193   ABE_BCA_01462446556_202606.pdf   (BCA 1462446556)
--   bca_pdf                PDF    words   verified      28   ABE_BCA_01464876556_202606.pdf   (BCA 1464876556, bentuk sama)
--   mandiri_kopra_pdf      PDF    words   verified     210   ABE_MANDIRI_1750001849420_202606.pdf
--   permata_inquiry_pdf    PDF    recipe  verified      92   ABE_PERMATA_00702297893_202606.pdf
-- Template cadangan (bentuk Permata lain yang sudah terverifikasi di klien AADL; belum ada contoh ABE,
-- dipasang supaya PDF Permata bentuk lain tetap terbaca kalau suatu saat dipakai ABE):
--   permata_syariah_pdf    Permata Transaction History (Financial)
--   permata_me_pdf         Permata ME Saver (arah dari warna nominal, tanpa saldo)
--   metode 'recipe' = parser khusus format di modules/transactions/bank_statement_recipes.py.
--   Bentuk lain yang belum dikenal tetap dibaca extractor otomatis (modal review) dan dipelajari sebagai template.
--
-- MAPPING (akun dicari di management_client_coa klien lewat acc_no ATAU source_acc_no, urut kiri ke kanan).
-- Tidak ada yang cocok -> mapping itu DILEWATI (NOTICE), template tetap tersimpan. Urutan cocok saat upload
-- "Auto-detect": nomor rekening > kata kunci judul > template > nama bank.
--   BCA      1462446556     -> 120003 / 1-103   BANK BCA
--   BCA      1464876556     -> 120004 / 1-105   BANK BCA SAVING (487)   (146-487-6556; ASUMSI, cek dulu)
--   Mandiri  1750001849420  -> 120001 / 1-101   BANK MANDIRI
--   Permata  00702297893    -> 120002 / 1-102   BANK PERMATA
--
-- Klien dicari lewat nama_client IN ('PT ALAFAJORES BALI ENAK', 'PT ALFAJORES BALI ENAK'); GAGAL kalau tidak ada,
-- atau kalau ada >1 klien aktif dengan nama itu dan tidak satu pun ber-client_code 'ABE'. client_id / coa id TIDAK di-hardcode.
--
-- BOLEH DIJALANKAN ULANG: template di-upsert per (klien, file_type, signature); mapping di-upsert per
-- nomor rekening (nol di depan diabaikan) / kata kunci -- akun, template, label & catatan ikut diperbarui.
--
-- Cara pakai:
--   cd backend
--   venv\Scripts\python migrations\bank_cash\36-create_bank_cash_import_templates_and_bank_mappings.py   (sekali, kalau belum)
--   venv\Scripts\python migrations\run_seed.py migrations\bank_cash\seed_template_abe_multi_format_bank_cash.sql
--
-- Hapus total (lalu jalankan ulang):
--   DELETE FROM financial_transaction_bank_cash_bank_mappings m USING management_clients c
--    WHERE m.client_id = c.id AND upper(trim(c.nama_client)) IN ('PT ALAFAJORES BALI ENAK', 'PT ALFAJORES BALI ENAK');
--   DELETE FROM financial_transaction_bank_cash_import_templates t USING management_clients c
--    WHERE t.client_id = c.id AND upper(trim(c.nama_client)) IN ('PT ALAFAJORES BALI ENAK', 'PT ALFAJORES BALI ENAK');

DO $do$
DECLARE
    v_client_id   UUID;
    v_client_code VARCHAR(50);
    v_n           INT;
    v_tpl_ids     JSONB := '{}'::jsonb;
    t             JSONB;
    m             JSONB;
    v_kode        TEXT;
    v_tid         UUID;
    v_coa         UUID;
    v_coa_kode    TEXT;
    v_map_id      UUID;
    v_templates   JSONB := $tpl$[
  {
    "key": "bca_pdf",
    "name": "BCA - Rekening Giro/Tahapan (PDF)",
    "file_type": "PDF",
    "header_row_index": 1,
    "signature": "6a65c7106a217a494632febf3b4f082cb15a8570ec54ace3a2299c34087b21f0",
    "header_columns": [
      "TANGGAL",
      "KETERANGAN",
      "CBG",
      "MUTASI",
      "SALDO"
    ],
    "mapping_rules": {
      "columns": [
        {
          "header": "TANGGAL",
          "role": "date"
        },
        {
          "header": "KETERANGAN",
          "role": "description"
        },
        {
          "header": "CBG",
          "role": "reference"
        },
        {
          "header": "MUTASI",
          "role": "amount"
        },
        {
          "header": "SALDO",
          "role": "balance"
        }
      ],
      "amount_mode": "single",
      "default_direction": "credit",
      "number_format": "en",
      "date_order": "dmy",
      "method": "words",
      "bank_name": "BCA"
    }
  },
  {
    "key": "mandiri_kopra_pdf",
    "name": "Mandiri - Kopra Account Statement (PDF)",
    "file_type": "PDF",
    "header_row_index": 1,
    "signature": "ac5ac68033fef29681dc99e1491a97bc2bbe4b66760868de85aea7c4efff1f31",
    "header_columns": [
      "Posting Date",
      "Remark",
      "Reference No.",
      "Debit",
      "Credit",
      "Balance"
    ],
    "mapping_rules": {
      "columns": [
        {
          "header": "Posting Date",
          "role": "date"
        },
        {
          "header": "Remark",
          "role": "description"
        },
        {
          "header": "Reference No.",
          "role": "reference"
        },
        {
          "header": "Debit",
          "role": "debit"
        },
        {
          "header": "Credit",
          "role": "credit"
        },
        {
          "header": "Balance",
          "role": "balance"
        }
      ],
      "amount_mode": "split",
      "default_direction": null,
      "number_format": "en",
      "date_order": "dmy",
      "method": "words",
      "bank_name": "Mandiri"
    }
  },
  {
    "key": "permata_inquiry_pdf",
    "name": "Permata - Transaction Inquiry (PDF)",
    "file_type": "PDF",
    "header_row_index": 1,
    "signature": "a517568e7ccbae93387bacf6479a287ccbbe816058f29afcd759b3c63799fc1d",
    "header_columns": [
      "Post Date",
      "Eff Date",
      "Transaction Code",
      "Ref No",
      "Customer Ref No",
      "Description",
      "Debit",
      "Credit",
      "Ledger Balance"
    ],
    "mapping_rules": {
      "columns": [
        {
          "header": "Post Date",
          "role": "date"
        },
        {
          "header": "Eff Date",
          "role": "ignore"
        },
        {
          "header": "Transaction Code",
          "role": "reference"
        },
        {
          "header": "Ref No",
          "role": "ignore"
        },
        {
          "header": "Customer Ref No",
          "role": "reference"
        },
        {
          "header": "Description",
          "role": "description"
        },
        {
          "header": "Debit",
          "role": "debit"
        },
        {
          "header": "Credit",
          "role": "credit"
        },
        {
          "header": "Ledger Balance",
          "role": "balance"
        }
      ],
      "amount_mode": "split",
      "default_direction": null,
      "number_format": "en",
      "date_order": "dmy",
      "method": "recipe",
      "bank_name": "Permata",
      "recipe": "permata_inquiry"
    }
  },
  {
    "key": "permata_syariah_pdf",
    "name": "Permata - Transaction History Financial (PDF)",
    "file_type": "PDF",
    "header_row_index": 1,
    "signature": "c6378a0c147556b6ef9ce4aabd85bd625da48011a850a42c18eeb845f47a7b5f",
    "header_columns": [
      "Transaction Date",
      "Value Date",
      "Transaction Reference No./ Customer Reference Detail/",
      "Description",
      "Amount"
    ],
    "mapping_rules": {
      "columns": [
        {
          "header": "Transaction Date",
          "role": "date"
        },
        {
          "header": "Value Date",
          "role": "ignore"
        },
        {
          "header": "Transaction Reference No./ Customer Reference Detail/",
          "role": "reference"
        },
        {
          "header": "Description",
          "role": "description"
        },
        {
          "header": "Amount",
          "role": "amount"
        }
      ],
      "amount_mode": "single",
      "default_direction": "credit",
      "number_format": "en",
      "date_order": "dmy",
      "method": "words",
      "bank_name": "Permata"
    }
  },
  {
    "key": "permata_me_pdf",
    "name": "Permata ME Saver - Transaction History (PDF)",
    "file_type": "PDF",
    "header_row_index": 1,
    "signature": "f2211c3669d8bfeb1bf69e83060e3585009f9f40039dea10bfc47a0a1770337b",
    "header_columns": [
      "Transaction Date",
      "Transaction Details",
      "Money Out (red)",
      "Money In (green)"
    ],
    "mapping_rules": {
      "columns": [
        {
          "header": "Transaction Date",
          "role": "date"
        },
        {
          "header": "Transaction Details",
          "role": "description"
        },
        {
          "header": "Money Out (red)",
          "role": "debit"
        },
        {
          "header": "Money In (green)",
          "role": "credit"
        }
      ],
      "amount_mode": "split",
      "default_direction": null,
      "number_format": "en",
      "date_order": "dmy",
      "method": "recipe",
      "bank_name": "Permata",
      "recipe": "permata_me"
    }
  }
]$tpl$::jsonb;
    v_mappings    JSONB := $map$[
  {
    "bank": "BCA",
    "norek": "1462446556",
    "keyword": null,
    "tpl": "bca_pdf",
    "akun": [
      "120003",
      "1-103"
    ],
    "notes": "Bank BCA 1462446556 (Rekening Giro KCU Kuta; settlement kartu/QR kafe, Visionet, GoPay). Akun COA 'BANK BCA'."
  },
  {
    "bank": "BCA",
    "norek": "1464876556",
    "keyword": null,
    "tpl": "bca_pdf",
    "akun": [
      "120004",
      "1-105"
    ],
    "notes": "Bank BCA 1464876556 (Rekening Giro KCU Kuta; 146-487-6556). Akun COA 'BANK BCA SAVING (487)'."
  },
  {
    "bank": "Mandiri",
    "norek": "1750001849420",
    "keyword": null,
    "tpl": "mandiri_kopra_pdf",
    "akun": [
      "120001",
      "1-101"
    ],
    "notes": "Bank Mandiri 1750001849420 (Kopra by Mandiri Account Statement, KCP Legian)."
  },
  {
    "bank": "Permata",
    "norek": "00702297893",
    "keyword": null,
    "tpl": "permata_inquiry_pdf",
    "akun": [
      "120002",
      "1-102"
    ],
    "notes": "Bank Permata 00702297893 (Transaction Inquiry Permata eBusiness)."
  }
]$map$::jsonb;
BEGIN
    SELECT count(*) INTO v_n FROM management_clients
    WHERE deleted_at IS NULL AND upper(trim(nama_client)) IN ('PT ALAFAJORES BALI ENAK', 'PT ALFAJORES BALI ENAK');
    IF v_n = 0 THEN
        RAISE EXCEPTION 'Klien ABE belum ada di management_clients (dicari nama_client IN (''PT ALAFAJORES BALI ENAK'', ''PT ALFAJORES BALI ENAK'')). Buat dulu lewat halaman Clients, lalu jalankan ulang seed ini.';
    END IF;
    SELECT id, client_code INTO v_client_id, v_client_code FROM management_clients
    WHERE deleted_at IS NULL AND upper(trim(nama_client)) IN ('PT ALAFAJORES BALI ENAK', 'PT ALFAJORES BALI ENAK')
    ORDER BY (upper(trim(client_code)) = 'ABE') DESC, created_at
    LIMIT 1;
    IF v_n > 1 AND upper(trim(coalesce(v_client_code, ''))) <> 'ABE' THEN
        RAISE EXCEPTION 'Ada % klien aktif bernama ABE. Hapus/gabungkan duplikatnya dulu (supaya template tidak menempel ke klien yang salah), lalu jalankan ulang seed ini.', v_n;
    END IF;

    -- Template format 'Multi' (seed lama branch hendra) tidak dibaca extractor -> buang
    -- (template_id mapping yang menunjuknya otomatis NULL: FK ON DELETE SET NULL).
    DELETE FROM financial_transaction_bank_cash_import_templates
    WHERE client_id = v_client_id AND file_type = 'Multi';

    -- ---------------------------------------------------------
    -- Template ekstraksi (upsert per file_type + signature)
    -- ---------------------------------------------------------
    FOR t IN SELECT * FROM jsonb_array_elements(v_templates) LOOP
        SELECT id INTO v_tid FROM financial_transaction_bank_cash_import_templates
        WHERE client_id = v_client_id AND file_type = t->>'file_type' AND column_signature_hash = t->>'signature';
        IF v_tid IS NULL THEN
            INSERT INTO financial_transaction_bank_cash_import_templates (
                client_id, client_code, template_name, file_type, sheet_name, header_row_index, data_start_row_index,
                column_signature_hash, header_columns, mapping_rules, detected_by, ai_confidence, is_active, usage_count
            ) VALUES (
                v_client_id, coalesce(v_client_code, ''), t->>'name', t->>'file_type', NULL,
                (t->>'header_row_index')::int, (t->>'header_row_index')::int + 1,
                t->>'signature', t->'header_columns', t->'mapping_rules', 'manual', 100.00, true, 0
            ) RETURNING id INTO v_tid;
        ELSE
            UPDATE financial_transaction_bank_cash_import_templates
               SET template_name = t->>'name', header_columns = t->'header_columns', mapping_rules = t->'mapping_rules',
                   header_row_index = (t->>'header_row_index')::int, data_start_row_index = (t->>'header_row_index')::int + 1,
                   detected_by = 'manual', ai_confidence = 100.00, is_active = true,
                   deleted_at = NULL, deleted_by = NULL, edited_at = now()
             WHERE id = v_tid;
        END IF;
        v_tpl_ids := v_tpl_ids || jsonb_build_object(t->>'key', v_tid);
    END LOOP;

    -- ---------------------------------------------------------
    -- Mapping rekening / buku kas -> akun COA
    -- ---------------------------------------------------------
    FOR m IN SELECT * FROM jsonb_array_elements(v_mappings) LOOP
        v_coa := NULL;
        v_coa_kode := NULL;
        FOR v_kode IN SELECT jsonb_array_elements_text(m->'akun') LOOP
            SELECT count(*) INTO v_n FROM management_client_coa
            WHERE client_id = v_client_id AND deleted_at IS NULL AND (acc_no = v_kode OR source_acc_no = v_kode);
            IF v_n = 1 THEN
                SELECT id INTO v_coa FROM management_client_coa
                WHERE client_id = v_client_id AND deleted_at IS NULL AND (acc_no = v_kode OR source_acc_no = v_kode);
                v_coa_kode := v_kode;
                EXIT;
            END IF;
        END LOOP;
        IF v_coa IS NULL THEN
            RAISE NOTICE 'Mapping % % dilewati: tidak ada akun COA % di klien ini.',
                m->>'bank', coalesce(m->>'norek', m->>'keyword'), m->>'akun';
            CONTINUE;
        END IF;

        v_map_id := NULL;
        IF m->>'norek' IS NOT NULL THEN
            SELECT id INTO v_map_id FROM financial_transaction_bank_cash_bank_mappings
            WHERE client_id = v_client_id AND deleted_at IS NULL
              AND ltrim(regexp_replace(coalesce(account_number, ''), '\D', '', 'g'), '0') = ltrim(m->>'norek', '0')
            LIMIT 1;
        ELSE
            SELECT id INTO v_map_id FROM financial_transaction_bank_cash_bank_mappings
            WHERE client_id = v_client_id AND deleted_at IS NULL AND account_number IS NULL
              AND upper(trim(match_keyword)) = upper(m->>'keyword')
            LIMIT 1;
        END IF;

        IF v_map_id IS NULL THEN
            INSERT INTO financial_transaction_bank_cash_bank_mappings (
                client_id, client_code, bank_name, account_number, match_keyword, bank_coa_id, template_id, notes,
                is_active, usage_count
            ) VALUES (
                v_client_id, coalesce(v_client_code, ''), m->>'bank', m->>'norek', m->>'keyword', v_coa,
                (v_tpl_ids->>(m->>'tpl'))::uuid, m->>'notes', true, 0
            );
        ELSE
            UPDATE financial_transaction_bank_cash_bank_mappings
               SET bank_name = m->>'bank', account_number = m->>'norek', match_keyword = m->>'keyword',
                   bank_coa_id = v_coa, template_id = (v_tpl_ids->>(m->>'tpl'))::uuid, notes = m->>'notes',
                   is_active = true, edited_at = now()
             WHERE id = v_map_id;
        END IF;
        RAISE NOTICE 'Mapping % % -> akun %', m->>'bank', coalesce(m->>'norek', m->>'keyword'), v_coa_kode;
    END LOOP;
END
$do$;