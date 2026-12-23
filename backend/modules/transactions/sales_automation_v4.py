"""Duplicate and monthly draft invoice automation using existing AR invoice creation."""
from .final_access import require_company
import logging
from datetime import date,timedelta
from uuid import UUID,uuid4
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
import db_client as db
from ..finance import receivables_ar_v1 as ar
from ..auth.v1 import get_current_user_v1
from ..auth.core import role_level
from ..management.clients_v1 import _require_level_v1
from ..api_response import sukses
from .advanced_models import SalesSchedule,SalesScheduleRun,TransactionAudit
from .advanced_v1 import get_resource
from .advanced_policy import next_occurrence
from .je_controls import company_access,lock_reason,today
from .bank_cash_helpers import _kunci_klien,_Gagal
router=APIRouter(prefix="/api/v1/transactions/advanced/sales",tags=["sales-automation"])
logger=logging.getLogger(__name__)

def snapshot(s,cid,ident):
    inv=get_resource(s,cid,"sales",ident,True)
    if inv.currency!="IDR" or inv.pph or inv.is_opening_balance or inv.gross_amount<=0:
        raise HTTPException(422,"Only positive IDR invoices without withholding are supported by this automation.")
    det=s.query(db.SalesInvoiceDetail).filter_by(invoice_id=inv.id,client_id=cid).first()
    rows=s.query(db.SalesInvoiceLine).filter_by(invoice_id=inv.id).order_by(db.SalesInvoiceLine.line_no).all()
    if not det or not rows:raise HTTPException(422,"This invoice has no item detail. Create a new invoice from the normal form.")
    if not inv.cabang or not inv.term_of_payment:raise HTTPException(422,"Source invoice requires branch and terms.")
    return inv,dict(client_id=cid,currency="IDR",payment_terms=inv.term_of_payment,branch=inv.cabang,project=inv.project_name,
        customer_id=str(det.customer_id) if det.customer_id else None,customer_name=inv.customer_name,customer_npwp=inv.customer_npwp,
        billing_address=det.billing_address,tax_type=det.tax_type,tax_inclusive=det.tax_inclusive,notes=(inv.description or "")[:500],
        due_days=max((inv.due_date-inv.invoice_date).days,0) if inv.due_date else None,
        lines=[dict(product_name=l.product_name,description=l.description,quantity=float(l.quantity),unit=l.unit,unit_price=float(l.unit_price),
                    discount_type=l.discount_type,discount_value=float(l.discount_value),tax_code=l.tax_code) for l in rows])

def new_invoice(s,cid,template,due,number,user):
    locked=lock_reason(s,cid,due)
    if locked:raise ValueError(locked)
    data=dict(template)
    days=data.pop("due_days",None)
    data.update(invoice_date=due,invoice_no=number,due_date=due+timedelta(days=days) if days is not None else None,submit=False)
    req=ar.InvoiceEntryRequest(**data)
    return ar._simpan_invoice(s,cid,req,user)

class DuplicateIn(BaseModel):
    management_client_id:UUID
    source_id:UUID
    invoice_date:date
@router.post("/duplicate")
def duplicate(p:DuplicateIn,user=Depends(_require_level_v1(3))):
    cid=str(p.management_client_id);level=require_company(user,cid,3)
    with db.SessionLocal() as s:
        _kunci_klien(s,cid)
        source,data=snapshot(s,cid,p.source_id)
        db.je_company_lock(s,cid)
        if str(source.posting_status).lower() not in {"draft","review","approved","posted","partial","paid"}:raise HTTPException(409,"Source status not eligible.")
        try: inv=new_invoice(s,cid,data,p.invoice_date,"DUP-"+uuid4().hex,user)
        except (ValueError,_Gagal) as e:raise HTTPException(422,str(e))
        s.add(TransactionAudit(client_id=cid,module="sales",resource_id=inv.id,event="DUPLICATE_DRAFT",after={"source_invoice":str(source.id)},actor_id=user["id"]))
        s.commit()
        return sukses(data={"id":inv.id,"number":inv.invoice_no})

class ScheduleIn(BaseModel):
    management_client_id:UUID
    source_id:UUID
    name:str=Field(min_length=1,max_length=150)
    start:date
    end:date
@router.post("/schedules")
def create_schedule(p:ScheduleIn,user=Depends(_require_level_v1(3))):
    cid=str(p.management_client_id);level=require_company(user,cid,3)
    with db.SessionLocal() as s:
        _kunci_klien(s,cid)
        inv,data=snapshot(s,cid,p.source_id)
        if inv.posting_status.lower() not in {"posted","partial","paid"} or p.start<=inv.invoice_date or p.end<p.start or p.end>p.start+timedelta(days=3660):
            raise HTTPException(422,"Choose a posted source, a later start and an end within ten years.")
        if s.query(SalesSchedule).filter_by(client_id=cid,source_id=inv.id).first():raise HTTPException(409,"This source already has a schedule.")
        r=SalesSchedule(client_id=cid,source_id=inv.id,name=p.name,next_date=p.start,end_date=p.end,day_of_month=p.start.day,enabled=True,snapshot=data,created_by=user["id"],created_by_name=user.get("nama"))
        s.add(r);s.flush();s.commit()
        return sukses(data={"id":r.id})
