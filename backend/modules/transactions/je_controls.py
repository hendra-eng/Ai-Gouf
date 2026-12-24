"""Journal controls. All financial writes use the existing JE draft/line ledger."""
from .final_access import require_company
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from uuid import UUID
from pathlib import PurePath

from fastapi import APIRouter, Depends, HTTPException, File, UploadFile, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func
import db_client as db
from ..auth.v1 import get_current_user_v1
from ..management.clients_v1 import _require_level_v1
from ..api_response import sukses
from .je_policy import next_month, signature, amount_outlier, reversal_amounts, independent_approval

router = APIRouter(prefix="/api/v1/transactions/journal-entries/controls", tags=["journal-controls"])
settings_router = APIRouter(prefix="/api/v1/management/settings", tags=["journal-controls"])
D, L = db.JournalEntryDraft, db.JournalEntryDraftLine

def today():
    return datetime.now(ZoneInfo("Asia/Makassar")).date()

def company_access(user, cid):
    require_company(user,cid)

def draft_access(session, did, user, lock=False, minimum=1):
    q = session.query(D).filter(D.id == str(did), D.deleted_at.is_(None))
    d = (q.with_for_update() if lock else q).first()
    if not d:
        raise HTTPException(404, "Journal not found.")
    require_company(user, d.management_client_id,minimum,session)
    return d

def allow_self(session, company):
    row = session.get(db.JeControlSetting, company) if company else None
    return bool(row and row.allow_self_approval)

def lock_reason(session, company, *dates):
    if not company:
        return "Select a company before posting."
    yearly = session.query(func.max(db.ManagementClientFiscalClosing.period_end)).filter(
        db.ManagementClientFiscalClosing.client_id == company,
        db.ManagementClientFiscalClosing.status == "closed").scalar()
    for day in dates:
        if not day:
            continue
        if yearly and day <= yearly:
            return f"Fiscal year locked through {yearly}."
        row = session.get(db.JeMonthLock, (company, day.replace(day=1)))
        if row and row.locked:
            return f"Period {day:%Y-%m} is locked."
    return None

def lines_for(session, did):
    return session.query(L).filter(L.draft_id == did, L.deleted_at.is_(None)).order_by(L.line_no).all()

def warnings_for(session, d, lines):
    """Explainable, deterministic anomaly detection, scoped to company/currency."""
    if not d.management_client_id:
        return []
    history = session.query(D).filter(D.management_client_id == d.management_client_id,
        D.currency == d.currency, D.deleted_at.is_(None), D.id != d.id,
        D.entry_date >= d.entry_date - timedelta(days=365),
        D.entry_date <= d.entry_date, D.status.in_(["posted", "approved", "draft", "pending"])).all()
    amount = sum((Decimal(x.debit or 0) for x in lines), Decimal(0))
    sig = signature(lines)
    flags = []
    candidates = [h for h in history if
        (d.source_reference and h.source_reference == d.source_reference) or
        (abs((d.entry_date-h.entry_date).days) <= 7 and Decimal(h.total_debit or 0) == amount)]
    for h in candidates[:50]:
        same_ref = bool(d.source_reference and h.source_reference == d.source_reference)
        if same_ref or signature(lines_for(session, h.id)) == sig:
            flags.append(f"Possible duplicate: {h.je_number} ({h.entry_date}); {'same reference' if same_ref else 'same accounts and amounts'}.")
            if len(flags) >= 5: break
    posted = [h for h in history if h.status == "posted" and h.source_type == d.source_type and h.adjustment_category == d.adjustment_category]
    if len(posted) >= 5:
        amounts = [Decimal(h.total_debit or 0) for h in posted if h.total_debit and h.total_debit > 0]
        base=amount_outlier(amount,amounts)
        if base is not None:
            flags.append(f"Unusual amount: {amount:,.2f} exceeds 3× historical median {base:,.2f} ({len(amounts)} comparable journals).")
        accounts = set(r[0] for r in session.query(L.account_code).filter(L.draft_id.in_([h.id for h in posted]), L.deleted_at.is_(None)).all())
        unusual = sorted({l.account_code for l in lines} - accounts)
        if unusual:
            flags.append("Unusual accounts for this journal type: " + ", ".join(unusual))
    return flags

class SettingIn(BaseModel):
    allow_self_approval: bool

