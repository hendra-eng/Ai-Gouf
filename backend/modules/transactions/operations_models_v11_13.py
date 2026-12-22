"""Additive workflow metadata only; native ledger remains authoritative."""
from sqlalchemy import Column, String, Text, Date, DateTime, Boolean, Integer, ForeignKey, UniqueConstraint, CheckConstraint, Index, text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from .advanced_models import uid,company
import db_client as db

class SmartRule(db.Base):
    __tablename__="tx_v11_rules"
    __table_args__=(Index("uq_tx_v11_rule_active","client_id","module","field","pattern","account_code",unique=True,postgresql_where=text("active")),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    module=Column(String(25),nullable=False)
    field=Column(String(20),nullable=False)
    pattern=Column(String(200),nullable=False)
    account_code=Column(String(50),nullable=False)
    active=Column(Boolean,nullable=False,default=True)
    created_by=Column(UUID(as_uuid=False),nullable=False)
    created_at=Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)
    disabled_by=Column(UUID(as_uuid=False))
    disabled_at=Column(DateTime(timezone=True))

class SmartFeedback(db.Base):
    __tablename__="tx_v11_feedback"
    __table_args__=(Index("idx_tx_v11_feedback_source","client_id","module","resource_id","created_at"),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    module=Column(String(25),nullable=False)
    resource_id=Column(UUID(as_uuid=False),nullable=False)
    account_code=Column(String(50),nullable=False)
    decision=Column(String(20),nullable=False)
    note=Column(Text,nullable=False)
    actor_id=Column(UUID(as_uuid=False),nullable=False)
    actor_name=Column(String(255),nullable=False)
    created_at=Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)

class TaxReview(db.Base):
    __tablename__="tx_v12_tax_reviews"
    __table_args__=(Index("idx_tx_v12_month","client_id","period","created_at"),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    period=Column(Date,nullable=False)
    fingerprint=Column(String(64),nullable=False)
    summary=Column(JSONB,nullable=False)
    note=Column(Text,nullable=False)
    actor_id=Column(UUID(as_uuid=False),nullable=False)
    actor_name=Column(String(255),nullable=False)
    created_at=Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)

class IntercompanyPair(db.Base):
    __tablename__="tx_v13_pairs"
    __table_args__=(CheckConstraint("left_client_id < right_client_id",name="ck_tx_v13_order"),CheckConstraint("status in ('proposed','confirmed','rejected','cancelled')",name="ck_tx_v13_status"),Index("idx_tx_v13_companies","left_client_id","right_client_id","status"))
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    left_client_id=Column(UUID(as_uuid=False),ForeignKey("management_clients.id"),nullable=False)
    right_client_id=Column(UUID(as_uuid=False),ForeignKey("management_clients.id"),nullable=False)
    left_account=Column(String(50),nullable=False)
    right_account=Column(String(50),nullable=False)
    left_journal=Column(String(100),nullable=False)
    right_journal=Column(String(100),nullable=False)
    left_day=Column(Date,nullable=False)
    right_day=Column(Date,nullable=False)
    snapshot=Column(JSONB,nullable=False)
    fingerprint=Column(String(64),nullable=False)
    status=Column(String(20),nullable=False,default="proposed")
    revision=Column(Integer,nullable=False,default=1)
    created_by=Column(UUID(as_uuid=False),nullable=False)
    created_at=Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)
    updated_at=Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)
    reviewed_by=Column(UUID(as_uuid=False))
    created_by_name=Column(String(255),nullable=False)
    reviewed_by_name=Column(String(255))

class IntercompanyClaim(db.Base):
    __tablename__="tx_v13_claims"
    __table_args__=(UniqueConstraint("client_id","journal_id","account_code",name="uq_tx_v13_claim"),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    journal_id=Column(String(100),nullable=False)
    account_code=Column(String(50),nullable=False)
    pair_id=Column(UUID(as_uuid=False),ForeignKey("tx_v13_pairs.id"),nullable=False,index=True)

class PairEvent(db.Base):
    __tablename__="tx_v13_events"
    __table_args__=(UniqueConstraint("pair_id","revision",name="uq_tx_v13_event_rev"),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    pair_id=Column(UUID(as_uuid=False),ForeignKey("tx_v13_pairs.id"),nullable=False)
    revision=Column(Integer,nullable=False)
    action=Column(String(20),nullable=False)
    note=Column(Text,nullable=False)
    actor_id=Column(UUID(as_uuid=False),nullable=False)
    actor_name=Column(String(255),nullable=False)
    created_at=Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)
TABLES=[SmartRule,SmartFeedback,TaxReview,IntercompanyPair,IntercompanyClaim,PairEvent]
