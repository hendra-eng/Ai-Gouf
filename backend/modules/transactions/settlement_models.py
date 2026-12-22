"""V6 financial event register. Actual journal lives in native JE; event is the open-item link."""
from sqlalchemy import Column, String, Text, Date, DateTime, Numeric, Index, UniqueConstraint, ForeignKey, LargeBinary, text
from sqlalchemy.dialects.postgresql import UUID
from .advanced_models import uid,company
import db_client as db

class SettlementEvent(db.Base):
    __tablename__="tx_settlement_events"
    __table_args__=(Index("idx_tx_settle_company_invoice","client_id","module","invoice_id"),Index("idx_tx_settle_target","client_id","target_invoice_id"),Index("idx_tx_settle_source_line","source_line_id"),UniqueConstraint("correction_id",name="uq_tx_settle_correction"),UniqueConstraint("journal_id",name="uq_tx_settle_journal"),UniqueConstraint("reversal_journal_id",name="uq_tx_settle_reversal"))
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    module=Column(String(16),nullable=False)
    kind=Column(String(24),nullable=False)
    status=Column(String(20),nullable=False,default="draft")
    invoice_id=Column(UUID(as_uuid=False))
    target_invoice_id=Column(UUID(as_uuid=False))
    source_line_id=Column(UUID(as_uuid=False),ForeignKey("financial_transaction_bank_cash_transaction_lines.id"))
    correction_id=Column(UUID(as_uuid=False),ForeignKey("tx_correction_requests.id"))
    journal_id=Column(UUID(as_uuid=False),ForeignKey("financial_transaction_journal_entry_drafts.id"))
    reversal_journal_id=Column(UUID(as_uuid=False),ForeignKey("financial_transaction_journal_entry_drafts.id"))
    event_date=Column(Date,nullable=False)
    reversal_date=Column(Date)
    amount=Column(Numeric(24,2),nullable=False)
    source_delta=Column(Numeric(24,2),nullable=False,default=0)
    target_delta=Column(Numeric(24,2),nullable=False,default=0)
    offset_code=Column(String(50))
    bank_coa_id=Column(UUID(as_uuid=False))
    reason=Column(Text,nullable=False)
    review_note=Column(Text)
    reversal_reason=Column(Text)
    evidence_name=Column(String(255))
    evidence=Column(LargeBinary)
    created_by=Column(UUID(as_uuid=False),nullable=False)
    created_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))
    posted_by=Column(UUID(as_uuid=False))
    posted_at=Column(DateTime(timezone=True))
    reversed_by=Column(UUID(as_uuid=False))
    reversed_at=Column(DateTime(timezone=True))
