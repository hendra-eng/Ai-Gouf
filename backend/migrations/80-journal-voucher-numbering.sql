-- Separate immutable voucher register: does not update historical accounting documents.
CREATE TABLE IF NOT EXISTS zafeb_journal_voucher_counters (
    company_id uuid NOT NULL, voucher_type text NOT NULL, entry_method text NOT NULL,
    fiscal_year integer NOT NULL, last_no bigint NOT NULL CHECK(last_no > 0),
    PRIMARY KEY(company_id,voucher_type,entry_method,fiscal_year)
);
CREATE SEQUENCE IF NOT EXISTS zafeb_journal_posting_seq AS bigint;
CREATE TABLE IF NOT EXISTS zafeb_journal_vouchers (
    source_kind text NOT NULL, source_id uuid NOT NULL, event text NOT NULL CHECK(event IN ('original','reversal')),
    company_id uuid, entry_method text NOT NULL CHECK(entry_method IN ('MAN','IMP','OCR','API','AUT','MIG')),
    voucher_type text, fiscal_year integer, seq_no bigint, voucher_no text,
    posting_sequence bigint UNIQUE, original_source_id uuid, original_source_kind text,
    PRIMARY KEY(source_kind,source_id,event),
    UNIQUE(company_id,voucher_no),
    UNIQUE(company_id,voucher_type,entry_method,fiscal_year,seq_no),
    CHECK ((voucher_no IS NULL AND seq_no IS NULL AND posting_sequence IS NULL) OR
           (voucher_no IS NOT NULL AND company_id IS NOT NULL AND seq_no IS NOT NULL AND posting_sequence IS NOT NULL))
);

CREATE OR REPLACE FUNCTION zafeb_voucher_protect() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Voucher register records cannot be deleted'; END IF;
    IF NEW.entry_method IS DISTINCT FROM OLD.entry_method OR NEW.source_kind IS DISTINCT FROM OLD.source_kind
       OR NEW.source_id IS DISTINCT FROM OLD.source_id OR NEW.event IS DISTINCT FROM OLD.event THEN
       RAISE EXCEPTION 'Voucher origin cannot change';
    END IF;
    IF OLD.voucher_no IS NOT NULL AND NEW IS DISTINCT FROM OLD THEN
       RAISE EXCEPTION 'Issued journal voucher cannot change';
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS zafeb_voucher_immutable ON zafeb_journal_vouchers;
CREATE TRIGGER zafeb_voucher_immutable BEFORE UPDATE OR DELETE ON zafeb_journal_vouchers
FOR EACH ROW EXECUTE FUNCTION zafeb_voucher_protect();

CREATE OR REPLACE FUNCTION zafeb_voucher_capture(k text, j jsonb, historical boolean DEFAULT false)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    sid uuid := (j->>'id')::uuid;
    cid uuid := (CASE WHEN k IN ('cash_bank','other') THEN j->>'client_id' ELSE j->>'management_client_id' END)::uuid;
    status_value text := lower(coalesce(j->>'posting_status',j->>'status',''));
    src text := lower(coalesce(j->>'source',''));
    source_type text := lower(coalesce(j->>'source_type',''));
    origin text;
    typ text;
    day_value date;
    event_name text;
    row_v zafeb_journal_vouchers%ROWTYPE;
    number_value bigint;
    year_value integer;
    original_id uuid;
    original_kind text;
