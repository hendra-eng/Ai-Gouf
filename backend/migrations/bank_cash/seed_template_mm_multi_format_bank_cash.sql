-- seed_template_mm_multi_format_bank_cash.sql
-- =============================================================
-- Template ekstraksi rekening koran (financial_transaction_bank_cash_import_templates)
-- + mapping rekening -> akun COA (financial_transaction_bank_cash_bank_mappings)
-- untuk klien MM (PT MALA MADRE MOTORCYCLES BALI). Format baru: 1 template PER BENTUK FILE, sama seperti seed WSI/ABE/NPI.
-- Klien dicari lewat client_code = 'MM' (BUKAN nama: nama klien sudah diganti dari 'MALA MADRID').
--
-- HASIL UJI (extractor ASLI bank_statement_extractor.py ke 5 file contoh Juni-Agustus 2026, semua 'verified' 100%):
--   key                  metode  baris  file contoh                              cek ringkasan
--   permata_me_stmt_pdf  words    188   MM_PERMATA_4120987580_202606.pdf         debit 393.450.679 / kredit 385.527.664, saldo 12.570.696,64 -> 4.647.681,64
--   permata_me_stmt_pdf  words    185   MM_PERMATA_4120987580_202607.pdf         debit 233.343.615 / kredit 228.936.094, saldo 4.647.681,64 -> 240.160,64
--   permata_me_stmt_pdf  words    179   MM_PERMATA_4120987580_202608.pdf         debit 61.394.904 / kredit 61.185.227, saldo 240.160,64 -> 30.483,64
--   permata_ebiz_csv     table    180   MM_PERMATA_09814356202_202606.csv        debit 135.561.629 / kredit 126.701.245, saldo 14.287.153,37 -> 5.426.769,37
--   permata_ebiz_csv     table    151   MM_PERMATA_09814356202_202607.csv        debit 129.576.753 / kredit 483.739.197, saldo 5.426.769,37 -> 359.589.213,37
--   permata_inquiry_pdf  recipe     -   transaction_history (1 Agu - 4 Sep)      BELUM DIUJI dengan file MM; template disalin dari seed ABE (resep permata_inquiry, verified di ABE)
--   Saldo berantai antar bulan cocok (Jun -> Jul -> Agu untuk 4120987580; Jun -> Jul untuk 09814356202).
--
-- CATATAN PENTING:
--   1) PDF 4120987580 BUKAN format 'Transaction History' (resep permata_me). Ini Rekening Koran resmi (Tgl Trx | Tgl Valuta | Uraian | Debet |
--      Kredit | Saldo) yang dibaca jalur generik 'words'. Hanya bagian IDR yang ber-transaksi; sub-rekening AUD & USD (hanya saldo awal) tidak menghasilkan baris.
--   2) PERLU patch extractor (bank_statement_extractor.py, _jalur_words): baris "Total <debit> <kredit>" yang jatuh di halaman yang sama
--      dengan transaksi terakhir (PDF Juli & Agustus) terbaca sebagai sambungan transaksi terakhir dan menimpa debit/kredit-nya
--      (Juli: PENDAPATAN BUNGA debit 233.343.615; Agustus: baris terakhir kredit 61.185.227; status jadi 'partial' 99,5%/99,4%).
--      Tanpa patch itu, seed ini tetap jalan tetapi 2 baris tersebut salah. Juni tidak terpengaruh.
--   3) Nomor rekening 4120987580 tidak ada di halaman 1 PDF (extractor hanya membaca halaman 1) -> mapping memakai kata kunci CIF 'D00256T'.
--      CSV eBusiness tidak memuat nomor rekening sama sekali -> mapping dicocokkan lewat template CSV. SELALU_PILIH_AKUN tetap meminta akun manual.
--   4) CSV 09814356202 memakai 2 baris judul (Amount = Debit | Credit; kolom kredit tak berjudul) sehingga deteksi otomatis hanya membaca debit
--      dan membuang 42 baris kredit. Template CSV ini memetakan kolom secara eksplisit (debit = kolom 5, kredit = kolom 6).
--   5) Akun COA: 09814356202 -> '020' Permata Malamadre; 4120987580 -> '021' Cash on PermataNet (ASUMSI, rekening atas nama pribadi DIRK GOETZ;
--      ganti baris "akun"/"nama_like" mapping ke-2 kalau akunnya lain). Mapping yang akunnya tidak ketemu DILEWATI (NOTICE).
--   6) Kalau PDF transaction_history 1 Agu - 4 Sep dipakai, JANGAN upload CSV Agustus (tumpang tindih).
--
-- BOLEH DIJALANKAN ULANG (upsert).
--
-- Cara pakai:
--   cd backend
--   venv/bin/python migrations/run_seed.py migrations/bank_cash/seed_template_mm_multi_format_bank_cash.sql
--
-- Hapus total (lalu jalankan ulang):
--   DELETE FROM financial_transaction_bank_cash_bank_mappings m USING management_clients c
--    WHERE m.client_id = c.id AND upper(trim(c.client_code)) = 'MM';
--   DELETE FROM financial_transaction_bank_cash_import_templates t USING management_clients c
--    WHERE t.client_id = c.id AND upper(trim(c.client_code)) = 'MM';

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
    "key": "permata_me_stmt_pdf",
    "name": "Permata - Rekening Koran Permata ME Saver (PDF)",
    "file_type": "PDF",
    "header_row_index": 1,
    "signature": "e3334805228254d535918d9b58fb689b1400ce3324ab2834ef5e35b78b6dfbbe",
    "header_columns": [
      "Tgl Trx.",
      "Tgl Valuta",
      "Uraian Trx.",
      "Debet",
      "Kredit",
      "Saldo"
    ],
    "mapping_rules": {
      "columns": [
        {
          "header": "Tgl Trx.",
          "role": "date"
        },
        {
          "header": "Tgl Valuta",
          "role": "ignore"
        },
        {
          "header": "Uraian Trx.",
          "role": "description"
        },
        {
          "header": "Debet",
          "role": "debit"
        },
        {
          "header": "Kredit",
          "role": "credit"
        },
        {
          "header": "Saldo",
          "role": "balance"
        }
      ],
      "amount_mode": "split",
      "default_direction": null,
      "number_format": "id",
      "date_order": "dmy",
      "method": "words",
      "bank_name": "Permata"
    }
  },
  {
    "key": "permata_ebiz_csv",
    "name": "Permata eBusiness - Transaction Inquiry (CSV)",
    "file_type": "CSV",
    "header_row_index": 1,
    "signature": "2f96ab5e0ed3fe791b6e6ce780de4dbd0863f0d88b0f48ab098a64ba476b0249",
    "header_columns": [
      "Transaction Date",
      "Value Date",
      "Transaction Code",
      "Transaction Type",
      "Amount",
      "",
      "Cheque Number.",
      "Reference Number",
      "Description",
      "Customer Reference Number",
      ""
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
          "header": "Transaction Code",
          "role": "ignore"
        },
        {
          "header": "Transaction Type",
          "role": "ignore"
        },
        {
          "header": "Amount",
          "role": "debit"
        },
        {
          "header": "",
          "role": "credit"
        },
        {
          "header": "Cheque Number.",
          "role": "ignore"
        },
        {
          "header": "Reference Number",
          "role": "reference"
        },
        {
          "header": "Description",
          "role": "description"
        },
        {
          "header": "Customer Reference Number",
          "role": "reference"
        },
        {
          "header": "",
          "role": "ignore"
        }
      ],
      "amount_mode": "split",
      "default_direction": null,
      "number_format": "en",
      "date_order": "dmy",
      "method": "table",
      "bank_name": "Permata"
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
  }
]$tpl$::jsonb;
    v_mappings    JSONB := $map$[
  {
    "bank": "Permata",
    "norek": "09814356202",
    "keyword": null,
    "tpl": "permata_ebiz_csv",
    "akun": [
      "020"
    ],
    "nama_like": [
      "%PERMATA%MALAMADRE%"
    ],
    "notes": "Permata eBusiness 09814356202 (Transaction Inquiry; CSV bulanan & PDF transaction_history). CSV tidak memuat nomor rekening: dicocokkan lewat template CSV."
  },
  {
    "bank": "Permata",
    "norek": "4120987580",
    "keyword": "D00256T",
    "tpl": "permata_me_stmt_pdf",
    "akun": [
      "021"
    ],
    "nama_like": [
      "%CASH ON PERMATANET%"
    ],
    "notes": "Permata ME Saver 4120987580 (rekening koran bulanan, bagian IDR). Nomor rekening tidak ada di halaman 1 PDF: dicocokkan lewat kata kunci CIF D00256T."
  }
]$map$::jsonb;
BEGIN
    SELECT count(*) INTO v_n FROM management_clients
    WHERE deleted_at IS NULL AND upper(trim(client_code)) = 'MM';
    IF v_n = 0 THEN
        RAISE EXCEPTION 'Klien MM belum ada di management_clients (dicari client_code = ''MM''). Buat dulu lewat halaman Clients, lalu jalankan ulang seed ini.';
    END IF;
    IF v_n > 1 THEN
        RAISE EXCEPTION 'Ada % klien aktif ber-client_code MM. Hapus/gabungkan duplikatnya dulu, lalu jalankan ulang seed ini.', v_n;
    END IF;
    SELECT id, client_code INTO v_client_id, v_client_code FROM management_clients
    WHERE deleted_at IS NULL AND upper(trim(client_code)) = 'MM';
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
        IF v_coa IS NULL AND m ? 'nama_like' THEN
            -- cadangan: cari lewat NAMA akun (hanya dipakai kalau tepat 1 akun cocok)
            FOR v_kode IN SELECT jsonb_array_elements_text(m->'nama_like') LOOP
                SELECT count(*) INTO v_n FROM management_client_coa
                WHERE client_id = v_client_id AND deleted_at IS NULL AND account_name ILIKE v_kode;
                IF v_n = 1 THEN
                    SELECT id, acc_no INTO v_coa, v_coa_kode FROM management_client_coa
                    WHERE client_id = v_client_id AND deleted_at IS NULL AND account_name ILIKE v_kode;
                    EXIT;
                END IF;
            END LOOP;
        END IF;
        IF v_coa IS NULL THEN
            RAISE NOTICE 'Mapping % % dilewati: tidak ada akun COA % di klien ini.',
                m->>'bank', coalesce(m->>'norek', m->>'keyword'), m->'akun';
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