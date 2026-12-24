-- Mapping berversi & laporan beku saat tutup buku (Financial Statements tahap 4). Dijalankan oleh 84-mapping-versions.py. Idempoten.

CREATE OR REPLACE FUNCTION fs_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'This history is permanent and cannot be changed.' USING ERRCODE = '23514';
END $$;

-- Satu baris per penutupan: mapping efektif, saldo per akun, dan laporan lengkap persis seperti saat ditutup.
CREATE TABLE IF NOT EXISTS fs_closing_snapshots (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id        uuid NOT NULL,
    fiscal_year      integer NOT NULL,
    period_start     date NOT NULL,
    period_end       date NOT NULL,
    closing_revision integer NOT NULL DEFAULT 0,
    status           text NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded')),
    source           text NOT NULL CHECK (source IN ('closing','backfill')),
    mapping          jsonb NOT NULL,     -- {kode akun: info mapping efektif}
    accounts         jsonb NOT NULL,     -- {kode akun: [saldo akhir, mutasi tahun itu]} debit - kredit
    totals           jsonb NOT NULL,
    statements       jsonb NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    created_by       uuid,
    created_by_name  text,
    superseded_at    timestamptz,
    superseded_by_name text,
    superseded_reason  text
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_fs_closing_snapshots_active ON fs_closing_snapshots (client_id, fiscal_year) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS idx_fs_closing_snapshots_client ON fs_closing_snapshots (client_id, period_end);

-- Isi snapshot tidak bisa diubah. Satu-satunya perubahan: active -> superseded saat tahunnya dibuka kembali.
CREATE OR REPLACE FUNCTION fs_snapshot_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' OR OLD.status <> 'active' OR NEW.status <> 'superseded'
       OR (to_jsonb(OLD) - ARRAY['status','superseded_at','superseded_by_name','superseded_reason'])
          IS DISTINCT FROM (to_jsonb(NEW) - ARRAY['status','superseded_at','superseded_by_name','superseded_reason']) THEN
        RAISE EXCEPTION 'Published reports of a closed year are permanent. Reopen the year instead.' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS trg_fs_snapshot_guard ON fs_closing_snapshots;
CREATE TRIGGER trg_fs_snapshot_guard BEFORE UPDATE OR DELETE ON fs_closing_snapshots FOR EACH ROW EXECUTE FUNCTION fs_snapshot_guard();

-- Siapa mengubah mapping apa, kapan. changes = {kolom: [lama, baru]}.
CREATE TABLE IF NOT EXISTS fs_mapping_log (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id    uuid NOT NULL,
    coa_id       uuid NOT NULL,
    account_code text,
    account_name text,
    action       text NOT NULL CHECK (action IN ('save','reset','apply_defaults')),
    changes      jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    created_by   uuid,
    created_by_name text
);
CREATE INDEX IF NOT EXISTS idx_fs_mapping_log_client ON fs_mapping_log (client_id, id DESC);
DROP TRIGGER IF EXISTS trg_fs_mapping_log_append_only ON fs_mapping_log;
CREATE TRIGGER trg_fs_mapping_log_append_only BEFORE UPDATE OR DELETE ON fs_mapping_log FOR EACH ROW EXECUTE FUNCTION fs_append_only();

ALTER TABLE fs_closing_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE fs_mapping_log ENABLE ROW LEVEL SECURITY;
