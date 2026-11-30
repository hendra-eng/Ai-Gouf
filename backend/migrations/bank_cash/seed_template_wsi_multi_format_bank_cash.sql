-- seed_template_wsi_multi_format_bank_cash.sql
-- =============================================================
-- Template ekstraksi rekening koran (financial_transaction_bank_cash_import_templates)
-- + mapping rekening -> akun COA (financial_transaction_bank_cash_bank_mappings)
-- untuk klien WSI (PT WELL STAR INDONESIA). Format baru: 1 template PER BENTUK FILE, sama seperti seed ABE/NPI/UBD.
-- Menggantikan seed WSI lama (file_type 'Multi' + variants) yang tidak dibaca extractor; template 'Multi' lama dihapus.
--
-- HASIL UJI (extractor ASLI bank_statement_extractor.py ke 4 file contoh Juni 2026, semua 'verified' 100%, saldo berjalan 0 selisih):
--   key                 metode  baris  file contoh                               cek ringkasan
--   mandiri_kopra_pdf   words      98  WSI_MANDIRI_1750003270294_202606.pdf      debit 82 / kredit 16, total & saldo akhir cocok
--   mandiri_kopra_pdf   words       8  WSI_MANDIRI_1750036677788_202606.pdf      debit 4 / kredit 4, total & saldo akhir cocok
--   ocbc_pdf            grid        2  WSI_OCBC_IDR_163800002368_202606.pdf      debit 7 / kredit 34, saldo akhir 80.346
--   ocbc_pdf            grid        9  WSI_OCBC_USD_163800002368_202606.pdf      debit 31.315,02 / kredit 29.995,08, saldo akhir 95,66
--   Signature kedua template sama dengan seed NPI/ABE (Mandiri Kopra & OCBC 'Transaction Date | Value Date | Reference No. | Cheque No. ...').
--   Nominal USD disimpan apa adanya (tabel mutasi tidak punya kolom mata uang/kurs).
--
-- MAPPING (akun dicari lewat acc_no/source_acc_no dulu, lalu cadangan lewat NAMA akun kalau tepat 1 cocok):
--   Mandiri 1750003270294  -> 1-1001D  / nama '%MANDIRI%0294%'
--   Mandiri 1750036677788  -> 1-1103   / nama '%MANDIRI%7788%'
--   OCBC IDR (163800002368) -> 1-1104  / nama '%OCBC%IDR%'   kata kunci judul '163800002368 - IDR'
--   OCBC USD (163800002368) -> 1-1105  / nama '%OCBC%USD%'   kata kunci judul '163800002368 - USD'
--   OCBC IDR & USD bernomor SAMA, indeks unik melarang 2 mapping ber-account_number sama, jadi kedua mapping OCBC
--   TANPA nomor rekening dan dibedakan lewat teks awal PDF ("Account No : 163800002368 - IDR" / "- USD"; terbukti ada di kedua contoh).
--   JANGAN centang 'simpan mapping' saat upload OCBC: itu membuat mapping ber-nomor rekening yang mengambil alih kedua file.
--   Kode akun COA (1-1001D, 1-1103, 1-1104, 1-1105) MASIH DARI SEED LAMA -- belum dicek ke DB. Mapping yang akunnya tidak ketemu DILEWATI (NOTICE).
--
-- Klien dicari lewat nama_client = 'PT WELL STAR INDONESIA'. GAGAL kalau tidak ada.
-- BOLEH DIJALANKAN ULANG (upsert).
--
-- Cara pakai:
--   cd backend
--   venv/bin/python migrations/run_seed.py migrations/bank_cash/seed_template_wsi_multi_format_bank_cash.sql
--
-- Hapus total (lalu jalankan ulang):
--   DELETE FROM financial_transaction_bank_cash_bank_mappings m USING management_clients c
--    WHERE m.client_id = c.id AND upper(trim(c.nama_client)) IN ('PT WELL STAR INDONESIA');
--   DELETE FROM financial_transaction_bank_cash_import_templates t USING management_clients c
--    WHERE t.client_id = c.id AND upper(trim(c.nama_client)) IN ('PT WELL STAR INDONESIA');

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
    "key": "ocbc_pdf",
    "name": "OCBC - Account Statement (PDF)",
    "file_type": "PDF",
    "header_row_index": 1,
    "signature": "5fe193b3cdd3feb30bbeb79af4e0ad803ad8f33104f78a411dad9e272ed557f4",
    "header_columns": [
      "Transaction Date",
      "Value Date",
      "Reference No.",
      "Cheque No.",
      "Description",
      "Debit",
      "Credit",
      "Balance"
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
          "header": "Reference No.",
          "role": "reference"
        },
        {
          "header": "Cheque No.",
          "role": "ignore"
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
          "header": "Balance",
          "role": "balance"
        }
      ],
      "amount_mode": "split",
      "default_direction": null,
      "number_format": "en",
      "date_order": "dmy",
      "method": "grid",
      "bank_name": "OCBC"
    }
  }
]$tpl$::jsonb;
    v_mappings    JSONB := $map$[
  {
    "bank": "Mandiri",
    "norek": "1750003270294",
    "keyword": null,
    "tpl": "mandiri_kopra_pdf",
    "akun": [
      "1-1001D"
    ],
    "nama_like": [
      "%MANDIRI%0294%"
    ],
    "notes": "Bank Mandiri 1750003270294 (Kopra Account Statement). IDR #0294."
  },
  {
    "bank": "Mandiri",
    "norek": "1750036677788",
    "keyword": null,
    "tpl": "mandiri_kopra_pdf",
    "akun": [
      "1-1103"
    ],
    "nama_like": [
      "%MANDIRI%7788%"
    ],
    "notes": "Bank Mandiri 1750036677788 (Kopra Account Statement). IDR #7788."
  },
  {
    "bank": "OCBC",
    "norek": null,
    "keyword": "163800002368 - IDR",
    "tpl": "ocbc_pdf",
    "akun": [
      "1-1104"
    ],
    "nama_like": [
      "%OCBC%IDR%"
    ],
    "notes": "OCBC 163800002368 mata uang IDR. TANPA nomor rekening (IDR & USD bernomor sama), dicocokkan lewat kata kunci judul \"163800002368 - IDR\"."
  },
  {
    "bank": "OCBC",
    "norek": null,
    "keyword": "163800002368 - USD",
    "tpl": "ocbc_pdf",
    "akun": [
      "1-1105"
    ],
    "nama_like": [
      "%OCBC%USD%"
    ],
    "notes": "OCBC 163800002368 mata uang USD. TANPA nomor rekening (IDR & USD bernomor sama), dicocokkan lewat kata kunci judul \"163800002368 - USD\"."
  }
]$map$::jsonb;
BEGIN
    SELECT count(*) INTO v_n FROM management_clients
    WHERE deleted_at IS NULL AND upper(trim(nama_client)) IN ('PT WELL STAR INDONESIA');
    IF v_n = 0 THEN
        RAISE EXCEPTION 'Klien WSI belum ada di management_clients (dicari nama_client IN (''PT WELL STAR INDONESIA'')). Buat dulu lewat halaman Clients, lalu jalankan ulang seed ini.';
    END IF;
    SELECT id, client_code INTO v_client_id, v_client_code FROM management_clients
    WHERE deleted_at IS NULL AND upper(trim(nama_client)) IN ('PT WELL STAR INDONESIA')
    ORDER BY (upper(trim(client_code)) = 'WSI') DESC, created_at
    LIMIT 1;
    IF v_n > 1 AND upper(trim(coalesce(v_client_code, ''))) <> 'WSI' THEN
        RAISE EXCEPTION 'Ada % klien aktif bernama WSI. Hapus/gabungkan duplikatnya dulu (supaya template tidak menempel ke klien yang salah), lalu jalankan ulang seed ini.', v_n;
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