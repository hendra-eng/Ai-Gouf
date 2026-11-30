-- seed_template_sau_multi_format_bank_cash.sql
-- =============================================================
-- Template ekstraksi rekening koran / kas (financial_transaction_bank_cash_import_templates)
-- + mapping rekening/kas -> akun COA (financial_transaction_bank_cash_bank_mappings)
-- untuk klien SAU (CV SUMBER ALODIE UTAMA). Format baru: 1 template PER BENTUK FILE, seperti seed ABE/WSI/NPI.
-- Menggantikan seed SAU lama (file_type 'Multi' + variants + resep bca_pdf/bri_pdf/mandiri_pdf/kas_kasir_xlsx
-- yang tidak ada/tidak dibaca extractor sekarang); template 'Multi' lama milik klien ini dihapus.
--
-- HASIL UJI (extractor ASLI bank_statement_extractor.py ke 4 file contoh Juni 2026, semua 'verified' 100%,
-- dijalankan juga LEWAT template seed ini -> hasil sama):
--   key               metode  baris  file contoh                                  cek ringkasan
--   bca_pdf           words   1.422  SAU_BCA_06281900118_202606.pdf                debit/kredit + jumlah baris + saldo akhir cocok
--   bri_pdf           words     288  SAU_BRI_1751950554900542085_202606.pdf       total debit/kredit + saldo akhir cocok
--   mandiri_kopra_pdf words     302  SAU_MANDIRI_1290011863475_202606.pdf         debit 15 / kredit 287, total & saldo akhir cocok
--   kas_kasir_xlsx    table   1.286  Laporan_Data_Kas_Kasir_Finance_Juni_2026.xlsx  sheet Data, header baris 5; saldo awal 1.274.590.096, akhir 985.362.866
--   Signature BCA & Mandiri sama dgn seed ABE; BRI sama dgn seed AADL. Kas Kasir: 1 baris tanggal tanpa nominal dilewati (peringatan wajar).
--
-- MAPPING (akun dicari lewat acc_no/source_acc_no dulu, lalu cadangan lewat NAMA akun kalau tepat 1 cocok):
--   BCA      6281900118        -> 11200001  (cadangan nama '%BCA%')
--   Mandiri  1290011863475     -> 11200002  (cadangan nama '%MANDIRI%')
--   BRI      140301000103562   -> 11200003  (cadangan nama '%BRI%')   nomor di NAMA FILE (1751950554900542085) BEDA dgn nomor di dokumen
--   Kas Kasir kata kunci judul 'LAPORAN KAS KASIR FINANCE' -> 11100002 (cadangan nama '%KAS%KASIR%')
--   Kode akun COA di atas MASIH DARI SEED LAMA -- belum dicek ke DB. Mapping yang akunnya tidak ketemu DILEWATI (NOTICE).
--
-- Klien dicari lewat nama_client = 'CV SUMBER ALODIE UTAMA'. GAGAL kalau tidak ada.
-- BOLEH DIJALANKAN ULANG (upsert).
--
-- Cara pakai:
--   cd backend
--   venv/bin/python migrations/run_seed.py migrations/bank_cash/seed_template_sau_multi_format_bank_cash.sql
--
-- Hapus total (lalu jalankan ulang):
--   DELETE FROM financial_transaction_bank_cash_bank_mappings m USING management_clients c
--    WHERE m.client_id = c.id AND upper(trim(c.nama_client)) IN ('CV SUMBER ALODIE UTAMA');
--   DELETE FROM financial_transaction_bank_cash_import_templates t USING management_clients c
--    WHERE t.client_id = c.id AND upper(trim(c.nama_client)) IN ('CV SUMBER ALODIE UTAMA');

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
    "key": "bri_pdf",
    "name": "BRI - Laporan Transaksi Finansial IBBIZ (PDF)",
    "file_type": "PDF",
    "header_row_index": 1,
    "signature": "a4fb6183c395e851688fdf816e45630e7fa62b10075bc4287efed290f4aff457",
    "header_columns": [
      "Tanggal Transaksi",
      "Uraian Transaksi",
      "Teller",
      "Debet",
      "Kredit",
      "Saldo"
    ],
    "mapping_rules": {
      "columns": [
        {
          "header": "Tanggal Transaksi",
          "role": "date"
        },
        {
          "header": "Uraian Transaksi",
          "role": "description"
        },
        {
          "header": "Teller",
          "role": "reference"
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
      "number_format": "en",
      "date_order": "dmy",
      "method": "words",
      "bank_name": "BRI"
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
    "key": "kas_kasir_xlsx",
    "name": "Laporan Kas Kasir Finance (Excel, sheet Data)",
    "file_type": "Excel",
    "sheet_name": "Data",
    "header_row_index": 5,
    "signature": "8dba4029b3cd2f33bd6e029efe6421766c2fd5baf786df2e55abad25390f4331",
    "header_columns": [
      "Tanggal",
      "NO. JURNAL",
      "KETERANGAN",
      "ACCOUNT",
      "KAS MASUK",
      "KAS KELUAR",
      "SALDO UANG FISIK",
      "Keterangan",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      ""
    ],
    "mapping_rules": {
      "columns": [
        {
          "header": "Tanggal",
          "role": "date"
        },
        {
          "header": "NO. JURNAL",
          "role": "reference"
        },
        {
          "header": "KETERANGAN",
          "role": "description"
        },
        {
          "header": "ACCOUNT",
          "role": "reference"
        },
        {
          "header": "KAS MASUK",
          "role": "credit"
        },
        {
          "header": "KAS KELUAR",
          "role": "debit"
        },
        {
          "header": "SALDO UANG FISIK",
          "role": "balance"
        },
        {
          "header": "Keterangan",
          "role": "reference"
        },
        {
          "header": "",
          "role": "ignore"
        },
        {
          "header": "",
          "role": "ignore"
        },
        {
          "header": "",
          "role": "ignore"
        },
        {
          "header": "",
          "role": "ignore"
        },
        {
          "header": "",
          "role": "ignore"
        },
        {
          "header": "",
          "role": "ignore"
        },
        {
          "header": "",
          "role": "ignore"
        },
        {
          "header": "",
          "role": "ignore"
        },
        {
          "header": "",
          "role": "ignore"
        },
        {
          "header": "",
          "role": "ignore"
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
      "bank_name": null
    }
  }
]$tpl$::jsonb;
    v_mappings    JSONB := $map$[
  {
    "bank": "BCA",
    "norek": "6281900118",
    "keyword": null,
    "tpl": "bca_pdf",
    "akun": [
      "11200001"
    ],
    "nama_like": [
      "%BCA%"
    ],
    "notes": "Bank BCA 6281900118 (Rekening Giro KCP Arundina Cibubur)."
  },
  {
    "bank": "Mandiri",
    "norek": "1290011863475",
    "keyword": null,
    "tpl": "mandiri_kopra_pdf",
    "akun": [
      "11200002"
    ],
    "nama_like": [
      "%MANDIRI%"
    ],
    "notes": "Bank Mandiri 1290011863475 (Kopra Account Statement, KCP Jkt Cimanggis)."
  },
  {
    "bank": "BRI",
    "norek": "140301000103562",
    "keyword": null,
    "tpl": "bri_pdf",
    "akun": [
      "11200003"
    ],
    "nama_like": [
      "%BRI%"
    ],
    "notes": "Bank BRI 140301000103562 (Britama Bisnis SME). Nomor di NAMA FILE (1751950554900542085) beda dgn nomor di dokumen; mapping memakai nomor di dokumen."
  },
  {
    "bank": "Kas Kasir",
    "norek": null,
    "keyword": "LAPORAN KAS KASIR FINANCE",
    "tpl": "kas_kasir_xlsx",
    "akun": [
      "11100002"
    ],
    "nama_like": [
      "%KAS%KASIR%"
    ],
    "notes": "Laporan Data Kas Kasir Finance (Excel sheet Data); dikenali dari judul laporan."
  }
]$map$::jsonb;
BEGIN
    SELECT count(*) INTO v_n FROM management_clients
    WHERE deleted_at IS NULL AND upper(trim(nama_client)) IN ('CV SUMBER ALODIE UTAMA');
    IF v_n = 0 THEN
        RAISE EXCEPTION 'Klien SAU belum ada di management_clients (dicari nama_client IN (''CV SUMBER ALODIE UTAMA'')). Buat dulu lewat halaman Clients, lalu jalankan ulang seed ini.';
    END IF;
    SELECT id, client_code INTO v_client_id, v_client_code FROM management_clients
    WHERE deleted_at IS NULL AND upper(trim(nama_client)) IN ('CV SUMBER ALODIE UTAMA')
    ORDER BY (upper(trim(client_code)) = 'SAU') DESC, created_at
    LIMIT 1;
    IF v_n > 1 AND upper(trim(coalesce(v_client_code, ''))) <> 'SAU' THEN
        RAISE EXCEPTION 'Ada % klien aktif bernama SAU. Hapus/gabungkan duplikatnya dulu (supaya template tidak menempel ke klien yang salah), lalu jalankan ulang seed ini.', v_n;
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
                v_client_id, coalesce(v_client_code, ''), t->>'name', t->>'file_type', NULLIF(t->>'sheet_name', ''),
                (t->>'header_row_index')::int, (t->>'header_row_index')::int + 1,
                t->>'signature', t->'header_columns', t->'mapping_rules', 'manual', 100.00, true, 0
            ) RETURNING id INTO v_tid;
        ELSE
            UPDATE financial_transaction_bank_cash_import_templates
               SET template_name = t->>'name', sheet_name = NULLIF(t->>'sheet_name', ''), header_columns = t->'header_columns', mapping_rules = t->'mapping_rules',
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