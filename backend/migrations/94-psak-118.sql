-- Pengaturan PSAK 118 per klien. Dijalankan oleh 94-psak-118.py. Idempoten. Tidak menyentuh jurnal, saldo, atau laporan lain.

CREATE TABLE IF NOT EXISTS fs_psak118_settings (
    client_id       uuid PRIMARY KEY REFERENCES management_clients(id),
    profile         jsonb NOT NULL DEFAULT '{}'::jsonb,   -- jawaban aktivitas bisnis utama & standar akuntansi
    measures        jsonb NOT NULL DEFAULT '[]'::jsonb,   -- ukuran kinerja tetapan manajemen (UKTM)
    updated_at      timestamptz NOT NULL DEFAULT now(),
    updated_by      uuid,
    updated_by_name text
);

CREATE TABLE IF NOT EXISTS fs_psak118_accounts (
    client_id       uuid NOT NULL REFERENCES management_clients(id),
    account_code    text NOT NULL,
    category        varchar(20) CHECK (category IN ('operating', 'investing', 'financing', 'income_tax', 'discontinued')),
    nature          varchar(20) CHECK (nature IN ('depreciation', 'amortisation', 'employee', 'impairment', 'inventory', 'none')),
    report_name     text,                                 -- nama baris di laporan; NULL = nama bawaan
    source          varchar(10) NOT NULL DEFAULT 'user' CHECK (source IN ('user', 'ai')),
    reason          text,
    updated_at      timestamptz NOT NULL DEFAULT now(),
    updated_by      uuid,
    updated_by_name text,
    PRIMARY KEY (client_id, account_code),
    CHECK (category IS NOT NULL OR nature IS NOT NULL OR report_name IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS fs_psak118_log (
    id              bigserial PRIMARY KEY,
    client_id       uuid NOT NULL REFERENCES management_clients(id),
    what            varchar(20) NOT NULL,                 -- account | settings
    account_code    text,
    before          jsonb,
    after           jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    created_by      uuid,
    created_by_name text
);
CREATE INDEX IF NOT EXISTS ix_fs_psak118_log ON fs_psak118_log (client_id, id DESC);

-- Untuk server yang sudah menjalankan versi pertama file ini (belum punya nama baris laporan).
ALTER TABLE fs_psak118_accounts ADD COLUMN IF NOT EXISTS report_name text;
ALTER TABLE fs_psak118_accounts DROP CONSTRAINT IF EXISTS fs_psak118_accounts_check;
ALTER TABLE fs_psak118_accounts ADD CONSTRAINT fs_psak118_accounts_check CHECK (category IS NOT NULL OR nature IS NOT NULL OR report_name IS NOT NULL);
