-- Invoice / bill yang belum lunas per saldo awal, diunggah di halaman AR / AP. Dijalankan oleh 91-opening-items.py. Idempoten.
-- Nilainya sudah ada di jurnal Opening Balance: tabel ini hanya rinciannya. Jurnal, saldo, dan laporan tidak berubah.

CREATE TABLE IF NOT EXISTS finance_opening_items (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id       uuid NOT NULL REFERENCES management_clients(id),
    side            text NOT NULL CHECK (side IN ('ar','ap')),
    party           varchar(200) NOT NULL DEFAULT '',
    document_no     varchar(100) NOT NULL CHECK (btrim(document_no) <> ''),
    document_date   date NOT NULL,
    due_date        date,
    amount          numeric(24,2) NOT NULL CHECK (amount <> 0),   -- sisa per saldo awal; negatif = uang muka / kelebihan bayar
    account_code    varchar(50) NOT NULL,
    notes           text,
    import_id       uuid NOT NULL,
    import_name     varchar(255) NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    created_by      uuid,
    created_by_name text,
    edited_at       timestamptz,
    edited_by       uuid,
    deleted_at      timestamptz,
    deleted_by      uuid
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_finance_opening_items ON finance_opening_items (client_id, side, upper(party), upper(document_no), document_date) WHERE deleted_at IS NULL;
ALTER TABLE finance_opening_items ENABLE ROW LEVEL SECURITY;

-- Nama, jatuh tempo, dan pasangan pilihan orang juga berlaku untuk tagihan saldo awal.
ALTER TABLE finance_journal_items DROP CONSTRAINT IF EXISTS finance_journal_items_source_kind_check;
ALTER TABLE finance_journal_items ADD CONSTRAINT finance_journal_items_source_kind_check CHECK (source_kind IN ('journal_entry','cash_bank','opening'));
