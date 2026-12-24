"""V5 additive audit/guard migration; run after 70. No historic row rewrite."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/".env")
import db_client as db
from modules.transactions.integrity_models import CorrectionRequest

# Exact fields used by booked GL and source identity. Settlement cache fields and notes remain editable.
HEADERS=[
 ("financial_transaction_sales_invoices","posting_status","posted,partial,paid","posted,partial,paid","opening","management_client_id,client_id,invoice_no,invoice_date,customer_name,dpp,ppn,pph,gross_amount,currency,exchange_rate,foreign_amount,cabang,project_name,deleted_at,is_opening_balance"),
 ("financial_transaction_purchase_transactions","status","posted","posted","opening","management_client_id,client_id,purchase_no,purchase_date,invoice_date,invoice_number,vendor_name,subtotal,discount,tax_amount,total,accounts_payable,currency,exchange_rate,foreign_amount,ap_account_code,ap_account_name,tax_account_code,tax_account_name,branch,department,project,cost_center,deleted_at,is_opening_balance"),
 ("financial_transaction_journal_entry_drafts","status","posted","posted","none","management_client_id,client_id,je_number,entry_date,posting_date,source_type,source_reference,total_debit,total_credit,currency,is_adjustment,adjustment_category,reversal_of,auto_reverse,deleted_at"),
 ("financial_transaction_bank_cash_transactions","status","posted,reversed","posted,reversed","none","client_id,tx_number,tx_date,bank_coa_id,bank_account_code,bank_account_name,amount,direction,currency,fx_amount,fx_rate,branch,department,project,cost_center,deleted_at"),
 ("asset_other_transactions","status","posted,reversed","posted,reversed","none","client_id,journal_no,journal_date,currency,exchange_rate,total_debit,total_credit,cost_center,branch,project,department,deleted_at"),
]
CHILDREN=[
 ("financial_transaction_sales_account_mappings","invoice_id","financial_transaction_sales_invoices","management_client_id","posting_status","posted,partial,paid","opening","sales"),
 ("financial_transaction_sales_invoice_lines","invoice_id","financial_transaction_sales_invoices","management_client_id","posting_status","posted,partial,paid","opening","sales"),
 ("financial_transaction_sales_invoice_details","invoice_id","financial_transaction_sales_invoices","management_client_id","posting_status","posted,partial,paid","opening","sales"),
 ("financial_transaction_purchase_transaction_lines","transaction_id","financial_transaction_purchase_transactions","management_client_id","status","posted","opening","purchase"),
 ("financial_transaction_journal_entry_draft_lines","draft_id","financial_transaction_journal_entry_drafts","management_client_id","status","posted","none","journal-entry"),
 ("financial_transaction_bank_cash_transaction_lines","transaction_id","financial_transaction_bank_cash_transactions","client_id","status","posted,reversed","none","bank-cash"),
 ("asset_other_transaction_lines","journal_id","asset_other_transactions","client_id","status","posted,reversed","none","other"),
]

SQL="""
CREATE OR REPLACE FUNCTION tx_v5_system_exempt(row_v jsonb, mode text) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
 SELECT CASE WHEN mode='opening' THEN COALESCE((row_v->>'is_opening_balance')::boolean,false)
 WHEN mode='system' THEN COALESCE(row_v->>'source_type','') IN ('Opening Balance','Year-End Closing') ELSE false END
$$;
CREATE OR REPLACE FUNCTION tx_v5_guard_header() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE a jsonb; b jsonb; k text; st text; posting jsonb;
BEGIN
 IF TG_OP<>'INSERT' THEN a=to_jsonb(OLD); END IF;
 IF TG_OP<>'DELETE' THEN
   b=to_jsonb(NEW);
   -- Mark only a new posting in this SQL transaction, including nested savepoints.
   -- This permits atomic header/line generation, not edits to previously committed postings.
   IF lower(b->>TG_ARGV[0])=ANY(string_to_array(TG_ARGV[1],',')) AND
      NOT COALESCE(lower(a->>TG_ARGV[0])=ANY(string_to_array(TG_ARGV[1],',')),false) THEN
     posting=COALESCE(NULLIF(current_setting('gouf_v5.posting',true),''),'{}')::jsonb;
     PERFORM set_config('gouf_v5.posting',(posting || jsonb_build_object(TG_TABLE_NAME||':'||(b->>'id'),true))::text,true);
   END IF;
 END IF;
 IF lower(a->>TG_ARGV[0])=ANY(string_to_array(TG_ARGV[1],',')) AND NOT tx_v5_system_exempt(a,TG_ARGV[3]) THEN
   IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Posted transaction cannot be deleted. Use the correction or reversal workflow.' USING ERRCODE='23514'; END IF;
   b=to_jsonb(NEW); st=lower(b->>TG_ARGV[0]);
   IF NOT COALESCE(st=ANY(string_to_array(TG_ARGV[2],',')),false) THEN RAISE EXCEPTION 'Posted transaction cannot be reopened.' USING ERRCODE='23514'; END IF;
   FOREACH k IN ARRAY string_to_array(TG_ARGV[4],',') LOOP
     IF a->k IS DISTINCT FROM b->k THEN RAISE EXCEPTION 'Posted accounting field % cannot be changed.',k USING ERRCODE='23514'; END IF;
   END LOOP;
   IF lower(a->>TG_ARGV[0])='reversed' AND (a->'reversal_date' IS DISTINCT FROM b->'reversal_date' OR st<>'reversed') THEN
     RAISE EXCEPTION 'Posted reversal cannot be changed.' USING ERRCODE='23514';
   END IF;
   IF lower(a->>TG_ARGV[0])='posted' AND st='reversed' AND (b->>'reversal_date' IS NULL OR length(trim(COALESCE(b->>'reversal_reason','')))<3) THEN
     RAISE EXCEPTION 'A reversal date and reason are required.' USING ERRCODE='23514';
   END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;
