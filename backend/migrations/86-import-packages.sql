-- Import Center: satu file untuk semua modul transaksi. Hanya menambah 1 tabel dan 1 kolom; data lama tidak disentuh.
CREATE TABLE IF NOT EXISTS tx_import_center_packages (
    id              uuid PRIMARY KEY,
    client_id       uuid NOT NULL REFERENCES management_clients(id),
    filename        varchar(255) NOT NULL,
    file_sha256     varchar(64) NOT NULL,
    source_file     bytea NOT NULL,
    options         jsonb NOT NULL,
    skipped         jsonb NOT NULL,
    summary         jsonb NOT NULL,
    status          varchar(20) NOT NULL DEFAULT 'staged',
    revision        integer NOT NULL DEFAULT 1,
    created_by      uuid NOT NULL,
    created_by_name varchar(255),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    committed_by    uuid,
    committed_at    timestamptz,
    cancel_reason   text,
    cancelled_by    uuid
);
CREATE INDEX IF NOT EXISTS idx_tx_import_package_company_time ON tx_import_center_packages (client_id, created_at);
ALTER TABLE tx_import_center_batches ADD COLUMN IF NOT EXISTS package_id uuid REFERENCES tx_import_center_packages(id);
CREATE INDEX IF NOT EXISTS idx_tx_import_batch_package ON tx_import_center_batches (package_id) WHERE package_id IS NOT NULL;

-- Bukti asal data tidak boleh diubah setelah tersimpan (aturan yang sama dengan tabel batch).
CREATE OR REPLACE FUNCTION tx_import_guard_package() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Import file provenance cannot be deleted'; END IF;
    IF OLD.status <> 'staged' THEN RAISE EXCEPTION 'Completed import file is immutable'; END IF;
    IF (OLD.client_id, OLD.filename, OLD.file_sha256, OLD.options, OLD.skipped, OLD.created_by, OLD.created_at)
       IS DISTINCT FROM (NEW.client_id, NEW.filename, NEW.file_sha256, NEW.options, NEW.skipped, NEW.created_by, NEW.created_at)
       OR OLD.source_file IS DISTINCT FROM NEW.source_file
    THEN RAISE EXCEPTION 'Import source is immutable'; END IF;
    IF NEW.status NOT IN ('staged', 'committed', 'cancelled') THEN RAISE EXCEPTION 'Invalid import status'; END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS trg_tx_import_guard_package ON tx_import_center_packages;
CREATE TRIGGER trg_tx_import_guard_package BEFORE UPDATE OR DELETE ON tx_import_center_packages
    FOR EACH ROW EXECUTE FUNCTION tx_import_guard_package();
