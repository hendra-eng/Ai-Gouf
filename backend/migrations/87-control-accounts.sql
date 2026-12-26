-- Akun kontrol & rincian AR / AP dari jurnal. Dijalankan oleh 87-control-accounts.py. Idempoten.
-- Tidak mengubah jurnal, saldo, atau laporan yang sudah ada.

-- Akun buku besar yang harus sama dengan halaman AR, AP, Fixed Assets, dan Inventory. Satu akun = satu peran.
CREATE TABLE IF NOT EXISTS management_control_accounts (
    client_id    uuid NOT NULL REFERENCES management_clients(id),
    account_code varchar(50) NOT NULL CHECK (btrim(account_code) <> ''),
    role         text NOT NULL CHECK (role IN ('ar','ap','fa_cost','fa_accum','inventory')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    created_by   uuid,
    PRIMARY KEY (client_id, account_code)
);
-- Ada baris = pilihan sudah disimpan orang (termasuk pilihan "tidak ada akun"). Tanpa baris = aplikasi memakai usulan.
CREATE TABLE IF NOT EXISTS management_control_account_setup (
    client_id         uuid PRIMARY KEY REFERENCES management_clients(id),
    confirmed_at      timestamptz NOT NULL DEFAULT now(),
    confirmed_by      uuid,
    confirmed_by_name text
);

-- Nama vendor / customer per baris jurnal, diisi saat upload atau input manual.
ALTER TABLE financial_transaction_journal_entry_draft_lines ADD COLUMN IF NOT EXISTS party varchar(200);

-- Keterangan tambahan untuk baris yang sudah diposting: jurnalnya sendiri tidak disentuh.
CREATE TABLE IF NOT EXISTS finance_journal_items (
    source_kind    text NOT NULL CHECK (source_kind IN ('journal_entry','cash_bank')),
    line_id        uuid NOT NULL,
    client_id      uuid NOT NULL REFERENCES management_clients(id),
    party          varchar(200),
    due_date       date,
    match_line_id  uuid,                              -- pembayaran ini untuk tagihan (baris) yang mana
    no_auto_match  boolean NOT NULL DEFAULT false,    -- jangan dipasangkan otomatis
    edited_at      timestamptz NOT NULL DEFAULT now(),
    edited_by      uuid,
    edited_by_name text,
    PRIMARY KEY (source_kind, line_id)
);
CREATE INDEX IF NOT EXISTS idx_finance_journal_items_client ON finance_journal_items (client_id);

-- Nama yang ejaannya berbeda untuk pihak yang sama.
CREATE TABLE IF NOT EXISTS finance_party_aliases (
    client_id  uuid NOT NULL REFERENCES management_clients(id),
    side       text NOT NULL CHECK (side IN ('ar','ap')),
    alias      varchar(255) NOT NULL,
    party      varchar(255) NOT NULL CHECK (party <> alias),
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid,
    created_by_name text,
    PRIMARY KEY (client_id, side, alias)
);
-- Usulan gabung yang ditolak, supaya tidak ditanyakan lagi.
CREATE TABLE IF NOT EXISTS finance_party_not_same (
    client_id uuid NOT NULL REFERENCES management_clients(id),
    side      text NOT NULL CHECK (side IN ('ar','ap')),
    name_a    varchar(255) NOT NULL,
    name_b    varchar(255) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid,
    PRIMARY KEY (client_id, side, name_a, name_b),
    CHECK (name_a < name_b)
);

ALTER TABLE management_control_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE management_control_account_setup ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_journal_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_party_aliases ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_party_not_same ENABLE ROW LEVEL SECURITY;
