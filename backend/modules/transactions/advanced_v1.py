"""V4 company-scoped workbench. Existing transaction tables remain the accounting source."""
from .final_access import require_company
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID
from typing import Literal, Optional
import json
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, union_all, literal, cast, String, Numeric, func, or_, and_
from sqlalchemy.dialects.postgresql import insert
import db_client as db
from ..auth.v1 import get_current_user_v1
from ..auth.core import role_level
from ..management.clients_v1 import _require_level_v1
from ..api_response import sukses
from .je_controls import company_access, lock_reason, today
from .advanced_models import WorkspacePreference, JournalLayout, EvidencePolicy, TransactionLink, ClosingCheck, TransactionAudit
from .advanced_policy import REVIEW, READY, ISSUES, POSTED, duplicate_reason, canonical_pair, cash_match
from .bank_cash_helpers import _kunci_klien, _jenis_kas

router=APIRouter(prefix="/api/v1/transactions/advanced",tags=["transaction-advanced"])
S,P,B,J,O,M=db.SalesInvoice,db.PurchaseTransaction,db.BankCashTransaction,db.JournalEntryDraft,db.OtherTransaction,db.BankCashMutation
C=db.ManagementClientCoa
STATUS_CANCELLED={"cancelled","void","rejected","reversed"}
MODULES={"sales":S,"purchase":P,"bank-cash":B,"journal-entry":J,"other":O,"bank-feed":M}
MODULE = Literal["sales","purchase","bank-cash","journal-entry","other","bank-feed"]

def utcnow(): return datetime.now(timezone.utc)
def owner(model):
    return model.management_client_id if model in (S,P,J) else model.client_id

def get_resource(s,cid,module,ident,lock=False):
    model=MODULES.get(module)
    if not model: raise HTTPException(422,"Invalid module.")
    q=s.query(model).filter(model.id==str(ident),owner(model)==cid,model.deleted_at.is_(None))
    if model in (S,P): q=q.filter(model.is_opening_balance.is_(False))
    row=(q.with_for_update() if lock else q).first()
    if not row: raise HTTPException(404,"Transaction not found in this company.")
    return row

def records(cid):
    def one(module, model, day, number, reference, party, desc, amount, currency,status,*extra):
        return select(literal(module).label("module"),model.id.label("id"),day.label("day"),
            cast(number,String).label("number"),cast(reference,String).label("reference"),
            cast(party,String).label("party"),cast(desc,String).label("description"),
            cast(amount,Numeric(24,2)).label("amount"),cast(currency,String).label("currency"),
            func.lower(func.trim(status)).label("status"),
            cast(model.journal_voucher_no if model is not M else literal(None),String).label("journal_voucher_no"),
            cast(model.reversal_voucher_no if model is not M else literal(None),String).label("reversal_voucher_no")).where(owner(model)==cid,model.deleted_at.is_(None),*extra)
    empty=literal(""); idr=literal("IDR")
    return union_all(
        one("sales",S,S.invoice_date,S.invoice_no,S.invoice_no,S.customer_name,S.description,S.gross_amount,idr,S.posting_status,S.is_opening_balance.is_(False)),
        one("purchase",P,P.purchase_date,P.purchase_no,P.invoice_number,P.vendor_name,P.description,P.total,idr,P.status,P.is_opening_balance.is_(False)),
        one("bank-cash",B,B.tx_date,B.tx_number,B.reference,B.counterparty,B.description,B.amount,idr,B.status),
        one("journal-entry",J,J.entry_date,J.je_number,J.source_reference,empty,J.description,J.total_debit,J.currency,J.status),
        one("other",O,O.journal_date,O.journal_no,O.reference_no,O.counterparty,O.description,O.total_debit,idr,O.status),
        one("bank-feed",M,M.mutation_date,cast(M.id,String),M.reference,empty,M.description,M.credit-M.debit,idr,M.status)
    ).subquery("tx_records")

def escape_like(s): return s.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")
def dictrow(row): return dict(row._mapping)
def get_record(s,cid,module,ident):
    r=records(cid)
    row=s.execute(select(r).where(r.c.module==module,r.c.id==str(ident))).first()
    if not row: raise HTTPException(404,"Transaction not found.")
    return dictrow(row)

