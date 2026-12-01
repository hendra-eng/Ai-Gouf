-- Isi counterparty (pihak) transaksi Cash & Bank yang masih kosong, dari nama yang TERTULIS di uraian rekening koran
-- (pola: <BIC bank>/<NAMA>, mis. "CENAIDJA/ASEP SURYONO 2026..."). Tidak menebak: yang tidak berpola dibiarkan kosong.
-- Pola sama dengan backend/modules/transactions/pihak_uraian.py dan src/lib/reportsGlExtract.ts.
-- Hanya mengubah kolom counterparty (keterangan/jurnal/nominal tidak tersentuh).
--
-- Jalankan:  su - postgres -c "psql -d gouf -f /var/www/Ai-Gouf/backend/scripts/isi_counterparty_bank_cash.sql"
-- Default = PRATINJAU + ROLLBACK (tidak ada yang berubah). Untuk menerapkan, ganti baris ROLLBACK di paling bawah dengan COMMIT.

BEGIN;

\echo '--- jumlah yang akan terisi, per client'
SELECT c.client_code, count(*) AS akan_terisi
FROM financial_transaction_bank_cash_transactions t
JOIN management_clients c ON c.id = t.client_id
WHERE t.deleted_at IS NULL
  AND coalesce(btrim(t.counterparty), '') = ''
  AND t.description ~ '[A-Z]{4}ID[A-Z]{2}/[A-Z][A-Za-z .,''&-]{1,80}'
GROUP BY 1 ORDER BY 1;

UPDATE financial_transaction_bank_cash_transactions t
SET counterparty = left(btrim((regexp_match(t.description, '[A-Z]{4}ID[A-Z]{2}/([A-Z][A-Za-z .,''&-]{1,80})'))[1], ' .,&-'), 255)
WHERE t.deleted_at IS NULL
  AND coalesce(btrim(t.counterparty), '') = ''
  AND t.description ~ '[A-Z]{4}ID[A-Z]{2}/[A-Z][A-Za-z .,''&-]{1,80}'
  AND length(btrim((regexp_match(t.description, '[A-Z]{4}ID[A-Z]{2}/([A-Z][A-Za-z .,''&-]{1,80})'))[1], ' .,&-')) >= 3;

\echo '--- contoh hasil'
SELECT tx_date, left(description, 50) AS ket, counterparty
FROM financial_transaction_bank_cash_transactions
WHERE deleted_at IS NULL AND counterparty IS NOT NULL AND description ~ '[A-Z]{4}ID[A-Z]{2}/'
ORDER BY tx_date LIMIT 10;

ROLLBACK;  -- ganti dengan COMMIT; untuk menerapkan
