"""Immutable staged import source and native draft creation receipt.

ImportPackage = satu file berisi banyak sheet/modul; tiap modul di dalamnya tetap satu ImportBatch."""
from sqlalchemy import Column,String,Text,DateTime,Integer,LargeBinary,Index,ForeignKey,text
from sqlalchemy.dialects.postgresql import UUID,JSONB
import db_client as db
from .advanced_models import uid,company
class ImportPackage(db.Base):
    __tablename__="tx_import_center_packages"
    __table_args__=(Index("idx_tx_import_package_company_time","client_id","created_at"),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    filename=Column(String(255),nullable=False)
    file_sha256=Column(String(64),nullable=False)
    source_file=Column(LargeBinary,nullable=False)
    options=Column(JSONB,nullable=False)
    skipped=Column(JSONB,nullable=False)
    summary=Column(JSONB,nullable=False)
    status=Column(String(20),nullable=False,default="staged")
    revision=Column(Integer,nullable=False,default=1)
    created_by=Column(UUID(as_uuid=False),nullable=False)
    created_by_name=Column(String(255))
    created_at=Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)
    updated_at=Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)
    committed_by=Column(UUID(as_uuid=False))
    committed_at=Column(DateTime(timezone=True))
    cancel_reason=Column(Text)
    cancelled_by=Column(UUID(as_uuid=False))

class ImportBatch(db.Base):
    __tablename__="tx_import_center_batches"
    __table_args__=(Index("idx_tx_import_company_time","client_id","created_at"),Index("uq_tx_import_committed_digest","client_id","module","canonical_digest",unique=True,postgresql_where=text("status='committed'")),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    module=Column(String(20),nullable=False)
    filename=Column(String(255),nullable=False)
    sheet=Column(String(255))
    delimiter=Column(String(1))
    file_sha256=Column(String(64),nullable=False)
    source_file=Column(LargeBinary,nullable=False)
    mapping=Column(JSONB,nullable=False)
    groups=Column(JSONB,nullable=False)
    canonical_digest=Column(String(64),nullable=False)
    preview=Column(JSONB,nullable=False)
    preview_digest=Column(String(64),nullable=False)
    status=Column(String(20),nullable=False,default="staged")
    revision=Column(Integer,nullable=False,default=1)
    created_by=Column(UUID(as_uuid=False),nullable=False)
    created_by_name=Column(String(255))
    created_at=Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)
    updated_at=Column(DateTime(timezone=True),server_default=text("now()"),nullable=False)
    committed_by=Column(UUID(as_uuid=False))
    committed_at=Column(DateTime(timezone=True))
    cancel_reason=Column(Text)
    cancelled_by=Column(UUID(as_uuid=False))
    manifest=Column(JSONB)
    package_id=Column(UUID(as_uuid=False),ForeignKey("tx_import_center_packages.id"),nullable=True)

class ImportTarget(db.Base):
    __tablename__="tx_import_center_targets"
    __table_args__=(Index("uq_tx_import_target","client_id","module","resource_id",unique=True),Index("idx_tx_import_target_batch","batch_id"),)
    id=Column(UUID(as_uuid=False),primary_key=True,default=uid)
    client_id=company()
    batch_id=Column(UUID(as_uuid=False),ForeignKey("tx_import_center_batches.id"),nullable=False)
    module=Column(String(20),nullable=False)
    resource_id=Column(UUID(as_uuid=False),nullable=False)
    reference=Column(String(100),nullable=False)
    number=Column(String(100),nullable=False)
    row_numbers=Column(JSONB,nullable=False)
