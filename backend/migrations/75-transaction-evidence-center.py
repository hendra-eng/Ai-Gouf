"""V9 additive evidence center, run after migration 74."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/".env")
import db_client as db
from modules.transactions.evidence_models_v9 import EvidenceRule,EvidenceFile,EvidenceEvent,EvidenceRuleEvent

def main():
    with db.engine.begin() as c:
        db.Base.metadata.create_all(c,tables=[x.__table__ for x in (EvidenceRule,EvidenceFile,EvidenceEvent,EvidenceRuleEvent)])
        c.exec_driver_sql("""
        CREATE OR REPLACE FUNCTION tx_v9_event_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'V9 audit history is append-only'; END $$;
        DROP TRIGGER IF EXISTS trg_tx_v9_event_immutable ON tx_v9_evidence_events;
        CREATE TRIGGER trg_tx_v9_event_immutable BEFORE UPDATE OR DELETE ON tx_v9_evidence_events FOR EACH ROW EXECUTE FUNCTION tx_v9_event_immutable();
        DROP TRIGGER IF EXISTS trg_tx_v9_rule_event_immutable ON tx_v9_evidence_rule_events;
        CREATE TRIGGER trg_tx_v9_rule_event_immutable BEFORE UPDATE OR DELETE ON tx_v9_evidence_rule_events FOR EACH ROW EXECUTE FUNCTION tx_v9_event_immutable();
        CREATE OR REPLACE FUNCTION tx_v9_file_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Archived evidence cannot be deleted'; END IF;
          IF (to_jsonb(OLD)-ARRAY['status','revision','updated_at','category']) IS DISTINCT FROM
             (to_jsonb(NEW)-ARRAY['status','revision','updated_at','category'])
          THEN RAISE EXCEPTION 'Evidence content and provenance are immutable'; END IF;
          IF NEW.revision<>OLD.revision+1 OR NOT (
               (OLD.category=NEW.category AND ((OLD.status='pending' AND NEW.status IN ('verified','rejected','withdrawn')) OR
                (OLD.status IN ('verified','rejected') AND NEW.status IN ('pending','withdrawn')) OR
                (OLD.status='withdrawn' AND NEW.status='pending'))) OR
               (OLD.category<>NEW.category AND OLD.status<>'withdrawn' AND NEW.status='pending'))
          THEN RAISE EXCEPTION 'Invalid evidence review transition'; END IF;
          RETURN NEW;
        END $$;
        DROP TRIGGER IF EXISTS trg_tx_v9_file_guard ON tx_v9_evidence_files;
        CREATE TRIGGER trg_tx_v9_file_guard BEFORE UPDATE OR DELETE ON tx_v9_evidence_files FOR EACH ROW EXECUTE FUNCTION tx_v9_file_guard();
        """)
    print("V9 evidence center migration applied.")
if __name__=="__main__":main()
