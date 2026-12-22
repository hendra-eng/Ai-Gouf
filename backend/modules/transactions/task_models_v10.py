"""V10 work task, immutable work events, and module/type uniqueness."""
from sqlalchemy import Column,String,Text,Date,DateTime,Integer,Index,ForeignKey,CheckConstraint,text
from sqlalchemy.dialects.postgresql import UUID,JSONB
import db_client as db
from .advanced_models import uid,company

class TransactionTask(db.Base):
    __tablename__="tx_v10_tasks"
    __table_args__=(
        Index("uq_tx_v10_active_task","client_id","module","resource_id","kind",unique=True,postgresql_where=text("status IN ('open','in_progress','blocked','ready_for_review')")),
        Index("idx_tx_v10_task_company_status","client_id","status","due_date"),
        Index("idx_tx_v10_task_assignee","client_id","assignee_id","status"),
        Index("idx_tx_v10_task_resource","client_id","module","resource_id"),
        CheckConstraint("status IN ('open','in_progress','blocked','ready_for_review','completed','cancelled')",name="ck_tx_v10_status"),
        CheckConstraint("priority IN ('low','normal','high','urgent')",name="ck_tx_v10_priority"),
        CheckConstraint("module IN ('sales','purchase','bank-cash','journal-entry','other')",name="ck_tx_v10_module"),
        CheckConstraint("kind IN ('review','correction','evidence','reconciliation','follow_up')",name="ck_tx_v10_kind"),
        CheckConstraint("revision >= 1",name="ck_tx_v10_revision"),
    )
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    module=Column(String(20),nullable=False)
    resource_id=Column(UUID(as_uuid=False),nullable=False)
    source_number=Column(String(255),nullable=False)
    source_date=Column(Date)
    kind=Column(String(24),nullable=False)
    title=Column(String(150),nullable=False)
    description=Column(Text,nullable=False)
    status=Column(String(24),nullable=False,default="open")
    priority=Column(String(12),nullable=False,default="normal")
    due_date=Column(Date)
    assignee_id=Column(UUID(as_uuid=False))
    assignee_name=Column(String(255))
    checklist=Column(JSONB,nullable=False)
    created_by=Column(UUID(as_uuid=False),nullable=False)
    created_by_name=Column(String(255))
    created_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))
    updated_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))
    revision=Column(Integer,nullable=False,default=1)
    submitted_by=Column(UUID(as_uuid=False))
    submitted_at=Column(DateTime(timezone=True))
    submitted_fingerprint=Column(String(64))
    submitted_snapshot=Column(JSONB)
    closed_by=Column(UUID(as_uuid=False))
    closed_at=Column(DateTime(timezone=True))
    last_note=Column(Text,nullable=False)

class TaskEvent(db.Base):
    __tablename__="tx_v10_task_events"
    __table_args__=(
        Index("uq_tx_v10_task_event_revision","task_id","revision",unique=True),
        Index("idx_tx_v10_task_event_company","client_id","task_id","created_at"),
    )
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    task_id=Column(UUID(as_uuid=False),ForeignKey("tx_v10_tasks.id"),nullable=False)
    revision=Column(Integer,nullable=False)
    action=Column(String(25),nullable=False)
    note=Column(Text,nullable=False)
    before_state=Column(JSONB)
    after_state=Column(JSONB,nullable=False)
    actor_id=Column(UUID(as_uuid=False),nullable=False)
    actor_name=Column(String(255))
    created_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))
