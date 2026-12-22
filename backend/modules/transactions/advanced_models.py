"""Additive V4 workspace tables; migration 70 creates only these tables."""
import uuid
from sqlalchemy import Column, String, Text, Date, DateTime, Boolean, Integer, UniqueConstraint, Index, ForeignKey, text
from sqlalchemy.dialects.postgresql import UUID, JSONB
import db_client as db

def uid():
    return str(uuid.uuid4())

def company():
    return Column(UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False, index=True)

class WorkspacePreference(db.Base):
    __tablename__ = "tx_workspace_preferences"
    __table_args__ = (UniqueConstraint("client_id","user_id","kind","name",name="uq_tx_workspace_pref"),)
    id = Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id = company()
    user_id = Column(UUID(as_uuid=False),nullable=False)
    kind = Column(String(25),nullable=False)
    name = Column(String(100),nullable=False)
    payload = Column(JSONB,nullable=False)
    updated_at = Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)

class JournalLayout(db.Base):
    __tablename__ = "tx_journal_layouts"
    __table_args__ = (UniqueConstraint("client_id","name",name="uq_tx_journal_layout"),)
    id = Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id = company()
    name = Column(String(100),nullable=False)
    accounts = Column(JSONB,nullable=False)
    created_by = Column(UUID(as_uuid=False),nullable=False)
    updated_at = Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)

class EvidencePolicy(db.Base):
    __tablename__ = "tx_journal_evidence_policies"
    __table_args__ = (UniqueConstraint("client_id","source_type",name="uq_tx_evidence_policy"),)
    id = Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id = company()
    source_type = Column(String(30),nullable=False)
    required = Column(Boolean,nullable=False,default=True)

class TransactionLink(db.Base):
    __tablename__ = "tx_workspace_links"
    __table_args__ = (Index("idx_tx_link_left","client_id","left_module","left_id"),
                      Index("idx_tx_link_right","client_id","right_module","right_id"),
                      Index("uq_tx_link_pair","client_id","left_module","left_id","right_module","right_id",unique=True,postgresql_where=text("removed_at IS NULL")),
                      Index("uq_tx_link_bank_mutation","left_id",unique=True,postgresql_where=text("kind='bank_reconciliation' AND removed_at IS NULL")),
                      Index("uq_tx_link_bank_target_account","client_id","right_module","right_id","bank_coa_id",unique=True,postgresql_where=text("kind='bank_reconciliation' AND removed_at IS NULL")))
    id = Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id = company()
    left_module = Column(String(25),nullable=False)
    left_id = Column(UUID(as_uuid=False),nullable=False)
    right_module = Column(String(25),nullable=False)
    right_id = Column(UUID(as_uuid=False),nullable=False)
    bank_coa_id = Column(UUID(as_uuid=False),nullable=True)
    kind = Column(String(30),nullable=False)
    reason = Column(Text,nullable=False)
    created_by = Column(UUID(as_uuid=False),nullable=False)
    created_at = Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)
    removed_at = Column(DateTime(timezone=True))
    removed_by = Column(UUID(as_uuid=False))
    removal_reason = Column(Text)

class SalesSchedule(db.Base):
    __tablename__ = "tx_sales_schedules"
    __table_args__ = (UniqueConstraint("client_id","source_id",name="uq_tx_sales_schedule_source"),)
    id = Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id = company()
    source_id = Column(UUID(as_uuid=False),ForeignKey("financial_transaction_sales_invoices.id"),nullable=False)
    name = Column(String(150),nullable=False)
    next_date = Column(Date,nullable=False,index=True)
    end_date = Column(Date,nullable=False)
    day_of_month = Column(Integer,nullable=False)
    enabled = Column(Boolean,nullable=False,default=True)
    error = Column(Text)
    snapshot = Column(JSONB,nullable=False)
    created_by = Column(UUID(as_uuid=False),nullable=False)
    created_by_name = Column(String(255),nullable=True)
    created_at = Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)

class SalesScheduleRun(db.Base):
    __tablename__ = "tx_sales_schedule_runs"
    __table_args__ = (UniqueConstraint("schedule_id","due_date",name="uq_tx_sales_schedule_run"),)
    id = Column(UUID(as_uuid=False),primary_key=True,default=uid)
    schedule_id = Column(UUID(as_uuid=False),ForeignKey("tx_sales_schedules.id"),nullable=False,index=True)
    due_date = Column(Date,nullable=False)
    invoice_id = Column(UUID(as_uuid=False),ForeignKey("financial_transaction_sales_invoices.id"),nullable=False)
    created_at = Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)

class ClosingCheck(db.Base):
    __tablename__ = "tx_closing_checks"
    __table_args__ = (UniqueConstraint("client_id","month","check_key",name="uq_tx_close_check"),)
    id = Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id = company()
    month = Column(Date,nullable=False)
    check_key = Column(String(50),nullable=False)
    done = Column(Boolean,nullable=False,default=False)
    note = Column(Text,nullable=False)
    actor_id = Column(UUID(as_uuid=False),nullable=False)
    updated_at = Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)

class TransactionAudit(db.Base):
    __tablename__ = "tx_workspace_audit"
    __table_args__ = (Index("idx_tx_audit_resource","client_id","module","resource_id","created_at"),)
    id = Column(UUID(as_uuid=False),primary_key=True,server_default=text("gen_random_uuid()"))
    client_id = company()
    module = Column(String(25),nullable=False)
    resource_id = Column(UUID(as_uuid=False),nullable=False)
    event = Column(String(40),nullable=False)
    before = Column(JSONB)
    after = Column(JSONB)
    actor_id = Column(UUID(as_uuid=False))
    created_at = Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)

TABLES=[WorkspacePreference,JournalLayout,EvidencePolicy,TransactionLink,SalesSchedule,SalesScheduleRun,ClosingCheck,TransactionAudit]
