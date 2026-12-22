"""Add V14 immutable management observations after migration 77."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/".env")
import db_client as db
from modules.transactions.analytics_models_v14 import AnalyticsSnapshot

def main():
    with db.engine.begin() as c:
        db.Base.metadata.create_all(c,tables=[AnalyticsSnapshot.__table__])
        c.exec_driver_sql("""
        CREATE OR REPLACE FUNCTION tx_v14_snapshot_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'V14 management observations are append-only'; END $$;
        DROP TRIGGER IF EXISTS trg_tx_v14_snapshot_guard ON tx_v14_analytics_snapshots;
        CREATE TRIGGER trg_tx_v14_snapshot_guard BEFORE UPDATE OR DELETE ON tx_v14_analytics_snapshots
          FOR EACH ROW EXECUTE FUNCTION tx_v14_snapshot_guard();
        """)
    print("V14 transaction analytics migration applied.")
if __name__=="__main__":main()
