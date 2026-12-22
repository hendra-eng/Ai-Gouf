"""V5 read-only official ledger checks, correction review workflow and mapping hints."""
from .final_access import require_company
from datetime import date
from calendar import monthrange
from decimal import Decimal
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
import db_client as db
from ..auth.v1 import get_current_user_v1
from ..management.clients_v1 import _require_level_v1
from ..api_response import sukses
from ..financial_statements.general_ledger_v1 import susun_general_ledger
from ..financial_statements.trial_balance_core import susun_trial_balance
from .je_controls import company_access, lock_reason
from .advanced_v1 import records, get_resource, utcnow
from .advanced_models import TransactionAudit
from .integrity_models import CorrectionRequest
from .integrity_policy import analyze_rows, compare_activity, money, rank_accounts, duplicate_signatures

router=APIRouter(prefix="/api/v1/transactions/advanced/integrity",tags=["transaction-integrity"])

@router.get("/check")
def check(management_client_id:UUID,year:int=Query(...,ge=1900,le=9998),month:int=Query(...,ge=1,le=12),user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    start=date(year,1,1);end=date(year,month,monthrange(year,month)[1])
    with db.SessionLocal() as s:
        # Common database snapshot so a concurrent posting cannot cause spurious reconciliation errors.
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        rows=db.ambil_baris_jurnal_posted_transaksi(management_client_id=cid,sampai_tanggal=end,termasuk_penutup=True,session_override=s)
        C=db.ManagementClientCoa
        coa=[{k:getattr(x,k) for k in ("acc_no","account_name","account_classification","account_head","normal_balance","is_active")} for x in s.query(C).filter(C.client_id==cid,C.deleted_at.is_(None)).all()]
        period=[r for r in rows if r["tanggal"] and start<=r["tanggal"]<=end]
        journals,modules,issues=analyze_rows(period,{x["acc_no"] for x in coa})
        # TB intentionally omits current-year closing; compare with a GL on exactly that basis.
        comparable=[r for r in rows if not (r["sumber"]=="year_end_closing" and r["tanggal"]>=start)]
        gl=susun_general_ledger(comparable,coa,start,end,"all")
        tb=susun_trial_balance(comparable,coa,year,month,"all")
        differences=compare_activity(gl,tb)
        duplicates=duplicate_signatures(period)
        r=records(cid)
        source=s.execute(select(r).where(r.c.module!="bank-feed",r.c.status.in_(["posted","partial","paid","reversed"]),r.c.day>=start,r.c.day<=end)).mappings().all()
        prefix={"sales":"sales","purchase":"purchase","bank-cash":"cash_bank","journal-entry":"je","other":"other"}
        missing=[]
        for x in source:
            key=prefix[x["module"]]+":"+str(x["id"])
            j=journals.get(key)
            if not j:
                missing.append(dict(module=x["module"],id=x["id"],number=x["number"],reason="Posted source has no ledger lines"))
            elif x["module"] in ("sales","purchase","journal-entry","other") and j["debit"]!=money(x["amount"]):
                missing.append(dict(module=x["module"],id=x["id"],number=x["number"],reason="Posted source total differs from ledger debit"))
        # Sales legacy fallback mapping can be changed by configuration; surface as review risk rather than silently fixing.
        S,A=db.SalesInvoice,db.SalesAccountMapping
        unmapped=s.query(S.id,S.invoice_no).outerjoin(A,(A.invoice_id==S.id)&A.deleted_at.is_(None)).filter(S.management_client_id==cid,S.deleted_at.is_(None),S.is_opening_balance.is_(False),func.lower(S.posting_status).in_(["posted","partial","paid"]),S.invoice_date>=start,S.invoice_date<=end,A.id.is_(None)).all()
        for ident,no in unmapped:missing.append(dict(module="sales",id=ident,number=no,reason="Posted invoice depends on fallback account mapping"))
        return sukses(data=dict(start=start,end=end,module_totals=modules,journal_count=len(journals),issue_count=len(issues),issues=issues[:200],source_issue_count=len(missing),source_issues=missing[:200],activity_difference_count=len(differences),activity_differences=differences[:200],tb_balance=tb["balance_check"],tb_control=tb["totals"]["control_ytd"],closing_lines=sum(r["sumber"]=="year_end_closing" for r in period),duplicate_group_count=len(duplicates),duplicate_groups=[g[:20] for g in duplicates[:100]]))

class CorrectionIn(BaseModel):
    management_client_id:UUID
    source_module:Literal["sales","purchase"]
    source_id:UUID
    kind:Literal["credit_note","debit_note","return","other_correction"]
    requested_date:date
    amount:Decimal=Field(gt=0,max_digits=24,decimal_places=2)
    reason:str=Field(min_length=5,max_length=2000)

def correction_dict(row):
    return {k:getattr(row,k) for k in ("id","source_module","source_id","source_number","kind","requested_date","amount","reason","status","created_by","created_at","reviewed_by","reviewed_at","review_note","resolution_ref")}

def log(s,cid,row,event,user,after):
    s.add(TransactionAudit(client_id=cid,module=row.source_module,resource_id=row.source_id,event=event,after={"request_id":str(row.id),**after},actor_id=user["id"]))

@router.get("/corrections")
def corrections(management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    with db.SessionLocal() as s:
        return sukses(data=[correction_dict(x) for x in s.query(CorrectionRequest).filter_by(client_id=cid).order_by(CorrectionRequest.created_at.desc()).limit(200).all()])

@router.post("/corrections")
def create_correction(p:CorrectionIn,user=Depends(_require_level_v1(3))):
    cid=str(p.management_client_id);level=require_company(user,cid,3)
    with db.SessionLocal() as s:
        obj=get_resource(s,cid,p.source_module,p.source_id,True)
        status=obj.posting_status if p.source_module=="sales" else obj.status
        day=obj.invoice_date if p.source_module=="sales" else obj.purchase_date
        if str(status).lower() not in ("posted","partial","paid") or not day or p.requested_date<day:raise HTTPException(422,"Choose a posted source and a correction date on or after the source date.")
        db.je_company_lock(s,cid)
        reason=lock_reason(s,cid,p.requested_date)
        if reason:raise HTTPException(409,reason)
        x=CorrectionRequest(client_id=cid,source_module=p.source_module,source_id=obj.id,source_number=obj.invoice_no if p.source_module=="sales" else obj.purchase_no,kind=p.kind,requested_date=p.requested_date,amount=p.amount,reason=p.reason.strip(),created_by=user["id"],status="open")
        if len(x.reason)<5:raise HTTPException(422,"Explain the correction.")
        s.add(x);s.flush();log(s,cid,x,"CORRECTION_REQUEST",user,{"kind":x.kind,"amount":str(x.amount)});s.commit()
        return sukses(data=correction_dict(x))

class ReviewIn(BaseModel):
    management_client_id:UUID
    action:Literal["approve","reject","record_handled"]
    note:str=Field(min_length=5,max_length=2000)
    resolution_ref:str|None=Field(None,max_length=500)

@router.put("/corrections/{ident}")
def review_correction(ident:UUID,p:ReviewIn,user=Depends(_require_level_v1(4))):
    cid=str(p.management_client_id);level=require_company(user,cid,4)
    with db.SessionLocal() as s:
        x=s.query(CorrectionRequest).filter_by(id=str(ident),client_id=cid).with_for_update().first()
        if not x:raise HTTPException(404,"Correction request not found.")
        if str(x.created_by)==str(user["id"]):raise HTTPException(403,"Another user must review a correction request.")
        if len(p.note.strip())<5:raise HTTPException(422,"Enter a review note.")
        if p.action in ("approve","reject") and x.status=="open":
            x.status="approved" if p.action=="approve" else "rejected"
        elif p.action=="record_handled" and x.status=="approved" and (p.resolution_ref or "").strip():
            x.status="handled";x.resolution_ref=p.resolution_ref.strip()
        else:raise HTTPException(409,"Invalid transition or missing resolution reference.")
        x.reviewed_by=user["id"];x.reviewed_at=utcnow();x.review_note=p.note.strip()
        log(s,cid,x,"CORRECTION_"+x.status.upper(),user,{"note":x.review_note,"resolution_ref":x.resolution_ref})
        s.commit();return sukses(data=correction_dict(x))

@router.get("/vendor-suggestions")
def vendor_suggestions(management_client_id:UUID,vendor:str=Query(...,min_length=1,max_length=255),user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    P,L,C=db.PurchaseTransaction,db.PurchaseTransactionLine,db.ManagementClientCoa
    with db.SessionLocal() as s:
        ids=[x[0] for x in s.query(P.id).filter(P.management_client_id==cid,P.deleted_at.is_(None),P.is_opening_balance.is_(False),func.lower(P.status)=="posted",func.lower(func.trim(P.vendor_name))==vendor.strip().lower()).order_by(P.purchase_date.desc().nulls_last()).limit(100).all()]
        votes=s.query(L.transaction_id,L.account_code).filter(L.transaction_id.in_(ids),L.deleted_at.is_(None)).all()
        _,ranking=rank_accounts(votes)
        names=dict(s.query(C.acc_no,C.account_name).filter(C.client_id==cid,C.deleted_at.is_(None),C.is_active.is_(True)).all())
        return sukses(data={"sample_size":len(ids),"suggestions":[dict(code=c,name=names[c],count=n,share=round(n*100/max(1,len(ids)))) for c,n in ranking if c in names][:8]})