@settings_router.get("/journal-entry")
def get_setting(client_id: UUID, user=Depends(get_current_user_v1)):
    company_access(user, client_id)
    with db.SessionLocal() as s:
        return sukses(data={"allow_self_approval": allow_self(s, str(client_id))})

@settings_router.put("/journal-entry")
def put_setting(client_id: UUID, payload: SettingIn, user=Depends(_require_level_v1(5))):
    require_company(user,client_id,5)
    with db.SessionLocal() as s:
        db.je_company_lock(s, str(client_id))
        r = s.get(db.JeControlSetting, str(client_id)) or db.JeControlSetting(client_id=str(client_id))
        r.allow_self_approval = payload.allow_self_approval
        r.updated_by = user["id"]; r.updated_at = datetime.now(timezone.utc)
        s.add(r)
        s.add(db.JeControlAudit(client_id=str(client_id),action="APPROVAL_POLICY",detail=f"allow_self_approval={payload.allow_self_approval}",actor_id=user["id"]))
        s.commit()
    return sukses(data=payload.model_dump())

class MonthIn(BaseModel):
    management_client_id: UUID
    month: date
    locked: bool
    reason: str = Field(min_length=3, max_length=1000)

@router.get("/months")
def months(management_client_id: UUID, user=Depends(get_current_user_v1)):
    company_access(user, management_client_id)
    with db.SessionLocal() as s:
        rows = s.query(db.JeMonthLock).filter_by(client_id=str(management_client_id)).order_by(db.JeMonthLock.month.desc()).all()
        return sukses(data=[dict(month=r.month, locked=r.locked, reason=r.reason, updated_at=r.updated_at) for r in rows])

@router.post("/months")
def change_month(payload: MonthIn, user=Depends(_require_level_v1(5))):
    cid = str(payload.management_client_id); require_company(user,cid,5)
    m = payload.month.replace(day=1)
    with db.SessionLocal() as s:
        # Serialize month lock/unlock and database posting triggers by company.
        db.je_company_lock(s, cid)
        r = s.get(db.JeMonthLock, (cid,m)) or db.JeMonthLock(client_id=cid,month=m)
        r.locked=payload.locked; r.reason=payload.reason; r.updated_by=user["id"]; r.updated_at=datetime.now(timezone.utc)
        s.add(r)
        s.add(db.JeControlAudit(client_id=cid, action="MONTH_LOCK" if r.locked else "MONTH_UNLOCK",
            detail=f"{m:%Y-%m}: {payload.reason}", actor_id=user["id"]))
        s.commit()
    return sukses(data={"month":m,"locked":payload.locked})

@router.get("/audit")
def audit(management_client_id: UUID,user=Depends(get_current_user_v1)):
    company_access(user,management_client_id)
    with db.SessionLocal() as s:
        rows=s.query(db.JeControlAudit).filter_by(client_id=str(management_client_id)).order_by(db.JeControlAudit.created_at.desc()).limit(100).all()
        return sukses(data=[dict(id=r.id,action=r.action,detail=r.detail,actor_id=r.actor_id,created_at=r.created_at) for r in rows])

class CheckIn(BaseModel):
    draft_ids: list[UUID] = Field(min_length=1,max_length=5000)

@router.post("/check")
def check(payload: CheckIn, user=Depends(_require_level_v1(3))):
    result = []
    with db.SessionLocal() as s:
        for did in payload.draft_ids:
            d = draft_access(s,did,user)
            flags = warnings_for(s,d,lines_for(s,d.id))
            if flags: result.append(dict(id=d.id, je_number=d.je_number, warnings=flags))
    return sukses(data=result)

@router.get("/attachments/{draft_id}")
def attachments(draft_id: UUID,user=Depends(get_current_user_v1)):
    with db.SessionLocal() as s:
        draft_access(s,draft_id,user)
        rows=s.query(db.JeAttachment).filter_by(draft_id=str(draft_id)).all()
        return sukses(data=[dict(id=r.id, filename=r.filename, size=r.size, created_at=r.created_at) for r in rows])

