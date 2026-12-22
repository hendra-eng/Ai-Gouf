"""V7 additive intelligence review register. Run after migration 72."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/".env")
import db_client as db
from modules.transactions.intelligence_models import ReviewCase,ReviewEvent,CloseSnapshot
def main():
    with db.engine.begin() as c:
        db.Base.metadata.create_all(c,tables=[ReviewCase.__table__,ReviewEvent.__table__,CloseSnapshot.__table__])
        c.exec_driver_sql("""
        CREATE OR REPLACE FUNCTION tx_v7_immutable_review_record() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Intelligence review evidence is append-only'; END $$;
        DROP TRIGGER IF EXISTS trg_tx_v7_immutable ON tx_intelligence_review_events;
        CREATE TRIGGER trg_tx_v7_immutable BEFORE UPDATE OR DELETE ON tx_intelligence_review_events FOR EACH ROW EXECUTE FUNCTION tx_v7_immutable_review_record();
        DROP TRIGGER IF EXISTS trg_tx_v7_immutable ON tx_intelligence_close_snapshots;
        CREATE TRIGGER trg_tx_v7_immutable BEFORE UPDATE OR DELETE ON tx_intelligence_close_snapshots FOR EACH ROW EXECUTE FUNCTION tx_v7_immutable_review_record();
        """)
    print("V7 intelligence migration applied.")
if __name__=="__main__":main()