CREATE OR REPLACE FUNCTION tx_v5_guard_child() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE a jsonb; b jsonb; pid uuid; par jsonb; born boolean;
BEGIN
 IF TG_OP<>'INSERT' THEN a=to_jsonb(OLD); END IF;
 IF TG_OP<>'DELETE' THEN b=to_jsonb(NEW); END IF;
 FOR pid IN SELECT DISTINCT v FROM unnest(ARRAY[(a->>TG_ARGV[0])::uuid,(b->>TG_ARGV[0])::uuid]) v WHERE v IS NOT NULL LOOP
   -- Lock source to serialize edits with posting. A newly created posted journal can insert its lines atomically.
   EXECUTE format('SELECT to_jsonb(p) FROM %I p WHERE id=$1 FOR UPDATE',TG_ARGV[1]) INTO par USING pid;
   born=COALESCE(NULLIF(current_setting('gouf_v5.posting',true),''),'{}')::jsonb ? (TG_ARGV[1]||':'||pid::text);
   IF par IS NOT NULL AND lower(par->>TG_ARGV[3])=ANY(string_to_array(TG_ARGV[4],',')) AND NOT tx_v5_system_exempt(par,TG_ARGV[5]) AND NOT born THEN
     RAISE EXCEPTION 'Posted journal lines and account mappings cannot be edited. Use correction workflow.' USING ERRCODE='23514';
   END IF;
 END LOOP;
 IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;
CREATE OR REPLACE FUNCTION tx_v5_audit_child() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE a jsonb; b jsonb; row_v jsonb; par jsonb; pid uuid; cid uuid; actor uuid;
BEGIN
 IF TG_OP<>'INSERT' THEN a=to_jsonb(OLD); END IF;
 IF TG_OP<>'DELETE' THEN b=to_jsonb(NEW); END IF;
 row_v=COALESCE(b,a); pid=(row_v->>TG_ARGV[0])::uuid;
 EXECUTE format('SELECT to_jsonb(p) FROM %I p WHERE id=$1',TG_ARGV[1]) INTO par USING pid;
 cid=(par->>TG_ARGV[2])::uuid;
 IF cid IS NOT NULL AND a IS DISTINCT FROM b THEN
   actor=CASE WHEN TG_OP='INSERT' THEN (b->>'created_by')::uuid
      WHEN TG_OP='UPDATE' AND a->>'deleted_at' IS DISTINCT FROM b->>'deleted_at' THEN (b->>'deleted_by')::uuid
      WHEN TG_OP='UPDATE' AND a->>'edited_at' IS DISTINCT FROM b->>'edited_at' THEN (b->>'edited_by')::uuid ELSE NULL END;
   INSERT INTO tx_workspace_audit(client_id,module,resource_id,event,"before","after",actor_id)
   VALUES(cid,TG_ARGV[6],pid,'LINE_'||TG_OP,a,b,actor);
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;
CREATE OR REPLACE FUNCTION tx_v5_audit_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Transaction audit history is append-only.' USING ERRCODE='23514'; END $$;
DROP TRIGGER IF EXISTS trg_tx_v5_audit_append_only ON tx_workspace_audit;
CREATE TRIGGER trg_tx_v5_audit_append_only BEFORE UPDATE OR DELETE ON tx_workspace_audit FOR EACH ROW EXECUTE FUNCTION tx_v5_audit_append_only();
"""
def main():
    with db.engine.begin() as conn:
        db.Base.metadata.create_all(conn,tables=[CorrectionRequest.__table__])
        with conn.connection.cursor() as c:
            c.execute(SQL)
            for table,*args in HEADERS:
                values=",".join("'"+v+"'" for v in args)
                c.execute(f"DROP TRIGGER IF EXISTS trg_tx_v5_guard ON {table}")
                c.execute(f"CREATE TRIGGER trg_tx_v5_guard BEFORE INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION tx_v5_guard_header({values})")
            for table,*args in CHILDREN:
                values=",".join("'"+v+"'" for v in args)
                c.execute(f"DROP TRIGGER IF EXISTS trg_tx_v5_guard ON {table}")
                c.execute(f"CREATE TRIGGER trg_tx_v5_guard BEFORE INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION tx_v5_guard_child({values})")
                c.execute(f"DROP TRIGGER IF EXISTS trg_tx_v5_audit ON {table}")
                c.execute(f"CREATE TRIGGER trg_tx_v5_audit AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION tx_v5_audit_child({values})")
    print("V5 integrity migration applied.")
if __name__=="__main__":main()