@router.post("/attachments/{draft_id}")
async def upload_attachment(draft_id: UUID, file: UploadFile=File(...), user=Depends(_require_level_v1(3))):
    data=await file.read(10*1024*1024+1)
    filename=PurePath((file.filename or "").replace("\\","/")).name[:255]
    ext=filename.lower().rsplit(".",1)[-1]
    valid=(ext=="pdf" and data.startswith(b"%PDF-") or ext=="png" and data.startswith(b"\x89PNG\r\n\x1a\n") or
           ext in ("jpg","jpeg") and data.startswith(b"\xff\xd8\xff") or
           ext in ("xlsx","docx") and data.startswith(b"PK\x03\x04"))
    if not valid or len(data)>10*1024*1024:
        raise HTTPException(422,"Use a valid PDF, PNG, JPG, XLSX or DOCX up to 10 MB.")
    with db.SessionLocal() as s:
        d=draft_access(s,draft_id,user,True,minimum=3)
        r=db.JeAttachment(draft_id=d.id,filename=filename,size=len(data),content=data,created_by=user["id"])
        s.add(r); s.flush()
        db._log_je(s,d,"Attachment",f"Evidence attached: {filename}",user.get("nama"),user["id"])
        ident=r.id; s.commit()
    return sukses(data={"id":ident,"filename":filename})

@router.get("/attachment/{attachment_id}")
def download_attachment(attachment_id: UUID,user=Depends(get_current_user_v1)):
    from urllib.parse import quote
    with db.SessionLocal() as s:
        r=s.get(db.JeAttachment,str(attachment_id))
        if not r: raise HTTPException(404,"Attachment not found.")
        draft_access(s,r.draft_id,user)
        return Response(content=r.content,media_type="application/octet-stream",headers={
            "Content-Disposition":"attachment; filename*=UTF-8''"+quote(r.filename,safe=""),
            "X-Content-Type-Options":"nosniff","Cache-Control":"private, no-store"})

class RecurringIn(BaseModel):
    draft_id: UUID
    start: date
    end: date
    name: str = Field(min_length=1,max_length=150)

@router.post("/recurring")
def recurring(payload: RecurringIn,user=Depends(_require_level_v1(3))):
    with db.SessionLocal() as s:
        d=draft_access(s,payload.draft_id,user,True,minimum=3)
        if d.status!="posted" or d.reversal_of or payload.start <= (d.posting_date or d.entry_date) or payload.end<payload.start:
            raise HTTPException(422,"Choose a posted journal and a valid later monthly date range.")
        existing=s.query(db.JeSchedule).filter_by(source_id=d.id,kind="recurring").first()
        if existing: raise HTTPException(409,"This journal already has a recurring schedule.")
        r=db.JeSchedule(client_id=d.management_client_id,source_id=d.id,kind="recurring",name=payload.name,
            next_date=payload.start,end_date=payload.end,day_of_month=payload.start.day,created_by=user["id"])
        s.add(r); s.flush(); db._log_je(s,d,"Recurring",f"Monthly schedule: {payload.start} to {payload.end}",user.get("nama"),user["id"])
        ident=r.id;s.commit()
    return sukses(data={"id":ident})

@router.get("/schedules")
def schedules(management_client_id: UUID,user=Depends(get_current_user_v1)):
    company_access(user,management_client_id)
    with db.SessionLocal() as s:
        rows=s.query(db.JeSchedule,D.je_number).join(D,D.id==db.JeSchedule.source_id).filter(db.JeSchedule.client_id==str(management_client_id)).order_by(db.JeSchedule.next_date).all()
        return sukses(data=[dict(id=r.id,name=r.name,kind=r.kind,source=n,next_date=r.next_date,end_date=r.end_date,enabled=r.enabled,error=r.error) for r,n in rows])

class ScheduleIn(BaseModel):
    enabled: bool

@router.put("/schedules/{schedule_id}")
def toggle_schedule(schedule_id: UUID,payload: ScheduleIn,user=Depends(_require_level_v1(4))):
    with db.SessionLocal() as s:
        r=s.query(db.JeSchedule).filter_by(id=str(schedule_id)).with_for_update().first()
        if not r: raise HTTPException(404,"Schedule not found.")
        require_company(user,r.client_id,4,s)
        if r.kind!="recurring": raise HTTPException(409,"Automatic reversal cannot be cancelled here.")
        if r.next_date>r.end_date and payload.enabled: raise HTTPException(409,"Schedule completed.")
        r.enabled=payload.enabled
        s.add(db.JeControlAudit(client_id=r.client_id,action="SCHEDULE_TOGGLE",detail=f"{r.id}: {payload.enabled}",actor_id=user["id"]))
        s.commit()
    return sukses(data=payload.model_dump())

