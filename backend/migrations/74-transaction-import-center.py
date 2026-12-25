"""V8 additive migration, run after 73."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/".env")
import db_client as db
from modules.transactions.import_center_models import ImportBatch,ImportPackage,ImportTarget
def main():
    with db.engine.begin() as c:
        db.Base.metadata.create_all(c,tables=[ImportPackage.__table__,ImportBatch.__table__,ImportTarget.__table__])
        c.exec_driver_sql("""
        CREATE OR REPLACE FUNCTION tx_v8_guard_batch() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Import batch provenance cannot be deleted'; END IF;
          IF OLD.status<>'staged' THEN RAISE EXCEPTION 'Completed import batch is immutable'; END IF;
          IF (to_jsonb(OLD)-ARRAY['preview','preview_digest','status','revision','updated_at','committed_by','committed_at','cancel_reason','cancelled_by','manifest']) <>
             (to_jsonb(NEW)-ARRAY['preview','preview_digest','status','revision','updated_at','committed_by','committed_at','cancel_reason','cancelled_by','manifest'])
          THEN RAISE EXCEPTION 'Import source and mapping are immutable'; END IF;
          IF NEW.status NOT IN ('staged','committed','cancelled') THEN RAISE EXCEPTION 'Invalid import batch status'; END IF;
          RETURN NEW;
        END $$;
        DROP TRIGGER IF EXISTS trg_tx_v8_guard_batch ON tx_import_center_batches;
        CREATE TRIGGER trg_tx_v8_guard_batch BEFORE UPDATE OR DELETE ON tx_import_center_batches FOR EACH ROW EXECUTE FUNCTION tx_v8_guard_batch();
        CREATE OR REPLACE FUNCTION tx_v8_guard_target() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Import target provenance is append-only'; END $$;
        DROP TRIGGER IF EXISTS trg_tx_v8_guard_target ON tx_import_center_targets;
        CREATE TRIGGER trg_tx_v8_guard_target BEFORE UPDATE OR DELETE ON tx_import_center_targets FOR EACH ROW EXECUTE FUNCTION tx_v8_guard_target();
        """)
    print("V8 import center migration applied.")
if __name__=="__main__":main()