@router.get("/schedules")
def schedules(management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    with db.SessionLocal() as s:
        rows=s.query(SalesSchedule,db.SalesInvoice.invoice_no).join(db.SalesInvoice,db.SalesInvoice.id==SalesSchedule.source_id).filter(SalesSchedule.client_id==cid).order_by(SalesSchedule.next_date).all()
        return sukses(data=[dict(id=r.id,name=r.name,source=n,next_date=r.next_date,end_date=r.end_date,enabled=r.enabled,error=r.error) for r,n in rows])
@router.get("/schedules/{ident}/runs")
def runs(ident:UUID,management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    with db.SessionLocal() as s:
        rows=s.query(SalesScheduleRun,db.SalesInvoice.invoice_no).join(SalesSchedule,SalesSchedule.id==SalesScheduleRun.schedule_id).join(db.SalesInvoice,db.SalesInvoice.id==SalesScheduleRun.invoice_id).filter(SalesSchedule.client_id==cid,SalesSchedule.id==str(ident)).order_by(SalesScheduleRun.due_date.desc()).limit(100).all()
        return sukses(data=[dict(due_date=r.due_date,invoice_id=r.invoice_id,number=n) for r,n in rows])
class ToggleIn(BaseModel):
    management_client_id:UUID
    enabled:bool
@router.put("/schedules/{ident}")
def toggle(ident:UUID,p:ToggleIn,user=Depends(_require_level_v1(4))):
    cid=str(p.management_client_id);level=require_company(user,cid,4)
    with db.SessionLocal() as s:
        x=s.query(SalesSchedule).filter_by(client_id=cid,id=str(ident)).with_for_update().first()
        if not x:raise HTTPException(404,"Schedule not found.")
        if p.enabled and x.next_date>x.end_date:raise HTTPException(409,"Schedule completed.")
        x.enabled=p.enabled;s.commit()
        return sukses(data={"id":ident,"enabled":p.enabled})

def run_due():
    with db.SessionLocal() as s:
        ids=[x[0] for x in s.query(SalesSchedule.id).filter(SalesSchedule.enabled.is_(True),SalesSchedule.next_date<=today()).order_by(SalesSchedule.next_date).limit(100).all()]
    for ident in ids:
        with db.SessionLocal() as s:
            r=s.query(SalesSchedule).filter_by(id=ident).with_for_update(skip_locked=True).first()
            if not r or not r.enabled or r.next_date>today():continue
            due=r.next_date
            try:
                if due>r.end_date:r.enabled=False;s.commit();continue
                _kunci_klien(s,r.client_id)
                db.je_company_lock(s,r.client_id)
                user=db.get_user_by_id(r.created_by)
                if not user or not user.get("aktif") or role_level(user.get("role"))<3 or not db.user_has_client_access(user["id"],r.client_id,user.get("role")):raise ValueError("Schedule creator no longer has company input access.")
                source=get_resource(s,r.client_id,"sales",r.source_id)
                if source.posting_status.lower() not in {"posted","partial","paid"}:raise ValueError("Source invoice is no longer posted.")
                if not s.query(SalesScheduleRun).filter_by(schedule_id=r.id,due_date=due).first():
                    db.set_journal_voucher_origin(s, "AUT")
                    inv=new_invoice(s,r.client_id,r.snapshot,due,f"RS-{r.id}-{due:%Y%m%d}",user)
                    s.add(SalesScheduleRun(schedule_id=r.id,due_date=due,invoice_id=inv.id))
                    s.add(TransactionAudit(client_id=r.client_id,module="sales",resource_id=inv.id,event="RECURRING_DRAFT",after={"source_invoice":str(r.source_id),"schedule":str(r.id),"date":due.isoformat()},actor_id=r.created_by))
                r.next_date=next_occurrence(due,r.day_of_month);r.enabled=r.next_date<=r.end_date;r.error=None;s.commit()
            except Exception as e:
                s.rollback();fresh=s.query(SalesSchedule).filter_by(id=ident).with_for_update().first()
                if fresh and fresh.next_date==due:
                    fresh.error=str(e)[:1000] if isinstance(e,(ValueError,HTTPException,_Gagal)) else "Database error; check server log. Schedule will retry."
                    s.commit()
                logger.exception("Sales recurring draft failed: %s",ident)