def schedule_reversal(session,d):
    if not d.auto_reverse or d.reversal_of: return
    due=next_month(d.posting_date or d.entry_date)
    session.add(db.JeSchedule(client_id=d.management_client_id,source_id=d.id,kind="reversal",
        name=f"Auto reversal {d.je_number}"[:150],next_date=due,end_date=due,day_of_month=1,created_by=d.created_by))

def run_due():
    """Persistent, restart-safe schedules. One occurrence per transaction, row locked."""
    with db.SessionLocal() as s:
        ids=[r[0] for r in s.query(db.JeSchedule.id).filter(db.JeSchedule.enabled.is_(True),db.JeSchedule.next_date<=today()).all()]
    for ident in ids:
        # Catch up at most 120 installments per run; blocked period never silently advanced.
        for _ in range(120):
            with db.SessionLocal() as s:
                r=s.query(db.JeSchedule).filter_by(id=ident).with_for_update(skip_locked=True).first()
                if not r or not r.enabled or r.next_date>today(): break
                due=r.next_date
                try:
                    db.je_company_lock(s,r.client_id)
                    d=s.get(D,r.source_id)
                    if not d or d.deleted_at or d.status!="posted": raise ValueError("Source journal not posted.")
                    due=r.next_date
                    reason=lock_reason(s,r.client_id,due)
                    if reason: raise ValueError(reason)
                    rev=r.kind=="reversal"
                    if not rev:
                        creator=s.query(db.User).filter(db.User.id_user==r.created_by).first()
                        if not creator: raise ValueError("Recurring creator no longer available.")
                        try: require_company({"id":r.created_by,"role":creator.role},r.client_id,3,s)
                        except HTTPException as exc: raise ValueError("Recurring creator no longer has input access; review schedule.") from exc
                    if rev and s.query(D).filter(D.management_client_id==r.client_id,D.reversal_of==d.je_number,D.deleted_at.is_(None),D.status!="rejected").first():
                        raise ValueError("A reversal already exists; review it to avoid duplication.")
                    number=f"{'REV' if rev else 'REC'}-{str(r.id)}-{due:%Y%m%d}"
                    new=D(client_id=d.client_id,management_client_id=r.client_id,je_number=number,
                        entry_date=due,period_label=due.strftime("%b %Y"),description=f"{r.name}: {d.description or d.je_number}",
                        source_type="Manual",source_reference=d.je_number if rev else f"{d.je_number[:80]}:{due:%Y%m}",currency=d.currency,
                        is_adjustment=d.is_adjustment,adjustment_category=d.adjustment_category,
                        reversal_of=d.je_number if rev else None,created_by=r.created_by,
                        created_by_name="System (Journal Automation)",status="draft")
                    db.set_journal_voucher_origin(s, "AUT")
                    s.add(new);s.flush()
                    rows=[]
                    for i,x in enumerate(lines_for(s,d.id),1):
                        debit, credit = reversal_amounts(x.debit,x.credit) if rev else (x.debit,x.credit)
                        l=L(draft_id=new.id,client_id=new.client_id,line_no=i,account_code=x.account_code,account_name=x.account_name,
                            description=x.description,cost_center=x.cost_center,
                            branch=x.branch,department=x.department,project=x.project,debit=debit,
                            credit=credit,created_by=r.created_by)
                        rows.append(l);s.add(l)
                    new.total_debit=sum((l.debit for l in rows),Decimal(0));new.total_credit=sum((l.credit for l in rows),Decimal(0))
                    errors=db._validasi_posting_je_draft(s,new,rows)
                    if errors: raise ValueError(" ".join(errors))
                    s.flush() # lines inserted before marking posted
                    if rev:
                        new.status="posted";new.posting_date=due;new.posted_at=datetime.now(timezone.utc)
                        new.approved_by_name="System (approved source)";new.posted_by=None
                    db._log_je(s,new,"Posted" if rev else "Created",f"Automated {r.kind} of {d.je_number} on {due}.","System",None)
                    r.next_date=next_month(due,r.day_of_month);r.enabled=not rev and r.next_date<=r.end_date;r.error=None
                    s.commit()
                except Exception as exc:
                    s.rollback()
                    fresh=s.query(db.JeSchedule).filter_by(id=ident).with_for_update().first()
                    if fresh and fresh.next_date==due:
                        fresh.error=(str(exc)[:1000] if isinstance(exc, ValueError) else "Database error; scheduler will retry. Check server log.");s.commit()
                        if not isinstance(exc,ValueError):
                            import logging
                            logging.getLogger(__name__).exception("Journal schedule failed: %s",ident)
                    break