BEGIN
    origin := CASE WHEN historical THEN NULL ELSE nullif(current_setting('zafeb.voucher_origin',true),'') END;
    IF origin IS NULL THEN
        origin := CASE
          WHEN k='cash_bank' AND src='bank_feed' AND EXISTS (
              SELECT 1 FROM financial_transaction_bank_cash_mutations m
              JOIN financial_transaction_bank_cash_statements st ON st.id=m.statement_id
              WHERE m.id=(j->>'mutation_id')::uuid AND m.client_id=cid AND st.client_id=cid
                AND lower(coalesce(st.extraction_method,''))='ocr') THEN 'OCR'
          WHEN src IN ('import','bank_feed') OR (k='sales' AND j->>'source_row_id' IS NOT NULL) THEN 'IMP'
          WHEN src = 'legacy' THEN 'MIG'
          WHEN k='journal_entry' AND (j->>'created_by_name'='System (Journal Automation)' OR source_type='settlement') THEN 'AUT'
          WHEN historical AND EXISTS (SELECT 1 FROM tx_import_center_targets t WHERE t.resource_id=sid
               AND t.module=CASE k WHEN 'cash_bank' THEN 'bank-cash' WHEN 'journal_entry' THEN 'journal-entry' ELSE k END AND t.client_id=cid) THEN 'IMP'
          WHEN historical AND k='sales' AND EXISTS (SELECT 1 FROM tx_sales_schedule_runs r WHERE r.invoice_id=sid) THEN 'AUT'
          WHEN historical AND k='sales' AND EXISTS (SELECT 1 FROM financial_transaction_sales_invoice_details r WHERE r.invoice_id=sid) THEN 'MAN'
          WHEN historical AND k='purchase' AND EXISTS (SELECT 1 FROM financial_transaction_purchase_source_rows r WHERE r.transaction_id=sid) THEN 'IMP'
          WHEN historical AND k='journal_entry' AND EXISTS (SELECT 1 FROM financial_transaction_journal_entry_source_rows r WHERE r.draft_id=sid) THEN 'IMP'
          WHEN historical AND k='journal_entry' AND source_type LIKE 'import%' THEN 'IMP'
          WHEN historical AND k='purchase' AND lower(coalesce(j->>'source_doc_type',''))='import' THEN 'IMP'
          WHEN historical AND k='journal_entry' AND source_type='manual' THEN 'MAN'
          WHEN historical AND k='purchase' AND lower(coalesce(j->>'source_doc_type',''))='manual' THEN 'MAN'
          WHEN src IN ('manual','ar','ap') THEN 'MAN'
          WHEN historical THEN 'MIG' ELSE 'MAN' END;
    END IF;
    IF origin NOT IN ('MAN','IMP','OCR','API','AUT','MIG') THEN RAISE EXCEPTION 'Invalid voucher origin'; END IF;
    INSERT INTO zafeb_journal_vouchers(source_kind,source_id,event,company_id,entry_method)
      VALUES(k,sid,'original',cid,origin) ON CONFLICT DO NOTHING;
    SELECT * INTO row_v FROM zafeb_journal_vouchers WHERE source_kind=k AND source_id=sid AND event='original' FOR UPDATE;
    IF row_v.company_id IS DISTINCT FROM cid THEN
        IF row_v.voucher_no IS NOT NULL THEN RAISE EXCEPTION 'Posted voucher company cannot change'; END IF;
        UPDATE zafeb_journal_vouchers SET company_id=cid WHERE source_kind=k AND source_id=sid AND event='original';
    END IF;
    IF status_value NOT IN ('posted','partial','paid','reversed') OR j->>'deleted_at' IS NOT NULL
        OR coalesce((j->>'is_opening_balance')::boolean,false) THEN RETURN; END IF;
    -- Older orphan data cannot safely be attributed to a company.
    IF cid IS NULL THEN
        IF historical THEN RETURN; END IF;
        RAISE EXCEPTION 'Company is required to issue a journal voucher';
    END IF;
    typ := CASE k
      WHEN 'sales' THEN 'SJV' WHEN 'purchase' THEN 'PJV' WHEN 'other' THEN 'OJV'
      WHEN 'cash_bank' THEN CASE WHEN lower(coalesce(j->>'category','')) IN ('transfer between accounts','internal transfer','bank transfer','transfer antar bank','transfer antar rekening') THEN 'BTV'
          WHEN lower(j->>'direction')='receipt' THEN 'CRV' ELSE 'CPV' END
      ELSE CASE WHEN j->>'reversal_of' IS NOT NULL OR (source_type='fxtransfer' AND j->>'je_number' LIKE 'RV-%') THEN 'RJV'
          WHEN source_type='fxtransfer' THEN 'BTV' WHEN source_type='other' THEN 'OJV'
          WHEN coalesce((j->>'is_adjustment')::boolean,false) THEN 'AJV' ELSE 'GJV' END END;
    day_value := coalesce((CASE k WHEN 'sales' THEN j->>'invoice_date' WHEN 'purchase' THEN j->>'purchase_date'
        WHEN 'journal_entry' THEN j->>'entry_date' WHEN 'cash_bank' THEN j->>'tx_date' ELSE j->>'journal_date' END)::date,
        (j->>'posting_date')::date);
    FOR event_name IN SELECT unnest(CASE WHEN k IN ('cash_bank','other') AND status_value='reversed' AND j->>'reversal_date' IS NOT NULL
        THEN ARRAY['original','reversal'] ELSE ARRAY['original'] END)
    LOOP
        original_id := NULL; original_kind := NULL;
        IF event_name='reversal' THEN
            typ := 'RJV'; day_value := (j->>'reversal_date')::date;
            original_id := sid; original_kind := k;
            INSERT INTO zafeb_journal_vouchers(source_kind,source_id,event,company_id,entry_method,original_source_id,original_source_kind)
                VALUES(k,sid,event_name,cid,'AUT',sid,k) ON CONFLICT DO NOTHING;
        ELSIF k='journal_entry' AND typ='RJV' THEN
            SELECT d.id INTO original_id FROM financial_transaction_journal_entry_drafts d
              WHERE d.management_client_id=cid AND d.je_number=coalesce(j->>'reversal_of',j->>'source_reference')
              AND d.id<>sid AND d.status='posted' ORDER BY d.created_at,d.id LIMIT 1;
            original_kind := CASE WHEN original_id IS NOT NULL THEN k END;
        END IF;
        SELECT * INTO row_v FROM zafeb_journal_vouchers WHERE source_kind=k AND source_id=sid AND event=event_name FOR UPDATE;
        IF row_v.voucher_no IS NOT NULL THEN CONTINUE; END IF;
        IF day_value IS NULL THEN
            IF historical THEN CONTINUE; END IF;
            RAISE EXCEPTION 'Accounting date is required to issue journal voucher';
        END IF;
        year_value := extract(year FROM day_value)::integer;
        INSERT INTO zafeb_journal_voucher_counters(company_id,voucher_type,entry_method,fiscal_year,last_no)
            VALUES(cid,typ,row_v.entry_method,year_value,1)
          ON CONFLICT(company_id,voucher_type,entry_method,fiscal_year)
          DO UPDATE SET last_no=zafeb_journal_voucher_counters.last_no+1
          RETURNING last_no INTO number_value;
        UPDATE zafeb_journal_vouchers SET voucher_type=typ,fiscal_year=year_value,seq_no=number_value,
          voucher_no=typ||'-'||row_v.entry_method||'-'||year_value||'-'||lpad(number_value::text,greatest(6,length(number_value::text)),'0'),
          posting_sequence=nextval('zafeb_journal_posting_seq'),original_source_id=original_id,original_source_kind=original_kind
          WHERE source_kind=k AND source_id=sid AND event=event_name;
    END LOOP;