@router.get("/search")
def search(management_client_id:UUID, q:str=Query("",max_length=150), module:Optional[MODULE]=None,
           bucket:Literal["all","unposted","review","ready","issues","posted","unmatched"]="all",
           start:Optional[date]=None,end:Optional[date]=None, page:int=Query(1,ge=1,le=100000),
           page_size:int=Query(30,ge=10,le=100),user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    if start and end and start>end: raise HTTPException(422,"Invalid date range.")
    r=records(cid); cond=[]
    if module: cond.append(r.c.module==module)
    if start: cond.append(r.c.day>=start)
    if end: cond.append(r.c.day<=end)
    groups={"review":REVIEW,"ready":READY,"issues":ISSUES,"posted":POSTED,"unmatched":{"unmatched"}}
    if bucket=="unposted":  # dihitung sama dengan daftar "not posted" di Trial Balance (tb_cocok)
        cond+=[r.c.module!="bank-feed",r.c.status.not_in(POSTED|set(db._STATUS_DIKECUALIKAN_GL)|{"reversed"})]
    elif bucket!="all": cond.append(r.c.status.in_(groups[bucket]))
    if q.strip():
        needle="%"+escape_like(q.strip())+"%"
        cond.append(or_(*(col.ilike(needle,escape="\\") for col in (r.c.number,r.c.reference,r.c.party,r.c.description,r.c.journal_voucher_no,r.c.reversal_voucher_no))))
    with db.SessionLocal() as s:
        total=s.execute(select(func.count()).select_from(r).where(*cond)).scalar_one()
        rows=s.execute(select(r).where(*cond).order_by(r.c.day.desc().nulls_last(),r.c.module,r.c.id).limit(page_size).offset((page-1)*page_size)).all()
        return sukses(data={"rows":[dictrow(x) for x in rows],"total":total,"page":page,"page_size":page_size})

def link_dict(x):
    return {k:getattr(x,k) for k in ("id","left_module","left_id","right_module","right_id","kind","reason","created_at","created_by","removed_at")}

def relation_ids(s,cid,module,ident):
    """Read authoritative settlement FK relations, including reversed status (not active settlement)."""
    L=db.BankCashTransactionLine
    if module in ("sales","purchase"):
        key=L.sales_invoice_id if module=="sales" else L.purchase_transaction_id
        txs=s.query(B.id,B.tx_number,B.tx_date,B.status,L.debit,L.credit,B.journal_voucher_no,B.reversal_voucher_no).join(L,L.transaction_id==B.id).filter(B.client_id==cid,B.deleted_at.is_(None),key==str(ident)).all()
        return [dict(module="bank-cash",id=x.id,number=x.tx_number,day=x.tx_date,status=x.status,amount=abs(x.debit-x.credit),kind="settlement allocation",journal_voucher_no=x.journal_voucher_no,reversal_voucher_no=x.reversal_voucher_no) for x in txs]
    if module=="bank-cash":
        result=[]
        for l in s.query(L).filter(L.transaction_id==str(ident)).all():
            mod,i=("sales",l.sales_invoice_id) if l.sales_invoice_id else ("purchase",l.purchase_transaction_id)
            if not i: continue
            try: row=get_record(s,cid,mod,i)
            except HTTPException: continue
            result.append({**row,"amount":abs(l.debit-l.credit),"kind":"settlement allocation"})
        for m in s.query(M).filter(M.client_id==cid,M.transaction_id==str(ident),M.deleted_at.is_(None)).all():
            result.append(dict(module="bank-feed",id=m.id,number=m.reference or str(m.id),day=m.mutation_date,status=m.status,amount=m.credit-m.debit,kind="bank movement"))
        return result
    if module=="bank-feed":
        m=get_resource(s,cid,module,ident)
        if m.transaction_id:
            try: return [{**get_record(s,cid,"bank-cash",m.transaction_id),"kind":"bank movement"}]
            except HTTPException: return []
    return []

def candidates(s,cid,row,related):
    r=records(cid); refs=[str(row.get(k)).strip().lower() for k in ("number","reference") if row.get(k)]
    same_ref=or_(func.lower(func.trim(r.c.number)).in_(refs),func.lower(func.trim(r.c.reference)).in_(refs))
    close=and_(r.c.day>=row["day"]-timedelta(days=7),r.c.day<=row["day"]+timedelta(days=7)) if row["day"] else literal(False)
    party=func.lower(func.trim(r.c.party))==str(row.get("party") or "").strip().lower()
    rows=s.execute(select(r).where(r.c.currency==row["currency"],~r.c.status.in_(STATUS_CANCELLED),
      or_(same_ref,and_(close,r.c.module==row["module"],party,r.c.amount==row["amount"])),
      ~and_(r.c.module==row["module"],r.c.id==row["id"])).order_by(r.c.day.desc()).limit(100)).all()
    ans=[]
    for item in rows:
        v=dictrow(item)
        if (v["module"],str(v["id"])) in related: continue
        reason=duplicate_reason(row,v)
        if reason: ans.append({**v,"reason":reason})
    return ans[:30]

@router.get("/detail/{module}/{ident}")
def detail(module:MODULE,ident:UUID,management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    with db.SessionLocal() as s:
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        obj=get_resource(s,cid,module,ident)
        row=get_record(s,cid,module,ident)
        rel=relation_ids(s,cid,module,ident)
        links=s.query(TransactionLink).filter(TransactionLink.client_id==cid,TransactionLink.removed_at.is_(None),
            or_(and_(TransactionLink.left_module==module,TransactionLink.left_id==str(ident)),and_(TransactionLink.right_module==module,TransactionLink.right_id==str(ident)))).all()
        known={(v["module"],str(v["id"])) for v in rel}
        ldata=[]
        for x in links:
            a=(x.right_module,x.right_id) if x.left_module==module and str(x.left_id)==str(ident) else (x.left_module,x.left_id)
            known.add((a[0],str(a[1])))
            try: target=get_record(s,cid,*a)
            except HTTPException: target={"module":a[0],"id":a[1],"number":"Removed or inaccessible","status":"unavailable"}
            ldata.append({**link_dict(x),"target":target})
        logs=s.query(TransactionAudit).filter_by(client_id=cid,module=module,resource_id=str(ident)).order_by(TransactionAudit.created_at.desc()).limit(50).all()
        header={k:getattr(obj,k,None) for k in ("created_at","edited_at","posted_at","approved_at","paid_amount","outstanding_amount","due_date","payment_status","reconcile_status")}
        effective=None
        if (module=="sales" and row["status"] in {"posted","partial","paid"}) or (module=="purchase" and row["status"]=="posted" and (obj.payment_status or "").lower()!="non_cash"):
            from . import bank_cash_willi as bc
            col="sales_invoice_id" if module=="sales" else "purchase_transaction_id"
            allocation=bc._alokasi_aktif(s,cid,col,[str(ident)]).get(str(ident),{})
            fx=bc._alokasi_asing(s,cid,col,[str(ident)]).get(str(ident),{})
            invoice=(bc._invoice_sales_dict if module=="sales" else bc._invoice_purchase_dict)(obj,allocation,fx)
            effective={k:invoice[k] for k in ("original_total","adjustment","total","paid","in_process")}
            effective["outstanding"]=max(Decimal(str(invoice["total"]))-Decimal(str(invoice["paid"])),Decimal(0))
            effective["available"]=invoice["outstanding"]
            for k in ("paid_amount","outstanding_amount","payment_status"):
                # Keep cached header values labelled, not as an effective open-item balance.
                if header.get(k) is not None:header["native_cache_"+k]=header.pop(k)
        from .import_center_models import ImportTarget,ImportBatch
        origin=s.query(ImportTarget,ImportBatch.filename,ImportBatch.file_sha256).join(ImportBatch,ImportBatch.id==ImportTarget.batch_id).filter(ImportTarget.client_id==cid,ImportBatch.client_id==cid,ImportTarget.module==module,ImportTarget.resource_id==str(ident)).first()
        provenance=dict(batch_id=origin[0].batch_id,filename=origin[1],file_sha256=origin[2],row_numbers=origin[0].row_numbers) if origin else None
        return sukses(data={"record":row,"header":header,"effective_balance":effective,"import_origin":provenance,"relations":rel,"links":ldata,"candidates":candidates(s,cid,row,known),
          "audit":[dict(event=a.event,before=a.before,after=a.after,actor_id=a.actor_id,created_at=a.created_at) for a in logs]})

class LinkIn(BaseModel):
    management_client_id: UUID
    left_module: MODULE
    left_id: UUID
    right_module: MODULE
    right_id: UUID
    reason: str=Field(min_length=3,max_length=1000)

@router.post("/links")
def add_link(p:LinkIn,user=Depends(_require_level_v1(3))):
    cid=str(p.management_client_id); level=require_company(user,cid,3)
    a,b=canonical_pair(p.left_module,p.left_id,p.right_module,p.right_id)
    if a==b:raise HTTPException(422,"Cannot link a transaction to itself.")
    with db.SessionLocal() as s:
        db.je_company_lock(s,cid)
        get_resource(s,cid,*a);get_resource(s,cid,*b)
        if s.query(TransactionLink).filter_by(client_id=cid,left_module=a[0],left_id=a[1],right_module=b[0],right_id=b[1],removed_at=None).first():
            raise HTTPException(409,"These records are already linked.")
        x=TransactionLink(client_id=cid,left_module=a[0],left_id=a[1],right_module=b[0],right_id=b[1],kind="reference",reason=p.reason,created_by=user["id"])
        s.add(x);s.flush();s.commit()
        return sukses(data=link_dict(x))

def bank_movements(s,cid,m):
    coa=s.query(C).filter(C.id==m.bank_coa_id,C.client_id==cid,C.deleted_at.is_(None),C.is_active.is_(True)).first()
    if not coa or not _jenis_kas(coa): raise HTTPException(422,"An active cash/bank account is required.")
    # Only one bank-account line, signed direction + exact cents; no FX, no split or reversal.
    output=[]
    for mod,model,line,key,day,num in (
        ("journal-entry",J,db.JournalEntryDraftLine,db.JournalEntryDraftLine.draft_id,J.entry_date,J.je_number),
        ("other",O,db.OtherTransactionLine,db.OtherTransactionLine.journal_id,O.journal_date,O.journal_no)):
        cond=[owner(model)==cid,model.deleted_at.is_(None),model.status=="posted",model.currency=="IDR",day>=m.mutation_date-timedelta(days=7),day<=m.mutation_date+timedelta(days=7),line.account_code==coa.acc_no]
        if mod=="journal-entry": cond.extend([line.deleted_at.is_(None),model.reversal_of.is_(None),model.auto_reverse.is_(False)])
        rows=s.query(model.id,num,day,func.sum(line.debit),func.sum(line.credit),func.count(line.id)).join(line,key==model.id).filter(*cond).group_by(model.id,num,day).order_by(day.desc(),num).limit(500).all()
        for i,n,d,debit,credit,count in rows:
            if count!=1 or not cash_match(m.debit,m.credit,debit,credit): continue
            if mod=="journal-entry":
                reverse=s.query(J.id).filter(J.management_client_id==cid,J.reversal_of==n,J.deleted_at.is_(None),J.status!="rejected").first()
                if reverse: continue
            if s.query(TransactionLink.id).filter_by(client_id=cid,right_module=mod,right_id=str(i),bank_coa_id=m.bank_coa_id,kind="bank_reconciliation",removed_at=None).first(): continue
            output.append(dict(module=mod,id=i,number=n,day=d,amount=debit-credit,account=coa.acc_no))
    return sorted(output,key=lambda x:(abs((x["day"]-m.mutation_date).days),x["number"]))[:100]

@router.get("/bank-candidates/{ident}")
def bank_candidates(ident:UUID,management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    with db.SessionLocal() as s:
        m=get_resource(s,cid,"bank-feed",ident)
        if m.status!="unmatched":return sukses(data=[])
        return sukses(data=bank_movements(s,cid,m))

class BankLinkIn(BaseModel):
    management_client_id:UUID
    mutation_id:UUID
    target_module:Literal["journal-entry","other"]
    target_id:UUID
    reason:str=Field(min_length=3,max_length=1000)

@router.post("/bank-links")
def bank_link(p:BankLinkIn,user=Depends(_require_level_v1(4))):
    cid=str(p.management_client_id);level=require_company(user,cid,4)
    with db.SessionLocal() as s:
        _kunci_klien(s,cid)
        m=get_resource(s,cid,"bank-feed",p.mutation_id,True)
        obj=get_resource(s,cid,p.target_module,p.target_id,True)
        db.je_company_lock(s,cid)
        if m.status!="unmatched" or m.transaction_id:raise HTTPException(409,"Bank movement is already processed.")
        reason=lock_reason(s,cid,m.mutation_date,obj.entry_date if p.target_module=="journal-entry" else obj.journal_date)
        if reason:raise HTTPException(409,reason)
        if not any(x["module"]==p.target_module and str(x["id"])==str(p.target_id) for x in bank_movements(s,cid,m)):
            raise HTTPException(409,"Target no longer qualifies: match the posted bank account, exact amount, direction and date.")
        if s.query(TransactionLink).filter_by(client_id=cid,left_module="bank-feed",left_id=m.id,right_module=p.target_module,right_id=str(p.target_id),removed_at=None).first():
            raise HTTPException(409,"Remove the existing reference link before reconciling this pair.")
        # Existing bank reconciliation supports only matched Cash & Bank FK. Keep this row out of auto-match using
        # its supported ignored state with explicit marker and separately persisted, audited reconciliation.
        x=TransactionLink(client_id=cid,left_module="bank-feed",left_id=m.id,right_module=p.target_module,right_id=str(p.target_id),
                          bank_coa_id=m.bank_coa_id,kind="bank_reconciliation",reason=p.reason,created_by=user["id"])
        s.add(x);s.flush()
        m.status="ignored";m.ignore_reason="CROSS_MODULE_RECONCILED:"+str(x.id);m.auto_rule_skip=True;m.edited_at=utcnow();m.edited_by=user["id"]
        s.commit()
        return sukses(data=link_dict(x))

class RemoveLinkIn(BaseModel):
    management_client_id:UUID
    reason:str=Field(min_length=3,max_length=1000)

@router.post("/links/{ident}/remove")
def remove_link(ident:UUID,p:RemoveLinkIn,user=Depends(_require_level_v1(3))):
    cid=str(p.management_client_id);level=require_company(user,cid,3)
    with db.SessionLocal() as s:
        _kunci_klien(s,cid)
        x=s.query(TransactionLink).filter_by(id=str(ident),client_id=cid,removed_at=None).with_for_update().first()
        if not x:raise HTTPException(404,"Link not found.")
        if x.kind=="bank_reconciliation":
            if level<4: raise HTTPException(403,"Manager access is required.")
            m=get_resource(s,cid,"bank-feed",x.left_id,True)
            obj=get_resource(s,cid,x.right_module,x.right_id,True)
            db.je_company_lock(s,cid)
            reason=lock_reason(s,cid,m.mutation_date,obj.entry_date if x.right_module=="journal-entry" else obj.journal_date)
            if reason:raise HTTPException(409,reason)
            if m.status!="ignored" or m.ignore_reason!="CROSS_MODULE_RECONCILED:"+str(x.id):raise HTTPException(409,"Bank link state is inconsistent; investigate before changing.")
        x.removed_at=utcnow();x.removed_by=user["id"];x.removal_reason=p.reason
        s.flush()
        if x.kind=="bank_reconciliation":
            m.status="unmatched";m.ignore_reason=None;m.auto_rule_skip=True;m.edited_at=utcnow();m.edited_by=user["id"]
        s.commit()
        return sukses(data={"id":ident})

@router.get("/vendor-history")
def vendor_history(management_client_id:UUID,vendor:str=Query(...,min_length=1,max_length=255),user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    with db.SessionLocal() as s:
        rows=s.query(P).filter(P.management_client_id==cid,P.deleted_at.is_(None),P.is_opening_balance.is_(False),func.lower(P.status)=="posted",func.lower(func.trim(P.vendor_name))==vendor.strip().lower()).order_by(P.purchase_date.desc().nulls_last()).limit(100).all()
        L=db.PurchaseTransactionLine
        freq=s.query(L.account_code,L.account_name,func.count(func.distinct(L.transaction_id))).filter(L.transaction_id.in_([r.id for r in rows]),L.deleted_at.is_(None),L.account_code.isnot(None)).group_by(L.account_code,L.account_name).order_by(func.count(func.distinct(L.transaction_id)).desc()).limit(10).all()
        return sukses(data={"sample_size":len(rows),"accounts":[dict(code=c,name=n,count=k) for c,n,k in freq],"bills":[dict(id=r.id,number=r.purchase_no,day=r.purchase_date,amount=r.total,payment_status=r.payment_status,due_date=r.due_date) for r in rows[:20]]})

class PrefIn(BaseModel):
    management_client_id:UUID
    kind:Literal["view","je-recovery","favorite-accounts"]
    name:str=Field(min_length=1,max_length=100)
    payload:dict
@router.get("/preferences")
def preferences(management_client_id:UUID,kind:Literal["view","je-recovery","favorite-accounts"],user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    with db.SessionLocal() as s:
        rows=s.query(WorkspacePreference).filter_by(client_id=cid,user_id=user["id"],kind=kind).order_by(WorkspacePreference.updated_at.desc()).limit(50).all()
        return sukses(data=[dict(id=r.id,name=r.name,payload=r.payload,updated_at=r.updated_at) for r in rows])
@router.put("/preferences")
def save_preference(p:PrefIn,user=Depends(_require_level_v1(3))):
    cid=str(p.management_client_id);level=require_company(user,cid,3)
    if len(json.dumps(p.payload,ensure_ascii=False))>150000:raise HTTPException(413,"Preference content is too large.")
    with db.SessionLocal() as s:
        stmt=insert(WorkspacePreference).values(client_id=cid,user_id=user["id"],kind=p.kind,name=p.name,payload=p.payload,updated_at=utcnow())
        s.execute(stmt.on_conflict_do_update(constraint="uq_tx_workspace_pref",set_={"payload":p.payload,"updated_at":utcnow()}));s.commit()
        return sukses(data={"name":p.name})
@router.delete("/preferences/{ident}")
def delete_preference(ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=str(management_client_id);level=require_company(user,cid,3)
    with db.SessionLocal() as s:
        s.query(WorkspacePreference).filter_by(id=str(ident),client_id=cid,user_id=user["id"]).delete();s.commit()
        return sukses(data={"id":ident})
@router.delete("/recovery")
def clear_recovery(management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=str(management_client_id);level=require_company(user,cid,3)
    with db.SessionLocal() as s:
        s.query(WorkspacePreference).filter_by(client_id=cid,user_id=user["id"],kind="je-recovery",name="latest").delete();s.commit()
        return sukses(data={})

class LayoutIn(BaseModel):
    management_client_id:UUID
    name:str=Field(min_length=1,max_length=100)
    accounts:list[str]=Field(min_length=2,max_length=100)
@router.get("/layouts")
def layouts(management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    with db.SessionLocal() as s:
        return sukses(data=[dict(id=x.id,name=x.name,accounts=x.accounts,created_by=x.created_by) for x in s.query(JournalLayout).filter_by(client_id=cid).order_by(JournalLayout.name).limit(200).all()])
@router.post("/layouts")
def create_layout(p:LayoutIn,user=Depends(_require_level_v1(3))):
    cid=str(p.management_client_id);level=require_company(user,cid,3)
    with db.SessionLocal() as s:
        db.je_company_lock(s,cid)
        codes={r[0] for r in s.query(C.acc_no).filter(C.client_id==cid,C.is_active.is_(True),C.deleted_at.is_(None),C.acc_no.in_(p.accounts)).all()}
        if not set(p.accounts)<=codes:raise HTTPException(422,"All accounts must be active in this company.")
        if s.query(JournalLayout).filter_by(client_id=cid,name=p.name.strip()).first():raise HTTPException(409,"Layout name already exists.")
        x=JournalLayout(client_id=cid,name=p.name.strip(),accounts=p.accounts,created_by=user["id"]);s.add(x);s.flush();s.commit()
        return sukses(data={"id":x.id})
@router.delete("/layouts/{ident}")
def remove_layout(ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=str(management_client_id);level=require_company(user,cid,3)
    with db.SessionLocal() as s:
        x=s.query(JournalLayout).filter_by(id=str(ident),client_id=cid).first()
        if not x:raise HTTPException(404,"Layout not found.")
        if str(x.created_by)!=str(user["id"]) and level<5:raise HTTPException(403,"Only the creator or administrator may delete this layout.")
        s.delete(x);s.commit();return sukses(data={"id":ident})

class EvidenceIn(BaseModel):
    management_client_id:UUID
    source_type:str=Field(min_length=1,max_length=30)
    required:bool
@router.get("/evidence-policy")
def evidence_policies(management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    with db.SessionLocal() as s:
        return sukses(data=[dict(source_type=r.source_type,required=r.required) for r in s.query(EvidencePolicy).filter_by(client_id=cid).all()])
@router.put("/evidence-policy")
def save_evidence(p:EvidenceIn,user=Depends(_require_level_v1(5))):
    cid=str(p.management_client_id);level=require_company(user,cid,5)
    with db.SessionLocal() as s:
        db.je_company_lock(s,cid)
        stmt=insert(EvidencePolicy).values(client_id=cid,source_type=p.source_type,required=p.required)
        s.execute(stmt.on_conflict_do_update(constraint="uq_tx_evidence_policy",set_={"required":p.required}));s.commit()
        return sukses(data={"source_type":p.source_type,"required":p.required})

CHECKS={"bank_reconciled","ar_ap_reconciled","tax_reconciled","adjustments_reviewed","actual_gl_tb_reviewed","supporting_docs_reviewed"}
class ClosingIn(BaseModel):
    management_client_id:UUID
    month:date
    check_key:str
    done:bool
    note:str=Field(min_length=3,max_length=1000)
@router.get("/closing")
def closing(management_client_id:UUID,month:date,user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    with db.SessionLocal() as s:
        rows=s.query(ClosingCheck).filter_by(client_id=cid,month=month.replace(day=1)).all()
        return sukses(data=[dict(check_key=r.check_key,done=r.done,note=r.note,actor_id=r.actor_id,updated_at=r.updated_at) for r in rows])
@router.put("/closing")
def save_closing(p:ClosingIn,user=Depends(_require_level_v1(4))):
    cid=str(p.management_client_id);level=require_company(user,cid,4)
    if p.check_key not in CHECKS:raise HTTPException(422,"Unknown closing check.")
    with db.SessionLocal() as s:
        vals=dict(done=p.done,note=p.note,actor_id=user["id"],updated_at=utcnow())
        stmt=insert(ClosingCheck).values(client_id=cid,month=p.month.replace(day=1),check_key=p.check_key,**vals)
        s.execute(stmt.on_conflict_do_update(constraint="uq_tx_close_check",set_=vals));s.commit()
        return sukses(data=vals)

@router.get("/payment-proposal")
def payment_proposal(management_client_id:UUID,through:date,user=Depends(get_current_user_v1)):
    from .bank_cash_willi import _daftar_invoice
    cid=str(management_client_id);company_access(user,cid)
    with db.SessionLocal() as s:
        rows=_daftar_invoice(s,cid,"purchase",hanya_terbuka=True)
        eligible=[r for r in rows if r.get("due_date") and r["due_date"]<=through]
        eligible.sort(key=lambda r:(r["due_date"],r.get("party") or "",r["no"]))
        return sukses(data={"rows":eligible[:300],"count":len(eligible),"total":sum(Decimal(str(r["outstanding"])) for r in eligible),"undated":sum(not r.get("due_date") for r in rows)})

@router.get("/recent-accounts")
def recent_accounts(management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=str(management_client_id);company_access(user,cid)
    L=db.JournalEntryDraftLine
    with db.SessionLocal() as s:
        rows=s.query(L.account_code,func.max(J.entry_date)).join(J,J.id==L.draft_id).filter(J.management_client_id==cid,J.status=="posted",J.deleted_at.is_(None),L.deleted_at.is_(None)).group_by(L.account_code).order_by(func.max(J.entry_date).desc(),L.account_code).limit(20).all()
        return sukses(data=[dict(code=c,day=d) for c,d in rows])
