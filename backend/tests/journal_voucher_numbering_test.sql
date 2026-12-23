-- Run with psql ONLY against a disposable PostgreSQL test database.
-- All fixture tables and changes are in a private schema; ROLLBACK at end.
\set ON_ERROR_STOP on
BEGIN;
CREATE SCHEMA zafeb_voucher_test_isolated;
SET LOCAL search_path TO zafeb_voucher_test_isolated, public;
CREATE TABLE financial_transaction_sales_invoices(id uuid PRIMARY KEY,management_client_id uuid,invoice_date date,posting_status text,source_row_id uuid,is_opening_balance bool DEFAULT false,created_at timestamptz DEFAULT now(),posted_at timestamptz,deleted_at timestamptz);
CREATE TABLE financial_transaction_purchase_transactions(id uuid PRIMARY KEY,management_client_id uuid,purchase_date date,status text,source_doc_type text,created_at timestamptz DEFAULT now(),deleted_at timestamptz);
CREATE TABLE financial_transaction_journal_entry_drafts(id uuid PRIMARY KEY,management_client_id uuid,entry_date date,status text,source_type text,je_number text,created_at timestamptz DEFAULT now(),is_adjustment bool DEFAULT false,reversal_of text,deleted_at timestamptz);
CREATE TABLE financial_transaction_bank_cash_transactions(id uuid PRIMARY KEY,client_id uuid,tx_date date,status text,source text,direction text,category text,reversal_date date,mutation_id uuid,created_at timestamptz DEFAULT now(),deleted_at timestamptz);
CREATE TABLE asset_other_transactions(id uuid PRIMARY KEY,client_id uuid,journal_date date,status text,source text,reversal_date date,created_at timestamptz DEFAULT now(),deleted_at timestamptz);
CREATE TABLE tx_import_center_targets(resource_id uuid,module text,client_id uuid);
CREATE TABLE tx_sales_schedule_runs(invoice_id uuid);
CREATE TABLE financial_transaction_sales_invoice_details(invoice_id uuid);
CREATE TABLE financial_transaction_purchase_source_rows(transaction_id uuid);
CREATE TABLE financial_transaction_journal_entry_source_rows(draft_id uuid);
CREATE TABLE financial_transaction_bank_cash_mutations(id uuid,statement_id uuid,client_id uuid);
CREATE TABLE financial_transaction_bank_cash_statements(id uuid,client_id uuid,extraction_method text);
INSERT INTO financial_transaction_sales_invoices(id,management_client_id,invoice_date,posting_status,source_row_id)
VALUES('00000000-0000-0000-0000-000000000001','10000000-0000-0000-0000-000000000001','2026-01-01','Posted','20000000-0000-0000-0000-000000000001');
\ir ../migrations/80-journal-voucher-numbering.sql
INSERT INTO financial_transaction_sales_invoices(id,management_client_id,invoice_date,posting_status) VALUES
('00000000-0000-0000-0000-000000000002','10000000-0000-0000-0000-000000000001','2026-03-01','Draft'),
('00000000-0000-0000-0000-000000000003','10000000-0000-0000-0000-000000000002','2026-03-01','Posted'),
('00000000-0000-0000-0000-000000000004','10000000-0000-0000-0000-000000000001','2027-03-01','Posted');
UPDATE financial_transaction_sales_invoices SET posting_status='Approved' WHERE id='00000000-0000-0000-0000-000000000002';
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM zafeb_journal_vouchers WHERE source_id='00000000-0000-0000-0000-000000000002' AND voucher_no IS NOT NULL) THEN RAISE EXCEPTION 'Approval allocated voucher prematurely'; END IF;
END $$;
-- Change metadata after creation: method must stay MAN.
UPDATE financial_transaction_sales_invoices SET source_row_id='20000000-0000-0000-0000-000000000002',posting_status='Posted' WHERE id='00000000-0000-0000-0000-000000000002';
UPDATE financial_transaction_sales_invoices SET posting_status='Paid' WHERE id='00000000-0000-0000-0000-000000000002';
SELECT set_config('zafeb.voucher_origin','IMP',true);
INSERT INTO financial_transaction_purchase_transactions(id,management_client_id,purchase_date,status) VALUES('00000000-0000-0000-0000-000000000005','10000000-0000-0000-0000-000000000001','2026-01-01','posted');
SELECT set_config('zafeb.voucher_origin','',true);
INSERT INTO financial_transaction_journal_entry_drafts(id,management_client_id,entry_date,status,source_type,je_number,is_adjustment) VALUES
('00000000-0000-0000-0000-000000000006','10000000-0000-0000-0000-000000000001','2026-01-01','posted','Manual','JE-1',true);
INSERT INTO financial_transaction_bank_cash_transactions(id,client_id,tx_date,status,source,direction,category) VALUES
('00000000-0000-0000-0000-000000000007','10000000-0000-0000-0000-000000000001','2026-01-01','posted','manual','receipt','Transfer between accounts'),
('00000000-0000-0000-0000-000000000008','10000000-0000-0000-0000-000000000001','2026-01-01','posted','manual','payment','Vendor Payment'),
('00000000-0000-0000-0000-000000000009','10000000-0000-0000-0000-000000000001','2026-01-01','posted','manual','receipt','Customer Payment');
INSERT INTO asset_other_transactions(id,client_id,journal_date,status,source) VALUES('00000000-0000-0000-0000-000000000010','10000000-0000-0000-0000-000000000001','2026-01-01','posted','manual');
UPDATE financial_transaction_bank_cash_transactions SET status='reversed',reversal_date='2026-02-01' WHERE id='00000000-0000-0000-0000-000000000008';
-- Repeat migration must preserve all issued numbers.
\ir ../migrations/80-journal-voucher-numbering.sql
DO $$
DECLARE mismatch integer;
BEGIN
 SELECT count(*) INTO mismatch FROM (VALUES
 ('00000000-0000-0000-0000-000000000001','SJV-IMP-2026-000001','original'),
 ('00000000-0000-0000-0000-000000000002','SJV-MAN-2026-000001','original'),
 ('00000000-0000-0000-0000-000000000003','SJV-MAN-2026-000001','original'),
 ('00000000-0000-0000-0000-000000000004','SJV-MAN-2027-000001','original'),
 ('00000000-0000-0000-0000-000000000005','PJV-IMP-2026-000001','original'),
 ('00000000-0000-0000-0000-000000000006','AJV-MAN-2026-000001','original'),
 ('00000000-0000-0000-0000-000000000007','BTV-MAN-2026-000001','original'),
 ('00000000-0000-0000-0000-000000000008','CPV-MAN-2026-000001','original'),
 ('00000000-0000-0000-0000-000000000008','RJV-AUT-2026-000001','reversal'),
 ('00000000-0000-0000-0000-000000000009','CRV-MAN-2026-000001','original'),
 ('00000000-0000-0000-0000-000000000010','OJV-MAN-2026-000001','original')
 ) expected(id,no,ev) LEFT JOIN zafeb_journal_vouchers v ON v.source_id=expected.id::uuid AND v.event=expected.ev WHERE v.voucher_no IS DISTINCT FROM expected.no;
 IF mismatch<>0 THEN RAISE EXCEPTION 'Voucher mismatch: %',mismatch; END IF;
 IF NOT EXISTS(SELECT 1 FROM zafeb_journal_vouchers WHERE event='reversal' AND original_source_id=source_id) THEN RAISE EXCEPTION 'Missing reversal link'; END IF;
END $$;
ROLLBACK;
\echo 'Voucher test passed.'
