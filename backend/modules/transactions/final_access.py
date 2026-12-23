"""Live authorization for legacy import/source APIs and older workspace writes."""
from contextlib import contextmanager
from sqlalchemy import text
from uuid import UUID
from fastapi import HTTPException
import db_client as db
from ..auth.core import role_level,client_role_level
from .final_access_policy import company_level, GLOBAL_ROLES

def require_company(user,cid,minimum=1,session=None):
    try:uid=str(UUID(str(user["id"])));cid=str(UUID(str(cid)))
    except (KeyError,ValueError,TypeError):raise HTTPException(403,"Select a company and sign in with a named user.")
    if session is None:
        with db.SessionLocal() as s:return require_company(user,cid,minimum,s)
    # Only fetch columns used in authorization, not the entire user or mapping row.
    u=session.query(db.User.role).filter(db.User.id_user==uid,db.User.deleted_at.is_(None),db.User.is_active.is_(True)).first()
    if u is None:raise HTTPException(403,"User account is inactive or unavailable.")
    if session.query(db.Client.id).filter(db.Client.id==cid,db.Client.deleted_at.is_(None)).first() is None:raise HTTPException(404,"Company unavailable.")
    token_role=user.get("role")
    live_role=u.role
    # The existing RBAC policy grants global company access only when BOTH
    # the signed token and live account have a global role. No per-company
    # mapping is required or queried in that case.
    is_global=token_role in GLOBAL_ROLES and live_role in GLOBAL_ROLES
    member=None
    if not is_global:
        member=session.query(db.UserClientAccess.access_role).filter(db.UserClientAccess.client_id==cid,db.UserClientAccess.user_id==uid,db.UserClientAccess.active.is_(True)).first()
    level=company_level(token_role, live_role, role_level(token_role), role_level(live_role), member is not None, client_role_level(member.access_role) if member is not None else None)
    if level<minimum:raise HTTPException(403,"Insufficient current company access for this operation.")
    return level

def legacy_record_access(user, owner, minimum=1, session=None):
    # Older source records may carry a user ID, not a company ID. Never expose
    # these records to another user (even if a guessed ID is supplied).
    if str(owner)!=str(user.get("id")):
        return require_company(user,owner,minimum,session)
    if session is None:
        with db.SessionLocal() as s:return legacy_record_access(user,owner,minimum,s)
    actor=session.query(db.User).filter(db.User.id_user==str(owner),db.User.deleted_at.is_(None),db.User.is_active.is_(True)).first()
    if not actor or min(role_level(actor.role),role_level(user.get("role")))<minimum:
        raise HTTPException(403,"Insufficient active user access.")
    return minimum

def source_access(user,model,ident,minimum=1,*,owner="management_client_id",include_deleted=False):
    try:ident=str(UUID(str(ident)))
    except (TypeError,ValueError):raise HTTPException(404,"Source not found.")
    with db.SessionLocal() as s:
        q=s.query(model).filter(model.id==ident)
        if not include_deleted:q=q.filter(model.deleted_at.is_(None))
        row=q.first()
        if not row:raise HTTPException(404,"Source not found.")
        if model is db.JournalEntrySourceRecord:legacy_record_access(user,getattr(row,owner),minimum,s)
        else:require_company(user,getattr(row,owner),minimum,s)
        return str(getattr(row,owner))

def sales_row_access(user,ident,minimum=1,include_deleted=False):
    try:ident=str(UUID(str(ident)))
    except (TypeError,ValueError):raise HTTPException(404,"Source row not found.")
    with db.SessionLocal() as s:
        q=s.query(db.SalesSourceRow).filter(db.SalesSourceRow.id==ident)
        if not include_deleted:q=q.filter(db.SalesSourceRow.deleted_at.is_(None))
        row=q.first()
        if not row:raise HTTPException(404,"Source row not found.")
        sf=s.query(db.SalesSourceFile).filter(db.SalesSourceFile.id==row.source_file_id).first()
        if not sf:raise HTTPException(404,"Source file not found.")
        require_company(user,sf.management_client_id,minimum,s)
        return str(sf.management_client_id)

@contextmanager
def source_operation(ident):
    try: ident=str(UUID(str(ident)))
    except (ValueError,TypeError): raise HTTPException(404,"Source not found.")
    with db.SessionLocal() as session:
        session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":"gouf-source-file:"+ident})
        yield
