"""V6 additive register and source protections; run after migration 71."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/".env")
import db_client as db
from modules.transactions.settlement_models import SettlementEvent
from modules.transactions.integrity_models import CorrectionRequest  # register FK metadata

def main():
    with db.engine.begin() as c:
        db.Base.metadata.create_all(c,tables=[SettlementEvent.__table__])
        c.exec_driver_sql("""
        CREATE OR REPLACE FUNCTION tx_v6_guard_event() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status IN ('posted','reversed') THEN
            IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Posted settlement cannot be deleted'; END IF;
            IF OLD.status='posted' AND NEW.status='reversed' AND NEW.reversal_date>=OLD.event_date
              AND (to_jsonb(NEW)-ARRAY['status','reversal_date','reversal_reason','reversed_at','reversed_by','reversal_journal_id']) =
                  (to_jsonb(OLD)-ARRAY['status','reversal_date','reversal_reason','reversed_at','reversed_by','reversal_journal_id'])
            THEN RETURN NEW; END IF;
            RAISE EXCEPTION 'Posted settlement is immutable; use V6 reversal';
          END IF;
          IF TG_OP='DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END $$;
        DROP TRIGGER IF EXISTS trg_tx_v6_event ON tx_settlement_events;
        CREATE TRIGGER trg_tx_v6_event BEFORE UPDATE OR DELETE ON tx_settlement_events FOR EACH ROW EXECUTE FUNCTION tx_v6_guard_event();
        CREATE OR REPLACE FUNCTION tx_v6_guard_funding() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status='posted' THEN
            IF TG_OP='DELETE' THEN
              IF EXISTS(SELECT 1 FROM tx_settlement_events e JOIN financial_transaction_bank_cash_transaction_lines l ON l.id=e.source_line_id WHERE l.transaction_id=OLD.id AND e.status IN ('posted','reversed'))
              THEN RAISE EXCEPTION 'PERIOD_LOCKED: funding has settlement history'; END IF;
            ELSIF NEW.status<>'posted' OR NEW.deleted_at IS NOT NULL THEN
              IF EXISTS(SELECT 1 FROM tx_settlement_events e JOIN financial_transaction_bank_cash_transaction_lines l ON l.id=e.source_line_id WHERE l.transaction_id=OLD.id AND (e.status='posted' OR (e.status='reversed' AND (NEW.reversal_date IS NULL OR NEW.reversal_date<e.reversal_date))))
              THEN RAISE EXCEPTION 'PERIOD_LOCKED: reverse linked V6 settlements first, using chronological dates'; END IF;
            END IF;
          END IF;
          IF TG_OP='DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END $$;
        DROP TRIGGER IF EXISTS trg_tx_v6_funding ON financial_transaction_bank_cash_transactions;
        CREATE TRIGGER trg_tx_v6_funding BEFORE UPDATE OR DELETE ON financial_transaction_bank_cash_transactions FOR EACH ROW EXECUTE FUNCTION tx_v6_guard_funding();
        """)
    print("V6 advanced settlement migration applied.")
if __name__=="__main__":main()
