-- Dimensi cabang / departemen / proyek / cost center (Financial Statements tahap 3). Dijalankan oleh 83-dimensions.py. Idempoten.
-- Hanya menambah kolom NULL dan 2 tabel. Dokumen lama tidak berubah: dimensinya kosong sampai ditandai pengguna.

ALTER TABLE financial_transaction_journal_entry_draft_lines
    ADD COLUMN IF NOT EXISTS branch varchar(150), ADD COLUMN IF NOT EXISTS department varchar(150), ADD COLUMN IF NOT EXISTS project varchar(150);
ALTER TABLE financial_transaction_purchase_transactions
    ADD COLUMN IF NOT EXISTS branch varchar(150), ADD COLUMN IF NOT EXISTS department varchar(150),
    ADD COLUMN IF NOT EXISTS project varchar(150), ADD COLUMN IF NOT EXISTS cost_center varchar(150);
ALTER TABLE financial_transaction_bank_cash_transactions
    ADD COLUMN IF NOT EXISTS branch varchar(150), ADD COLUMN IF NOT EXISTS department varchar(150),
    ADD COLUMN IF NOT EXISTS project varchar(150), ADD COLUMN IF NOT EXISTS cost_center varchar(150);
ALTER TABLE asset_inventory_warehouses ADD COLUMN IF NOT EXISTS branch varchar(150);
ALTER TABLE asset_inventory_journals ADD COLUMN IF NOT EXISTS branch varchar(150);

-- Jurnal aset tetap dulu membaca cabang & departemen dari data aset SAAT INI: memindahkan aset ke cabang lain ikut
-- mengubah laporan masa lalu. Sekarang disimpan di jurnalnya. Isi awal = nilai yang selama ini dipakai laporan, jadi
-- tidak ada angka yang berubah. Trigger dimatikan sebentar karena kunci periode menolak UPDATE jurnal lama.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema()
                    AND table_name = 'asset_fixed_asset_journals' AND column_name = 'branch') THEN
        ALTER TABLE asset_fixed_asset_journals ADD COLUMN branch varchar(255), ADD COLUMN department varchar(255);
        ALTER TABLE asset_fixed_asset_journals DISABLE TRIGGER USER;
        UPDATE asset_fixed_asset_journals j SET branch = a.branch, department = a.department
          FROM asset_fixed_assets a WHERE a.id = j.asset_id AND (a.branch IS NOT NULL OR a.department IS NOT NULL);
        ALTER TABLE asset_fixed_asset_journals ENABLE TRIGGER USER;
    END IF;
END $$;

-- Baris arus kas metode langsung per akun (NULL = otomatis dari standard code / nama akun).
ALTER TABLE management_client_fs_mappings ADD COLUMN IF NOT EXISTS cash_flow_direct varchar(40);