END $$;

CREATE OR REPLACE FUNCTION zafeb_voucher_trigger() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM zafeb_voucher_capture(TG_ARGV[0],to_jsonb(NEW));
    RETURN NEW;
END $$;
-- Register immutable origin and allocate numbers inside the SAME posting transaction.
DO $$
DECLARE table_name text; kind text;
BEGIN
    FOR table_name,kind IN SELECT * FROM (VALUES
        ('financial_transaction_sales_invoices','sales'),
        ('financial_transaction_purchase_transactions','purchase'),
        ('financial_transaction_journal_entry_drafts','journal_entry'),
        ('financial_transaction_bank_cash_transactions','cash_bank'),
        ('asset_other_transactions','other')) AS v(tbl,k)
    LOOP
        EXECUTE format('LOCK TABLE %I IN SHARE ROW EXCLUSIVE MODE',table_name);
        EXECUTE format('DROP TRIGGER IF EXISTS zafeb_voucher_on_write ON %I',table_name);
        EXECUTE format('CREATE TRIGGER zafeb_voucher_on_write AFTER INSERT OR UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION zafeb_voucher_trigger(%L)',table_name,kind);
    END LOOP;
END $$;
-- Replay by recorded posting timestamp (creation fallback); source records stay untouched.
DO $$
DECLARE r record;
BEGIN
    FOR r IN
        SELECT k,j FROM (
          SELECT 'sales' k,to_jsonb(t) j FROM financial_transaction_sales_invoices t
          UNION ALL SELECT 'purchase',to_jsonb(t) FROM financial_transaction_purchase_transactions t
          UNION ALL SELECT 'journal_entry',to_jsonb(t) FROM financial_transaction_journal_entry_drafts t
          UNION ALL SELECT 'cash_bank',to_jsonb(t) FROM financial_transaction_bank_cash_transactions t
          UNION ALL SELECT 'other',to_jsonb(t) FROM asset_other_transactions t
        ) all_rows ORDER BY coalesce((j->>'posted_at')::timestamptz,(j->>'created_at')::timestamptz),k,j->>'id'
    LOOP
        PERFORM zafeb_voucher_capture(r.k,r.j,true);
    END LOOP;
END $$;
