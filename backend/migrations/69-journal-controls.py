"""Run after existing migrations, especially 33 and 68. Idempotent, transactional."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/".env")
import db_client as db
from sqlalchemy import text

def main():
    with db.engine.begin() as conn:
        db.Base.metadata.create_all(conn,tables=[x.__table__ for x in (db.JeControlSetting,db.JeMonthLock,db.JeControlAudit,db.JeAttachment,db.JeSchedule)])
        conn.execute(text("ALTER TABLE financial_transaction_journal_entry_drafts ADD COLUMN IF NOT EXISTS auto_reverse boolean NOT NULL DEFAULT false, ADD COLUMN IF NOT EXISTS approved_by_id uuid"))
        # Extend the existing annual lock function while preserving annual behavior.
        with conn.connection.cursor() as cursor:
            cursor.execute("""
        CREATE OR REPLACE FUNCTION fn_tolak_periode_terkunci(p_client uuid,p_tanggal date,p_dokumen text) RETURNS void
        LANGUAGE plpgsql AS $$
        DECLARE v_kunci date;
        BEGIN
          IF p_client IS NULL OR p_tanggal IS NULL THEN RETURN; END IF;
          PERFORM pg_advisory_xact_lock(hashtextextended(p_client::text,0));
          SELECT max(period_end) INTO v_kunci FROM management_client_fiscal_closings WHERE client_id=p_client AND status='closed';
          IF v_kunci IS NOT NULL AND p_tanggal<=v_kunci THEN
            RAISE EXCEPTION 'PERIOD_LOCKED: % dated % falls in closed fiscal year through %',p_dokumen,p_tanggal,v_kunci USING ERRCODE='P0001';
          END IF;
          IF EXISTS (SELECT 1 FROM je_month_locks WHERE client_id=p_client AND month=date_trunc('month',p_tanggal)::date AND locked) THEN
            RAISE EXCEPTION 'PERIOD_LOCKED: % dated % falls in a locked month',p_dokumen,p_tanggal USING ERRCODE='P0001';
          END IF;
        END $$;
        CREATE OR REPLACE FUNCTION fn_kunci_periode_je() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP <> 'INSERT' THEN
            IF lower(OLD.status)='posted' AND OLD.deleted_at IS NULL THEN
              PERFORM fn_tolak_periode_terkunci(OLD.management_client_id,OLD.entry_date,'Journal '||OLD.je_number);
              PERFORM fn_tolak_periode_terkunci(OLD.management_client_id,OLD.posting_date,'Journal '||OLD.je_number);
            END IF;
          END IF;
          IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
          IF lower(NEW.status)='posted' AND NEW.deleted_at IS NULL THEN
            PERFORM fn_tolak_periode_terkunci(NEW.management_client_id,NEW.entry_date,'Journal '||NEW.je_number);
            PERFORM fn_tolak_periode_terkunci(NEW.management_client_id,NEW.posting_date,'Journal '||NEW.je_number);
          END IF;
          RETURN NEW;
        END $$;
        CREATE OR REPLACE FUNCTION fn_kunci_periode_je_line() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE r record;
        BEGIN
          FOR r IN SELECT management_client_id,entry_date,posting_date,je_number FROM financial_transaction_journal_entry_drafts
            WHERE id IN (CASE WHEN TG_OP<>'INSERT' THEN OLD.draft_id END, CASE WHEN TG_OP<>'DELETE' THEN NEW.draft_id END)
            AND lower(status)='posted' AND deleted_at IS NULL LOOP
              PERFORM fn_tolak_periode_terkunci(r.management_client_id,r.entry_date,'Journal '||r.je_number);
              PERFORM fn_tolak_periode_terkunci(r.management_client_id,r.posting_date,'Journal '||r.je_number);
          END LOOP;
          IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
        END $$;
        DROP TRIGGER IF EXISTS trg_kunci_periode_je ON financial_transaction_journal_entry_drafts;
        CREATE TRIGGER trg_kunci_periode_je BEFORE INSERT OR UPDATE OR DELETE ON financial_transaction_journal_entry_drafts FOR EACH ROW EXECUTE FUNCTION fn_kunci_periode_je();
        DROP TRIGGER IF EXISTS trg_kunci_periode_je_line ON financial_transaction_journal_entry_draft_lines;
        CREATE TRIGGER trg_kunci_periode_je_line BEFORE INSERT OR UPDATE OR DELETE ON financial_transaction_journal_entry_draft_lines FOR EACH ROW EXECUTE FUNCTION fn_kunci_periode_je_line();
        """)
    print("Journal controls migration complete.")
if __name__=="__main__": main()
