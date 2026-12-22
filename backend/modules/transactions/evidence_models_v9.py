"""V9 independent evidence records and immutable audit events."""
from sqlalchemy import Column,String,Text,DateTime,Date,Integer,LargeBinary,Index,ForeignKey,CheckConstraint,text
from sqlalchemy.dialects.postgresql import UUID,JSONB
import db_client as db
from .advanced_models import company,uid

class EvidenceRule(db.Base):
    __tablename__="tx_v9_evidence_rules"
    client_id=Column(UUID(as_uuid=False),ForeignKey("management_clients.id"),primary_key=True)
    module=Column(String(20),primary_key=True)
    required=Column(JSONB,nullable=False)
    revision=Column(Integer,nullable=False,default=1)
    updated_by=Column(UUID(as_uuid=False),nullable=False)
    updated_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))

class EvidenceFile(db.Base):
    __tablename__="tx_v9_evidence_files"
    __table_args__=(
        Index("uq_tx_v9_evidence_hash","client_id","module","resource_id","sha256",unique=True),
        Index("idx_tx_v9_evidence_resource","client_id","module","resource_id"),
        CheckConstraint("status IN ('pending','verified','rejected','withdrawn')",name="ck_tx_v9_evidence_status"),
        CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760 AND size_bytes = octet_length(content)",name="ck_tx_v9_evidence_size"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'",name="ck_tx_v9_evidence_sha256"),
        CheckConstraint("origin IN ('upload','native-je','native-other')",name="ck_tx_v9_evidence_origin"),
    )
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    module=Column(String(20),nullable=False)
    resource_id=Column(UUID(as_uuid=False),nullable=False)
    source_number=Column(String(255),nullable=False)
    source_date=Column(Date)
    category=Column(String(30),nullable=False)
    filename=Column(String(255),nullable=False)
    mime=Column(String(100),nullable=False)
    size_bytes=Column(Integer,nullable=False)
    sha256=Column(String(64),nullable=False)
    content=Column(LargeBinary,nullable=False)
    origin=Column(String(20),nullable=False,default="upload") # native-je / native-other / upload
    native_id=Column(UUID(as_uuid=False))
    native_uploaded_by=Column(UUID(as_uuid=False))
    note=Column(Text,nullable=False)
    status=Column(String(20),nullable=False,default="pending")
    revision=Column(Integer,nullable=False,default=1)
    uploaded_by=Column(UUID(as_uuid=False),nullable=False)
    uploaded_by_name=Column(String(255))
    uploaded_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))
    updated_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))

class EvidenceEvent(db.Base):
    __tablename__="tx_v9_evidence_events"
    __table_args__=(Index("idx_tx_v9_evidence_event","client_id","file_id","created_at"),Index("uq_tx_v9_evidence_event_revision","file_id","revision",unique=True),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    file_id=Column(UUID(as_uuid=False),ForeignKey("tx_v9_evidence_files.id"),nullable=False)
    action=Column(String(20),nullable=False)
    before_status=Column(String(20))
    after_status=Column(String(20),nullable=False)
    before_category=Column(String(30))
    after_category=Column(String(30),nullable=False)
    revision=Column(Integer,nullable=False)
    note=Column(Text,nullable=False)
    actor_id=Column(UUID(as_uuid=False),nullable=False)
    actor_name=Column(String(255))
    created_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))

class EvidenceRuleEvent(db.Base):
    __tablename__="tx_v9_evidence_rule_events"
    __table_args__=(Index("idx_tx_v9_evidence_rule_event","client_id","module","created_at"),Index("uq_tx_v9_evidence_rule_revision","client_id","module","revision",unique=True),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    module=Column(String(20),nullable=False)
    old_required=Column(JSONB,nullable=False)
    new_required=Column(JSONB,nullable=False)
    revision=Column(Integer,nullable=False)
    reason=Column(Text,nullable=False)
    actor_id=Column(UUID(as_uuid=False),nullable=False)
    created_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))
