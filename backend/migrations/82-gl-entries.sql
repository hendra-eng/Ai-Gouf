-- Buku besar permanen (Financial Statements tahap 2). Dijalankan oleh 82-gl-entries.py. Idempoten.
-- Tidak mengubah tabel transaksi; hanya menambah 3 tabel dan trigger penanda di tabel sumber jurnal.

-- 1) Baris jurnal. Hanya boleh DITAMBAH. Koreksi = baris 'cancel' (kebalikan) + baris 'post' revisi baru.
CREATE TABLE IF NOT EXISTS gl_entries (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id        uuid NOT NULL,
    source_kind      text NOT NULL CHECK (source_kind IN ('journal_entry','sales','purchase','cash_bank','fixed_asset','inventory','other')),
    source_id        uuid NOT NULL,
    journal_key      text NOT NULL,              -- jurnal_id di laporan; dokumen + pembaliknya (RV-) punya kunci berbeda
    line_key         text NOT NULL,
    line_no          integer,
    revision         integer NOT NULL CHECK (revision > 0),
    entry_type       text NOT NULL CHECK (entry_type IN ('post','cancel')),
    cancels_entry_id bigint REFERENCES gl_entries(id),
    entry_date       date NOT NULL,
    document_no      text,
    account_code     text NOT NULL CHECK (btrim(account_code) <> ''),
    account_name     text,
    description      text,
    party            text,
    debit            numeric(24,2) NOT NULL,
    credit           numeric(24,2) NOT NULL,
    cost_center      text,
    branch           text,
    project          text,
    department       text,
    is_adjustment    boolean NOT NULL DEFAULT false,
    is_closing       boolean NOT NULL DEFAULT false,
    reason           text NOT NULL CHECK (reason IN ('backfill','posting','correction','resync')),
    created_at       timestamptz NOT NULL DEFAULT now(),
    CHECK ((entry_type = 'cancel') = (cancels_entry_id IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_gl_entries_post ON gl_entries (client_id, journal_key, line_key, revision) WHERE entry_type = 'post';
-- Satu baris hanya bisa dibatalkan sekali.
CREATE UNIQUE INDEX IF NOT EXISTS uq_gl_entries_cancels ON gl_entries (cancels_entry_id) WHERE cancels_entry_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_gl_entries_client_date ON gl_entries (client_id, entry_date);
CREATE INDEX IF NOT EXISTS idx_gl_entries_source ON gl_entries (client_id, source_kind, source_id);

CREATE OR REPLACE FUNCTION gl_entries_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Ledger entries are permanent. Correct the source document instead.' USING ERRCODE = '23514';
END $$;
DROP TRIGGER IF EXISTS trg_gl_entries_append_only ON gl_entries;
CREATE TRIGGER trg_gl_entries_append_only BEFORE UPDATE OR DELETE ON gl_entries FOR EACH ROW EXECUTE FUNCTION gl_entries_append_only();
DROP TRIGGER IF EXISTS trg_gl_entries_no_truncate ON gl_entries;
CREATE TRIGGER trg_gl_entries_no_truncate BEFORE TRUNCATE ON gl_entries FOR EACH STATEMENT EXECUTE FUNCTION gl_entries_append_only();

-- 2) Status per klien. shadow = ditulis & dibandingkan, laporan masih dari modul; active = laporan membaca gl_entries.
CREATE TABLE IF NOT EXISTS gl_ledger_state (
    client_id      uuid PRIMARY KEY,
    mode           text NOT NULL DEFAULT 'shadow' CHECK (mode IN ('shadow','active')),
    backfilled_at  timestamptz,
    last_check_at  timestamptz,
    last_check     jsonb,
    changed_at     timestamptz,
    changed_by     uuid,
    changed_by_name text,
    CHECK (mode = 'shadow' OR backfilled_at IS NOT NULL)
);

-- 3) Dokumen posted yang berubah dan belum dicatat ke gl_entries. Diisi trigger, dikosongkan aplikasi sebelum commit.
CREATE TABLE IF NOT EXISTS gl_posting_queue (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id   uuid NOT NULL,
    source_kind text NOT NULL,
    source_id   uuid NOT NULL,
    txid        bigint NOT NULL DEFAULT txid_current(),  -- transaksi yang mengubah dokumennya
    queued_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_gl_posting_queue_client ON gl_posting_queue (client_id);
CREATE INDEX IF NOT EXISTS idx_gl_posting_queue_txid ON gl_posting_queue (txid);

-- Tabel ini hanya untuk backend (pemilik tabel). RLS tanpa policy menutup akses lewat API publik Supabase.
ALTER TABLE gl_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE gl_ledger_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE gl_posting_queue ENABLE ROW LEVEL SECURITY;

-- Header: argumen = kind, kolom status, status yang dibukukan, kolom klien.
CREATE OR REPLACE FUNCTION gl_queue_header() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    a jsonb; b jsonb; s jsonb;
    booked text[] := string_to_array(TG_ARGV[2], ',');
BEGIN
    IF TG_OP <> 'INSERT' THEN a := to_jsonb(OLD); END IF;
    IF TG_OP <> 'DELETE' THEN b := to_jsonb(NEW); END IF;
    IF COALESCE(lower(a->>TG_ARGV[1]) = ANY(booked), false) OR COALESCE(lower(b->>TG_ARGV[1]) = ANY(booked), false) THEN
        INSERT INTO gl_posting_queue (client_id, source_kind, source_id)
        SELECT DISTINCT (x->>TG_ARGV[3])::uuid, TG_ARGV[0], (x->>'id')::uuid
          FROM unnest(ARRAY[a, b]) x WHERE x IS NOT NULL AND x->>TG_ARGV[3] IS NOT NULL;
    END IF;
    RETURN NULL;
END $$;

-- Baris / mapping: argumen = kind, kolom status induk, status yang dibukukan, kolom klien induk, tabel induk, kolom FK.
CREATE OR REPLACE FUNCTION gl_queue_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    a jsonb; b jsonb;
BEGIN
    IF TG_OP <> 'INSERT' THEN a := to_jsonb(OLD); END IF;
    IF TG_OP <> 'DELETE' THEN b := to_jsonb(NEW); END IF;
    EXECUTE format(
        'INSERT INTO gl_posting_queue (client_id, source_kind, source_id)
         SELECT p.%1$I, $1, p.id FROM %2$I p
          WHERE p.id IN ($2, $3) AND lower(p.%3$I) = ANY($4) AND p.%1$I IS NOT NULL',
        TG_ARGV[3], TG_ARGV[4], TG_ARGV[1])
    USING TG_ARGV[0], (a->>TG_ARGV[5])::uuid, (b->>TG_ARGV[5])::uuid, string_to_array(TG_ARGV[2], ',');
    RETURN NULL;
END $$;

DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT * FROM (VALUES
        ('financial_transaction_journal_entry_drafts','financial_transaction_journal_entry_draft_lines','draft_id','journal_entry','status','posted','management_client_id'),
        ('financial_transaction_sales_invoices','financial_transaction_sales_account_mappings','invoice_id','sales','posting_status','posted,partial,paid','management_client_id'),
        ('financial_transaction_purchase_transactions','financial_transaction_purchase_transaction_lines','transaction_id','purchase','status','posted','management_client_id'),
        ('financial_transaction_bank_cash_transactions','financial_transaction_bank_cash_transaction_lines','transaction_id','cash_bank','status','posted,reversed','client_id'),
        ('asset_fixed_asset_journals','asset_fixed_asset_journal_lines','journal_id','fixed_asset','status','posted,reversed','client_id'),
        ('asset_inventory_journals','asset_inventory_journal_lines','journal_id','inventory','status','posted,reversed','client_id'),
        ('asset_other_transactions','asset_other_transaction_lines','journal_id','other','status','posted,reversed','client_id')
    ) v(header, line, fk, kind, status_col, booked, client_col)
    LOOP
        IF to_regclass(r.header) IS NULL OR to_regclass(r.line) IS NULL THEN
            RAISE NOTICE 'Tabel % / % tidak ada, trigger dilewati.', r.header, r.line;
            CONTINUE;
        END IF;
        EXECUTE format('DROP TRIGGER IF EXISTS trg_gl_queue ON %I', r.header);
        EXECUTE format('CREATE TRIGGER trg_gl_queue AFTER INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION gl_queue_header(%L,%L,%L,%L)',
                       r.header, r.kind, r.status_col, r.booked, r.client_col);
        EXECUTE format('DROP TRIGGER IF EXISTS trg_gl_queue ON %I', r.line);
        EXECUTE format('CREATE TRIGGER trg_gl_queue AFTER INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION gl_queue_line(%L,%L,%L,%L,%L,%L)',
                       r.line, r.kind, r.status_col, r.booked, r.client_col, r.header, r.fk);
    END LOOP;
END $$;
