-- Saldo bulanan per akun (Financial Statements tahap 5). Dijalankan oleh 85-monthly-balances.py. Idempoten.
-- gl_monthly_balances selalu = SUM(gl_entries) per bulan, akun, dan dimensi. Diperbarui trigger dalam transaksi posting
-- yang sama, jadi tidak ada jeda dan tidak ada proses terpisah yang bisa tertinggal.

CREATE TABLE IF NOT EXISTS gl_monthly_balances (
    client_id    uuid NOT NULL,
    month        date NOT NULL CHECK (EXTRACT(day FROM month) = 1),
    account_code text NOT NULL,
    is_closing   boolean NOT NULL,
    cost_center  text NOT NULL,      -- '' = tanpa dimensi
    branch       text NOT NULL,
    project      text NOT NULL,
    department   text NOT NULL,
    debit        numeric(24,2) NOT NULL,
    credit       numeric(24,2) NOT NULL,
    entries      bigint NOT NULL,    -- baris berlaku: post dikurangi yang dibatalkan
    PRIMARY KEY (client_id, month, account_code, is_closing, cost_center, branch, project, department)
);
ALTER TABLE gl_monthly_balances ENABLE ROW LEVEL SECURITY;

-- Baris 'cancel' menyimpan sisi yang ditukar. Supaya debit & kredit bulanan tetap nilai BERLAKU (bukan kotor), pembatalan
-- mengurangi sisi asalnya; selisih debit - kredit sama saja dengan menjumlah semua baris.
CREATE OR REPLACE FUNCTION gl_monthly_apply() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO gl_monthly_balances AS m (client_id, month, account_code, is_closing, cost_center, branch, project, department, debit, credit, entries)
    SELECT client_id, date_trunc('month', entry_date)::date, account_code, is_closing,
           COALESCE(cost_center, ''), COALESCE(branch, ''), COALESCE(project, ''), COALESCE(department, ''),
           SUM(CASE WHEN entry_type = 'post' THEN debit ELSE -credit END), SUM(CASE WHEN entry_type = 'post' THEN credit ELSE -debit END),
           SUM(CASE WHEN entry_type = 'post' THEN 1 ELSE -1 END)
      FROM baru GROUP BY 1, 2, 3, 4, 5, 6, 7, 8 ORDER BY 1, 2, 3, 4, 5, 6, 7, 8
    ON CONFLICT (client_id, month, account_code, is_closing, cost_center, branch, project, department)
    DO UPDATE SET debit = m.debit + EXCLUDED.debit, credit = m.credit + EXCLUDED.credit, entries = m.entries + EXCLUDED.entries;
    RETURN NULL;
END $$;

-- Hitung ulang seluruh saldo bulanan 1 klien dari gl_entries.
CREATE OR REPLACE FUNCTION gl_monthly_rebuild(k uuid) RETURNS void LANGUAGE sql AS $$
    DELETE FROM gl_monthly_balances WHERE client_id = k;
    INSERT INTO gl_monthly_balances (client_id, month, account_code, is_closing, cost_center, branch, project, department, debit, credit, entries)
    SELECT client_id, date_trunc('month', entry_date)::date, account_code, is_closing,
           COALESCE(cost_center, ''), COALESCE(branch, ''), COALESCE(project, ''), COALESCE(department, ''),
           SUM(CASE WHEN entry_type = 'post' THEN debit ELSE -credit END), SUM(CASE WHEN entry_type = 'post' THEN credit ELSE -debit END),
           SUM(CASE WHEN entry_type = 'post' THEN 1 ELSE -1 END)
      FROM gl_entries WHERE client_id = k GROUP BY 1, 2, 3, 4, 5, 6, 7, 8;
$$;

-- Pemasangan trigger & pengisian awal harus 1 kesatuan: penulisan ke gl_entries ditahan sampai transaksi ini selesai.
LOCK TABLE gl_entries IN SHARE ROW EXCLUSIVE MODE;
DROP TRIGGER IF EXISTS trg_gl_monthly ON gl_entries;
CREATE TRIGGER trg_gl_monthly AFTER INSERT ON gl_entries REFERENCING NEW TABLE AS baru FOR EACH STATEMENT EXECUTE FUNCTION gl_monthly_apply();
SELECT gl_monthly_rebuild(client_id) FROM (SELECT DISTINCT client_id FROM gl_entries) k;
DELETE FROM gl_monthly_balances m WHERE NOT EXISTS (SELECT 1 FROM gl_entries e WHERE e.client_id = m.client_id);
-- Membaca jurnal 1 bulan / jurnal yang menyentuh kas.
CREATE INDEX IF NOT EXISTS idx_gl_entries_journal ON gl_entries (client_id, journal_key);
