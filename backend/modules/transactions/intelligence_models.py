"""V7 review state and immutable evidence of human decisions / close snapshots."""
from sqlalchemy import Column,String,Date,DateTime,Integer,Text,UniqueConstraint,Index,text
from sqlalchemy.dialects.postgresql import UUID,JSONB
import db_client as db
from .advanced_models import uid,company
class ReviewCase(db.Base):
    __tablename__="tx_intelligence_cases"
    __table_args__=(UniqueConstraint("client_id","month","case_key",name="uq_tx_intel_case"),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    month=Column(Date,nullable=False)
    case_key=Column(String(64),nullable=False)
    fingerprint=Column(String(64),nullable=False)
    status=Column(String(20),nullable=False)
    note=Column(Text,nullable=False)
    handler_id=Column(UUID(as_uuid=False))
    handler_name=Column(String(255))
    actor_id=Column(UUID(as_uuid=False),nullable=False)
    actor_name=Column(String(255))
    revision=Column(Integer,nullable=False,default=1)
    updated_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))
class ReviewEvent(db.Base):
    __tablename__="tx_intelligence_review_events"
    __table_args__=(Index("idx_tx_intel_event_case","client_id","month","case_key","created_at"),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    month=Column(Date,nullable=False)
    case_key=Column(String(64),nullable=False)
    fingerprint=Column(String(64),nullable=False)
    action=Column(String(20),nullable=False)
    actor_id=Column(UUID(as_uuid=False),nullable=False)
    actor_name=Column(String(255))
    note=Column(Text,nullable=False)
    before_state=Column(JSONB)
    after_state=Column(JSONB,nullable=False)
    evidence=Column(JSONB,nullable=False)
    created_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))
class CloseSnapshot(db.Base):
    __tablename__="tx_intelligence_close_snapshots"
    __table_args__=(Index("idx_tx_intel_snapshot","client_id","month","created_at"),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    month=Column(Date,nullable=False)
    digest=Column(String(64),nullable=False)
    status=Column(String(25),nullable=False)
    note=Column(Text,nullable=False)
    actor_id=Column(UUID(as_uuid=False),nullable=False)
    actor_name=Column(String(255))
    payload=Column(JSONB,nullable=False)
    created_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))
