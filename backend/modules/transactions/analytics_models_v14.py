"""Management observations, independent of close snapshots and accounting."""
from sqlalchemy import Column,String,Text,Date,DateTime,Index,text
from sqlalchemy.dialects.postgresql import UUID,JSONB
import db_client as db
from .advanced_models import uid,company

class AnalyticsSnapshot(db.Base):
    __tablename__="tx_v14_analytics_snapshots"
    __table_args__=(Index("idx_tx_v14_snapshot_scope","client_id","period_start","period_end","module","created_at"),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    period_start=Column(Date,nullable=False)
    period_end=Column(Date,nullable=False)
    module=Column(String(20),nullable=False,default="all")
    digest=Column(String(64),nullable=False)
    note=Column(Text,nullable=False)
    captured_by=Column(UUID(as_uuid=False),nullable=False)
    captured_by_name=Column(String(255),nullable=False)
    created_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))
    payload=Column(JSONB,nullable=False)
