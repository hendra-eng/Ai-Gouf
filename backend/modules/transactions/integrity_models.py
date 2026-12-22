from sqlalchemy import Column, String, Text, Date, DateTime, Numeric, Index, text, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from .advanced_models import uid,company
import db_client as db

class CorrectionRequest(db.Base):
    __tablename__="tx_correction_requests"
    __table_args__=(Index("idx_tx_correction_company_state","client_id","status"),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    source_module=Column(String(20),nullable=False)
    source_id=Column(UUID(as_uuid=False),nullable=False)
    source_number=Column(String(100),nullable=False)
    kind=Column(String(30),nullable=False)
    requested_date=Column(Date,nullable=False)
    amount=Column(Numeric(24,2),nullable=False)
    reason=Column(Text,nullable=False)
    status=Column(String(20),nullable=False,default="open")
    created_by=Column(UUID(as_uuid=False),nullable=False)
    created_at=Column(DateTime(timezone=True),nullable=False,server_default=text("now()"))
    reviewed_by=Column(UUID(as_uuid=False))
    reviewed_at=Column(DateTime(timezone=True))
    review_note=Column(Text)
    resolution_ref=Column(Text)
