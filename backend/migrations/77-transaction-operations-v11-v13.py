"""Install V11–V13 together after V10 migration 76."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/".env")
import db_client as db
from modules.transactions.operations_models_v11_13 import TABLES

def main():
    with db.engine.begin() as c:
        db.Base.metadata.create_all(c,tables=[t.__table__ for t in TABLES])
        c.exec_driver_sql("""
        CREATE OR REPLACE FUNCTION tx_ops_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Operations review history is append-only'; END $$;
        CREATE OR REPLACE FUNCTION tx_v13_pair_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Pair history cannot be deleted'; END IF;
          IF (to_jsonb(OLD)-ARRAY['status','revision','updated_at','reviewed_by','reviewed_by_name']) IS DISTINCT FROM
            (to_jsonb(NEW)-ARRAY['status','revision','updated_at','reviewed_by','reviewed_by_name'])
          THEN RAISE EXCEPTION 'Pair identity and snapshot are immutable'; END IF;
          IF NEW.revision<>OLD.revision+1 OR NOT (
            (OLD.status='proposed' AND NEW.status IN ('confirmed','rejected','cancelled')) OR
            (OLD.status='confirmed' AND NEW.status='cancelled'))
          THEN RAISE EXCEPTION 'Invalid pair transition'; END IF;
          IF NEW.status='confirmed' AND (NEW.reviewed_by IS NULL OR NEW.reviewed_by=OLD.created_by)
          THEN RAISE EXCEPTION 'Independent review required'; END IF;
          RETURN NEW;
        END $$;
        DROP TRIGGER IF EXISTS trg_tx_v13_pair_guard ON tx_v13_pairs;
        CREATE TRIGGER trg_tx_v13_pair_guard BEFORE UPDATE OR DELETE ON tx_v13_pairs
          FOR EACH ROW EXECUTE FUNCTION tx_v13_pair_guard();
        """)
        for table in ("tx_v11_feedback","tx_v12_tax_reviews","tx_v13_events"):
            c.exec_driver_sql(f"DROP TRIGGER IF EXISTS trg_ops_append_only ON {table}")
            c.exec_driver_sql(f"CREATE TRIGGER trg_ops_append_only BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION tx_ops_append_only()")
    print("V11–V13 operations migration complete.")
if __name__=="__main__":main()