-- Daftar nilai dimensi per klien: sumber pilihan di formulir & ejaan baku ("jakarta" dan "Jakarta " = 1 cabang).
CREATE TABLE IF NOT EXISTS management_client_dimensions (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id       uuid NOT NULL REFERENCES management_clients(id) ON DELETE CASCADE,
    dimension       text NOT NULL CHECK (dimension IN ('branch','department','project','cost_center')),
    name            varchar(150) NOT NULL CHECK (name = btrim(name) AND name <> ''),
    is_active       boolean NOT NULL DEFAULT true,
    created_at      timestamptz NOT NULL DEFAULT now(),
    created_by_name text
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_management_client_dimensions ON management_client_dimensions (client_id, dimension, lower(name));

-- Dimensi yang ditetapkan SETELAH dokumen di-post (baris posted tidak boleh diedit). Hanya ditambah; yang berlaku =
-- baris terakhir per (jurnal, baris, dimensi). value NULL = dikosongkan. Nilai uang, akun, dan tanggal tidak tersentuh.
CREATE TABLE IF NOT EXISTS gl_dimension_tags (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id       uuid NOT NULL,
    source_kind     text NOT NULL CHECK (source_kind IN ('journal_entry','sales','purchase','cash_bank','fixed_asset','inventory','other')),
    source_id       uuid NOT NULL,
    line_key        text NOT NULL,           -- detail_line_id; baris pembalik (RV-) ikut baris asalnya
    dimension       text NOT NULL CHECK (dimension IN ('branch','department','project','cost_center')),
    value           varchar(150),
    old_value       varchar(255),
    batch_id        uuid NOT NULL,
    reason          text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    created_by      uuid,
    created_by_name text
);
CREATE INDEX IF NOT EXISTS idx_gl_dimension_tags_doc ON gl_dimension_tags (client_id, source_id, line_key, dimension, id DESC);

CREATE OR REPLACE FUNCTION fs_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'This history is permanent and cannot be changed.' USING ERRCODE = '23514';
END $$;
DROP TRIGGER IF EXISTS trg_gl_dimension_tags_append_only ON gl_dimension_tags;
CREATE TRIGGER trg_gl_dimension_tags_append_only BEFORE UPDATE OR DELETE ON gl_dimension_tags FOR EACH ROW EXECUTE FUNCTION fs_append_only();

ALTER TABLE management_client_dimensions ENABLE ROW LEVEL SECURITY;
ALTER TABLE gl_dimension_tags ENABLE ROW LEVEL SECURITY;

-- Penandaan memakai antrean buku besar yang sama dengan posting (migration 82).
DO $$
BEGIN
    IF to_regclass('gl_posting_queue') IS NOT NULL THEN
        CREATE OR REPLACE FUNCTION gl_queue_tag() RETURNS trigger LANGUAGE plpgsql AS $f$
        BEGIN
            INSERT INTO gl_posting_queue (client_id, source_kind, source_id) SELECT DISTINCT client_id, source_kind, source_id FROM baru;
            RETURN NULL;
        END $f$;
        DROP TRIGGER IF EXISTS trg_gl_queue ON gl_dimension_tags;
        CREATE TRIGGER trg_gl_queue AFTER INSERT ON gl_dimension_tags REFERENCING NEW TABLE AS baru FOR EACH STATEMENT EXECUTE FUNCTION gl_queue_tag();
    END IF;
END $$;

-- Isi awal daftar dari nilai yang sudah dipakai. Ejaan yang paling sering dipakai menjadi ejaan baku.
INSERT INTO management_client_dimensions (client_id, dimension, name)
SELECT DISTINCT ON (client_id, dimension, lower(name)) client_id, dimension, name
  FROM (
    SELECT client_id, dimension, left(btrim(v), 150) AS name, count(*) AS n FROM (
        SELECT management_client_id AS client_id, 'branch' AS dimension, cabang::text AS v FROM financial_transaction_sales_invoices WHERE deleted_at IS NULL
        UNION ALL SELECT management_client_id, 'project', project_name FROM financial_transaction_sales_invoices WHERE deleted_at IS NULL
        UNION ALL SELECT d.management_client_id, 'cost_center', l.cost_center FROM financial_transaction_journal_entry_draft_lines l
                    JOIN financial_transaction_journal_entry_drafts d ON d.id = l.draft_id WHERE d.deleted_at IS NULL
        UNION ALL SELECT client_id, 'branch', branch FROM asset_other_transactions WHERE deleted_at IS NULL
        UNION ALL SELECT client_id, 'department', department FROM asset_other_transactions WHERE deleted_at IS NULL
        UNION ALL SELECT client_id, 'project', project FROM asset_other_transactions WHERE deleted_at IS NULL
        UNION ALL SELECT client_id, 'cost_center', cost_center FROM asset_other_transactions WHERE deleted_at IS NULL
        UNION ALL SELECT client_id, 'branch', branch FROM asset_fixed_assets WHERE deleted_at IS NULL
        UNION ALL SELECT client_id, 'department', department FROM asset_fixed_assets WHERE deleted_at IS NULL
    ) semua WHERE btrim(COALESCE(v, '')) <> '' AND client_id IN (SELECT id FROM management_clients) GROUP BY 1, 2, 3
  ) hitung ORDER BY client_id, dimension, lower(name), n DESC, name
ON CONFLICT DO NOTHING;
