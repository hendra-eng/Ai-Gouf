"""Add V4 tables and forward-only audit/verified link guards. Apply after migration 69."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/".env")
import db_client as db
from modules.transactions.advanced_models import TABLES

AUDIT_SPECS = [
 ("financial_transaction_sales_invoices","sales","management_client_id","invoice_no,invoice_date,customer_name,dpp,ppn,pph,gross_amount,paid_amount,posting_status,reconcile_status,deleted_at"),
 ("financial_transaction_purchase_transactions","purchase","management_client_id","purchase_no,purchase_date,vendor_name,total,tax_amount,accounts_payable,status,payment_status,deleted_at"),
 ("financial_transaction_bank_cash_transactions","bank-cash","client_id","tx_number,tx_date,bank_coa_id,amount,direction,status,mutation_id,reversal_date,deleted_at"),
 ("financial_transaction_journal_entry_drafts","journal-entry","management_client_id","je_number,entry_date,posting_date,description,source_reference,total_debit,total_credit,status,approved_by_id,deleted_at"),
 ("asset_other_transactions","other","client_id","journal_no,journal_date,description,total_debit,total_credit,status,reversal_date,deleted_at"),
 ("financial_transaction_bank_cash_mutations","bank-feed","client_id","mutation_date,bank_coa_id,debit,credit,status,transaction_id,ignore_reason,deleted_at"),
]
def main():
    with db.engine.begin() as conn:
        db.Base.metadata.create_all(conn,tables=[x.__table__ for x in TABLES])
        with conn.connection.cursor() as c:
            c.execute("""
CREATE OR REPLACE FUNCTION tx_v4_audit_header() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE a jsonb; b jsonb; old_v jsonb; new_v jsonb; row_v jsonb; cid uuid; actor uuid;
BEGIN
 IF TG_OP <> 'INSERT' THEN a=to_jsonb(OLD); END IF;
 IF TG_OP <> 'DELETE' THEN b=to_jsonb(NEW); END IF;
 row_v=COALESCE(b,a);
 cid=(row_v->>TG_ARGV[1])::uuid;
 IF cid IS NULL THEN IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF; END IF;
 IF a IS NOT NULL THEN SELECT jsonb_object_agg(k,a->k) INTO old_v FROM unnest(string_to_array(TG_ARGV[2],',')) k; END IF;
 IF b IS NOT NULL THEN SELECT jsonb_object_agg(k,b->k) INTO new_v FROM unnest(string_to_array(TG_ARGV[2],',')) k; END IF;
 IF old_v IS DISTINCT FROM new_v THEN
    actor=CASE WHEN TG_OP='INSERT' THEN (row_v->>'created_by')::uuid
          WHEN TG_OP='UPDATE' AND a->>'edited_at' IS DISTINCT FROM b->>'edited_at' THEN (row_v->>'edited_by')::uuid
          ELSE NULL END;
    INSERT INTO tx_workspace_audit(client_id,module,resource_id,event,"before","after",actor_id)
      VALUES(cid,TG_ARGV[0],(row_v->>'id')::uuid,TG_OP,old_v,new_v,actor);
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;
""")
            for table,module,company,keys in AUDIT_SPECS:
                c.execute(f"DROP TRIGGER IF EXISTS trg_tx_v4_audit ON {table}")
                c.execute(f"CREATE TRIGGER trg_tx_v4_audit AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION tx_v4_audit_header('{module}','{company}','{keys}')")
            # Existing posted links must be explicitly released before deleting/reclassifying their bank movement.
            c.execute("""
CREATE OR REPLACE FUNCTION tx_v4_guard_bank_link() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM tx_workspace_links WHERE kind='bank_reconciliation' AND removed_at IS NULL AND left_id=OLD.id) THEN
    IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Release the cross-module bank link in Transaction Workbench first'; END IF;
    IF NEW.status <> 'ignored' OR NEW.transaction_id IS NOT NULL OR NEW.deleted_at IS NOT NULL OR
       (NEW.mutation_date,NEW.bank_coa_id,NEW.debit,NEW.credit,NEW.client_id,NEW.ignore_reason) IS DISTINCT FROM
       (OLD.mutation_date,OLD.bank_coa_id,OLD.debit,OLD.credit,OLD.client_id,OLD.ignore_reason) AND OLD.status='ignored'
    THEN RAISE EXCEPTION 'Release the cross-module bank link in Transaction Workbench first'; END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;
DROP TRIGGER IF EXISTS trg_tx_v4_guard_bank_link ON financial_transaction_bank_cash_mutations;
CREATE TRIGGER trg_tx_v4_guard_bank_link BEFORE UPDATE OR DELETE ON financial_transaction_bank_cash_mutations FOR EACH ROW EXECUTE FUNCTION tx_v4_guard_bank_link();

CREATE OR REPLACE FUNCTION tx_v4_guard_linked_source() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM tx_workspace_links WHERE kind='bank_reconciliation' AND removed_at IS NULL AND right_module=TG_ARGV[0] AND right_id=OLD.id) THEN
   IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Release the cross-module bank link before changing this journal'; END IF;
   IF to_jsonb(NEW) IS DISTINCT FROM to_jsonb(OLD) THEN RAISE EXCEPTION 'Release the cross-module bank link before changing this journal'; END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;
DROP TRIGGER IF EXISTS trg_tx_v4_guard_linked_source ON financial_transaction_journal_entry_drafts;
CREATE TRIGGER trg_tx_v4_guard_linked_source BEFORE UPDATE OR DELETE ON financial_transaction_journal_entry_drafts FOR EACH ROW EXECUTE FUNCTION tx_v4_guard_linked_source('journal-entry');
DROP TRIGGER IF EXISTS trg_tx_v4_guard_linked_source ON asset_other_transactions;
CREATE TRIGGER trg_tx_v4_guard_linked_source BEFORE UPDATE OR DELETE ON asset_other_transactions FOR EACH ROW EXECUTE FUNCTION tx_v4_guard_linked_source('other');

CREATE OR REPLACE FUNCTION tx_v4_guard_linked_lines() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE old_id uuid; new_id uuid; r jsonb;
BEGIN
 IF TG_OP<>'INSERT' THEN r=to_jsonb(OLD); old_id=(r->>TG_ARGV[1])::uuid; END IF;
 IF TG_OP<>'DELETE' THEN r=to_jsonb(NEW); new_id=(r->>TG_ARGV[1])::uuid; END IF;
 IF EXISTS(SELECT 1 FROM tx_workspace_links WHERE kind='bank_reconciliation' AND removed_at IS NULL AND right_module=TG_ARGV[0] AND right_id IN(old_id,new_id)) THEN
   RAISE EXCEPTION 'Release the cross-module bank link before changing journal lines';
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;
DROP TRIGGER IF EXISTS trg_tx_v4_guard_linked_lines ON financial_transaction_journal_entry_draft_lines;
CREATE TRIGGER trg_tx_v4_guard_linked_lines BEFORE INSERT OR UPDATE OR DELETE ON financial_transaction_journal_entry_draft_lines FOR EACH ROW EXECUTE FUNCTION tx_v4_guard_linked_lines('journal-entry','draft_id');
DROP TRIGGER IF EXISTS trg_tx_v4_guard_linked_lines ON asset_other_transaction_lines;
CREATE TRIGGER trg_tx_v4_guard_linked_lines BEFORE INSERT OR UPDATE OR DELETE ON asset_other_transaction_lines FOR EACH ROW EXECUTE FUNCTION tx_v4_guard_linked_lines('other','journal_id');
""")
    print("Transaction workspace migration complete.")
if __name__=="__main__": main()
