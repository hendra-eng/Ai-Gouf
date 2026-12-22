"""V10 additive team work tracking. Run after migration 75."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/".env")
import db_client as db
from modules.transactions.task_models_v10 import TransactionTask,TaskEvent

def main():
    with db.engine.begin() as c:
        db.Base.metadata.create_all(c,tables=[TransactionTask.__table__,TaskEvent.__table__])
        c.exec_driver_sql("""
        CREATE OR REPLACE FUNCTION tx_v10_event_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Task events are append-only'; END $$;
        DROP TRIGGER IF EXISTS trg_tx_v10_event_guard ON tx_v10_task_events;
        CREATE TRIGGER trg_tx_v10_event_guard BEFORE UPDATE OR DELETE ON tx_v10_task_events
          FOR EACH ROW EXECUTE FUNCTION tx_v10_event_guard();
        CREATE OR REPLACE FUNCTION tx_v10_task_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Task history cannot be deleted'; END IF;
          IF (to_jsonb(OLD)-ARRAY['title','description','status','priority','due_date','assignee_id','assignee_name','checklist','updated_at','revision','submitted_by','submitted_at','submitted_fingerprint','submitted_snapshot','closed_by','closed_at','last_note']) IS DISTINCT FROM
             (to_jsonb(NEW)-ARRAY['title','description','status','priority','due_date','assignee_id','assignee_name','checklist','updated_at','revision','submitted_by','submitted_at','submitted_fingerprint','submitted_snapshot','closed_by','closed_at','last_note'])
          THEN RAISE EXCEPTION 'Task source identity is immutable'; END IF;
          IF NEW.revision<>OLD.revision+1 THEN RAISE EXCEPTION 'Task revision must increment'; END IF;
          IF NOT (
            (OLD.status='open' AND NEW.status IN ('open','in_progress','blocked','cancelled')) OR
            (OLD.status='in_progress' AND NEW.status IN ('open','in_progress','blocked','ready_for_review','cancelled')) OR
            (OLD.status='blocked' AND NEW.status IN ('open','in_progress','blocked','cancelled')) OR
            (OLD.status='ready_for_review' AND NEW.status IN ('open','in_progress','ready_for_review','completed','cancelled')) OR
            (OLD.status IN ('completed','cancelled') AND NEW.status='open')
          ) THEN RAISE EXCEPTION 'Invalid task status transition'; END IF;
          IF NEW.status IN ('in_progress','blocked','ready_for_review','completed') AND NEW.assignee_id IS NULL
          THEN RAISE EXCEPTION 'Active work requires an assignee'; END IF;
          IF NEW.status IN ('ready_for_review','completed') AND (NEW.submitted_fingerprint IS NULL OR NEW.submitted_by IS NULL)
          THEN RAISE EXCEPTION 'Review state requires submission snapshot'; END IF;
          RETURN NEW;
        END $$;
        DROP TRIGGER IF EXISTS trg_tx_v10_task_guard ON tx_v10_tasks;
        CREATE TRIGGER trg_tx_v10_task_guard BEFORE UPDATE OR DELETE ON tx_v10_tasks
          FOR EACH ROW EXECUTE FUNCTION tx_v10_task_guard();
        """)
    print("V10 transaction task hub migration applied.")
if __name__=="__main__":main()
