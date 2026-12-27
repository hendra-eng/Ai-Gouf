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
from statistics import median
from .je_policy import next_month, signature, reversal_amounts, independent_approval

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

def drafts_access(session, ids, user, minimum=1):
    """draft_access for many journals: one query, access checked once per company."""
    ids = list(dict.fromkeys(str(i) for i in ids))
    found = {d.id: d for d in session.query(D).filter(D.id.in_(ids), D.deleted_at.is_(None)).all()}
    if len(found) != len(ids):
        raise HTTPException(404, "Journal not found.")
    for company in {d.management_client_id for d in found.values()}:
        require_company(user, company, minimum, session)
    return [found[i] for i in ids]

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
    return warnings_for_many(session, [d], {d.id: lines}).get(d.id, [])

def warnings_for_many(session, drafts, lines_by_draft, batch=()):
    """Explainable, deterministic anomaly detection, scoped to company/currency. {draft id: warnings}.

    History is read once for the whole batch. Journals of one uploaded file are never duplicates of each other: the file
    lists them as separate transactions. `batch` = every journal the user is posting together; the ones already posted by an
    earlier part of the same batch are not "history" yet, so the result does not depend on how the batch is split."""
    out = {}
    batch = {str(x) for x in batch}
    companies = {}
    for d in drafts:
        if d.management_client_id:
            companies.setdefault(d.management_client_id, []).append(d)
    for company, group in companies.items():
        first, last = min(d.entry_date for d in group) - timedelta(days=365), max(d.entry_date for d in group)
        history = session.query(D.id, D.je_number, D.entry_date, D.total_debit, D.currency, D.status, D.source_type, D.adjustment_category, D.source_reference).filter(
            D.management_client_id == company, D.deleted_at.is_(None), D.entry_date >= first, D.entry_date <= last,
            D.status.in_(["posted", "approved", "draft", "pending"])).order_by(D.entry_date, D.je_number).all()
        by_amount, by_ref, comparable = {}, {}, {}
        for h in history:
            by_amount.setdefault((h.currency, Decimal(h.total_debit or 0)), []).append(h)
            if h.source_reference:
                by_ref.setdefault((h.currency, h.source_reference), []).append(h)
            if h.status == "posted" and h.id not in batch:
                comparable.setdefault((h.currency, h.source_type, h.adjustment_category), []).append(h)
        F, R = db.JournalEntrySourceFile, db.JournalEntrySourceRow
        files = session.query(F.id, F.file_name).filter(F.management_client_id == company).all()
        file_names = {name[:100] for _, name in files}
        file_of = dict(session.query(R.draft_id, R.source_file_id).filter(R.source_file_id.in_([i for i, _ in files]), R.draft_id.isnot(None)).all()) if files else {}
        picked = {}
        for d in group:
            amount = sum((Decimal(x.debit or 0) for x in lines_by_draft.get(d.id, [])), Decimal(0))
            # The name of an uploaded file is shared by all of its journals, so it says nothing about duplicates.
            ref = d.source_reference if d.source_reference and d.source_reference not in file_names else None
            found = {h.id: h for h in (by_ref.get((d.currency, ref), []) if ref else [])}
            found.update({h.id: h for h in by_amount.get((d.currency, amount), []) if abs((d.entry_date - h.entry_date).days) <= 7})
            own = file_of.get(d.id)
            picked[d.id] = (amount, ref, [h for h in found.values() if h.id != d.id and d.entry_date - timedelta(days=365) <= h.entry_date <= d.entry_date and not (own and file_of.get(h.id) == own)][:50])
        other = {h.id for _, ref, hs in picked.values() for h in hs if not (ref and h.source_reference == ref)}
        signatures = {}
        for n in range(0, len(other), 1000):
            for l in session.query(L.draft_id, L.account_code, L.debit, L.credit).filter(L.draft_id.in_(sorted(other)[n:n+1000]), L.deleted_at.is_(None)).all():
                signatures.setdefault(l.draft_id, []).append(l)
        signatures = {i: signature(ls) for i, ls in signatures.items()}
        accounts = {}
        if any(len(v) >= 5 for v in comparable.values()):
            for cur, kind, cat, code, day in session.query(D.currency, D.source_type, D.adjustment_category, L.account_code, D.entry_date).join(L, L.draft_id == D.id).filter(
                    D.management_client_id == company, D.deleted_at.is_(None), D.status == "posted", D.entry_date >= first, D.entry_date <= last, L.deleted_at.is_(None),
                    *([D.id.notin_(sorted(batch))] if batch else [])).distinct().all():
                accounts.setdefault((cur, kind, cat), {}).setdefault(code, []).append(day)
        bases = {}
        for d in group:
            lines = lines_by_draft.get(d.id, [])
            amount, ref, hs = picked[d.id]
            sig = signature(lines)
            flags = []
            for h in hs:
                same_ref = bool(ref and h.source_reference == ref)
                if same_ref or signatures.get(h.id) == sig:
                    flags.append(f"Possible duplicate: {h.je_number} ({h.entry_date}); {'same reference' if same_ref else 'same accounts and amounts'}.")
                    if len(flags) >= 5: break
            kind = (d.currency, d.source_type, d.adjustment_category)
            start = d.entry_date - timedelta(days=365)
            key = (kind, d.entry_date)
            if key not in bases:
                posted = [h for h in comparable.get(kind, []) if start <= h.entry_date <= d.entry_date]
                amounts = [Decimal(h.total_debit or 0) for h in posted if h.total_debit and h.total_debit > 0]
                bases[key] = (len(posted), len(amounts), median(amounts) if len(amounts) >= 5 else None)
            n_posted, n_amounts, base = bases[key]
            if n_posted >= 5:
                if base and amount > 3 * base:
                    flags.append(f"Unusual amount: {amount:,.2f} exceeds 3× historical median {base:,.2f} ({n_amounts} comparable journals).")
                seen = accounts.get(kind, {})
                unusual = sorted({l.account_code for l in lines if not any(start <= day <= d.entry_date for day in seen.get(l.account_code, ()))})
                if unusual:
                    flags.append("Unusual accounts for this journal type: " + ", ".join(unusual))
            if flags:
                out[d.id] = flags
    return out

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
    draft_ids: list[UUID] = Field(min_length=1,max_length=200000)

@router.post("/check")
def check(payload: CheckIn, user=Depends(_require_level_v1(3))):
    result = []
    with db.SessionLocal() as s:
        drafts = drafts_access(s,payload.draft_ids,user)
        lines = {}
        for l in s.query(L.draft_id, L.account_code, L.debit, L.credit).filter(L.draft_id.in_([d.id for d in drafts]), L.deleted_at.is_(None)).order_by(L.line_no).all():
            lines.setdefault(l.draft_id,[]).append(l)
        flags = warnings_for_many(s,drafts,lines,payload.draft_ids)
        result = [dict(id=d.id, je_number=d.je_number, warnings=flags[d.id]) for d in drafts if flags.get(d.id)]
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
        from .duplicate_guard import DataGanda, PESAN, lampiran_sama
        if lampiran_sama(data, (x for (x,) in s.query(db.JeAttachment.content).filter_by(draft_id=d.id,size=len(data)).all())):
            raise DataGanda(f"{PESAN} This file is already attached to {d.je_number}.")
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
                            description=x.description,party=x.party,cost_center=x.cost_center,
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
