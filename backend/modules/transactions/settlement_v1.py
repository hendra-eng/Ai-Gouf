"""V6 controlled financial settlements. All posting and subledger effects commit together."""
from .final_access import require_company
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import defer
import db_client as db
from ..auth.v1 import get_current_user_v1
from ..management.clients_v1 import _require_level_v1
from ..api_response import sukses
from ..finance import receivables_payables_v1 as rp
from ..financial_statements import dimensi
from . import bank_cash_helpers as bc
from .je_controls import company_access, lock_reason
from .advanced_v1 import get_resource, utcnow
from .advanced_models import TransactionAudit, TransactionLink
from .integrity_models import CorrectionRequest
from .settlement_models import SettlementEvent as E
from . import settlement_policy as policy
router=APIRouter(prefix="/api/v1/transactions/advanced/settlement",tags=["settlement-v6"])
Module=Literal["sales","purchase"]
ZERO=Decimal("0")
T,L,C=db.BankCashTransaction,db.BankCashTransactionLine,db.ManagementClientCoa
def fail(msg):raise HTTPException(409,msg)
def scope(user,id,minimum=1):
    cid=str(id);require_company(user,cid,minimum);return cid
def lock(s,cid):
    bc._kunci_klien(s,cid);db.je_company_lock(s,cid)
def period(s,cid,day):
    if day>rp.bc._hari_ini():fail("Future posting is not permitted.")
    reason=lock_reason(s,cid,day)
    if reason:fail(reason)
def docs(s,cid,module):return rp._muat_dokumen(s,cid,rp.AR if module=="sales" else rp.AP)
def event(s,cid,id):
    e=s.query(E).filter_by(id=str(id),client_id=cid).with_for_update().one_or_none()
    if not e:raise HTTPException(404,"Settlement not found")
    return e
def event_vouchers(s,cid,events):
    ids={str(j) for e in events for j in (e.journal_id,e.reversal_journal_id) if j}
    V=db.JournalVoucher
    return {str(v.source_id):v.voucher_no for v in s.query(V).filter(
        V.company_id==cid,V.source_kind=="journal_entry",V.event=="original",V.source_id.in_(ids)
    ).all()} if ids else {}
def event_dict(e,vouchers=None):
    vouchers=vouchers or {}
    return {**{k:getattr(e,k) for k in ("id","module","kind","status","invoice_id","target_invoice_id","source_line_id","correction_id","event_date","reversal_date","amount","source_delta","target_delta","offset_code","bank_coa_id","reason","review_note","reversal_reason","evidence_name","created_by","posted_by","journal_id","reversal_journal_id","created_at")},"has_evidence":bool(e.evidence_name),"journal_voucher_no":vouchers.get(str(e.journal_id)),"reversal_voucher_no":vouchers.get(str(e.reversal_journal_id))}
def account(s,cid,code=None,id=None):
    q=s.query(C).filter(C.client_id==cid,C.deleted_at.is_(None),C.is_active.is_(True))
    a=q.filter(C.id==str(id)).first() if id else q.filter(C.acc_no==code).first()
    if not a:fail("Select an active account from this company.")
    return a
def classification(a):return (a.account_classification or "").upper()
def control(s,cid,module,code):
    a=account(s,cid,code)
    if classification(a)!=("ASSET" if module=="sales" else "LIABILITY") or bc._jenis_kas(a):fail("Invalid historical AR/AP control account.")
    return a
def getdoc(s,cid,module,ident,day,delta):
    if not ident:fail("Select an invoice or bill.")
    o=get_resource(s,cid,module,ident,True)
    d=next((x for x in docs(s,cid,module) if x.id==str(ident)),None)
    if not d or o.is_opening_balance or (o.currency or "IDR").upper()!="IDR" or d.lain or d.fx:fail("Only posted IDR invoices/bills with traceable cash settlement are eligible.")
    if d.pending:fail("Resolve pending receipt/payment allocations first.")
    last=max([d.tanggal,getattr(o,"purchase_date",None) or d.tanggal]+[p.reversal_date or p.tanggal for p in d.pelunasan]+[x[0] for x in d.adjustments])
    if day<last:fail("Date precedes the invoice, latest payment or correction.")
    try:policy.assert_capacity(d.effective_total(rp.bc._hari_ini())-d.dibayar(rp.bc._hari_ini()),delta)
    except ValueError as exc:fail(str(exc))
    if not delta.is_finite():fail("Invalid adjustment.")
    if module=="sales":
        m=s.query(db.SalesAccountMapping).filter_by(invoice_id=o.id,deleted_at=None).first()
        if not m or not m.piutang_account_code:fail("Invoice has no explicit historical AR mapping.")
    elif not o.ap_account_code:fail("Bill has no explicit historical AP mapping.")
    return d,o
def funding(s,cid,module,kind,line_id=None):
    q=s.query(L,T).join(T,T.id==L.transaction_id).filter(T.client_id==cid,T.deleted_at.is_(None),T.status=="posted",T.currency=="IDR",T.direction==("receipt" if module=="sales" else "payment"),L.is_adjustment.is_(False),L.is_fx_difference.is_(False))
    if kind=="reallocate":q=q.filter(L.line_type==("sales_invoice" if module=="sales" else "purchase"),~T.id.in_(s.query(L.transaction_id).filter((L.is_adjustment.is_(True)) | (L.is_fx_difference.is_(True)))))
    else:q=q.filter(T.source==("ar" if module=="sales" else "ap"),L.line_type=="account",L.description.like("Unapplied "+("receipt" if module=="sales" else "payment")+" - %"))
    if line_id:q=q.filter(L.id==str(line_id))
    for l,t in q.order_by(T.tx_date.desc()).all():
        n=(l.credit-l.debit) if module=="sales" else (l.debit-l.credit)
        used=s.query(func.coalesce(func.sum(E.amount),0)).filter(E.client_id==cid,E.source_line_id==l.id,E.status=="posted").scalar()
        if n>0 and t.counterparty and t.counterparty.strip():yield l,t,n-used
def validate(s,cid,e,reverse=False,day=None):
    day=day or e.event_date; sign=-1 if reverse else 1
    d=o=target=None
    if e.kind!="advance_refund":d,o=getdoc(s,cid,e.module,e.invoice_id,day,e.source_delta*sign)
    if e.kind=="reallocate":
        target,_=getdoc(s,cid,e.module,e.target_invoice_id,day,e.target_delta*sign)
        if d.id==target.id or d.pihak!=target.pihak:fail("Reallocation requires distinct documents of the same counterparty.")
    if e.kind in ("advance_apply","advance_refund","reallocate"):
        f=next(funding(s,cid,e.module,e.kind,e.source_line_id),None)
        if not f:fail("Funding must be a posted native advance/payment line.")
        l,t,remaining=f
        if day<t.tx_date or (not reverse and remaining<e.amount):fail("Funding date or remaining balance is invalid.")
        latest=s.query(func.max(func.coalesce(E.reversal_date,E.event_date))).filter(E.client_id==cid,E.source_line_id==l.id,E.status.in_(["posted","reversed"])).scalar()
        if latest and day<latest:fail("Date precedes latest use of funding.")
        if d and rp._norm_pihak(t.counterparty)!=d.pihak:fail("Funding counterparty differs from invoice.")
        if e.kind=="reallocate":
            if not reverse:
                control(s,cid,e.module,d.akun_kode);control(s,cid,e.module,target.akun_kode)
            if str(l.sales_invoice_id if e.module=="sales" else l.purchase_transaction_id)!=d.id:fail("Select a payment originally allocated to this invoice.")
            if l.account_code!=d.akun_kode:fail("Payment control account differs from original invoice.")
            return [] if reverse else policy.reallocation_sides(e.module,e.amount,d.akun_kode,target.akun_kode)
        if reverse:return []
        a=account(s,cid,l.account_code)
        if classification(a)!=("LIABILITY" if e.module=="sales" else "ASSET") or bc._jenis_kas(a):fail("Funding is not held in an eligible advance account.")
        if e.kind=="advance_refund":
            b=account(s,cid,id=e.bank_coa_id)
            if not bc._jenis_kas(b):fail("Select a cash/bank account.")
            return policy.refund_sides(e.module,e.amount,a.acc_no,b.acc_no)
        control(s,cid,e.module,d.akun_kode)
        return policy.journal_sides(e.module,e.source_delta,d.akun_kode,a.acc_no)
    if reverse:return []
    control(s,cid,e.module,d.akun_kode)
    if e.kind=="write_off":
        a=account(s,cid,e.offset_code)
        if "EXPENSE" not in classification(a):fail("Write-off requires an expense account.")
        offset=a.acc_no
    elif e.module=="sales":
        if o.ppn or o.pph or not o.dpp or o.gross_amount!=o.dpp:fail("Tax-linked notes require a separate tax-correction workflow.")
        m=s.query(db.SalesAccountMapping).filter_by(invoice_id=o.id,deleted_at=None).first()
        offset=m.pendapatan_account_code
        account(s,cid,offset)
        if e.offset_code and e.offset_code!=offset:fail("Use the original mapped revenue account.")
    else:
        if o.tax_amount or (o.tax_type and o.tax_type!="non_ppn"):fail("Tax-linked notes require a separate tax-correction workflow.")
        rows=s.query(db.PurchaseTransactionLine).filter_by(transaction_id=o.id,deleted_at=None).all()
        codes={r.account_code for r in rows}
        if not rows or any(r.tax_amount or r.tax_rate for r in rows):fail("Only untaxed expense purchases are eligible.")
        for code in codes:
            a=account(s,cid,code)
            if classification(a) not in ("EXPENSE","OTHER EXPENSE","COST OF SALES"):fail("Inventory or non-expense purchase requires a separate workflow.")
        if len(codes)!=1:fail("Multi-account purchase corrections require separate line allocation.")
        offset=next(iter(codes))
        if e.offset_code and e.offset_code!=offset:fail("Use the original expense account.")
    return policy.journal_sides(e.module,e.source_delta,d.akun_kode,offset)
def journal(s,cid,e,user,day,lines,reverse=False):
    if not lines:return None
    desc=("Reversal: " if reverse else "")+e.kind.replace("_"," ")+" | "+e.reason
    total=sum((x[1] for x in lines),ZERO)
    if total!=sum((x[2] for x in lines),ZERO):fail("Unbalanced settlement journal.")
    j=db.JournalEntryDraft(client_id=cid,management_client_id=cid,je_number="V6-"+uuid4().hex,entry_date=day,posting_date=day,period_label=day.strftime("%Y-%m"),description=desc,source_type="Settlement",source_reference=str(e.id),total_debit=total,total_credit=total,currency="IDR",status="posted",created_by=e.created_by,approved_by_id=user["id"],approved_by_name=bc._nama(user),posted_by=user["id"],posted_at=utcnow(),is_adjustment=True,adjustment_category="Other",auto_reverse=False,reversal_of=s.get(db.JournalEntryDraft,e.journal_id).je_number if reverse else None)
    s.add(j);s.flush()
    segmen=dimensi.dari_dokumen(s,[e.invoice_id] if e.module=="sales" else [],[e.invoice_id] if e.module!="sales" else [])
    for i,(code,debit,credit) in enumerate(lines,1):
        a=s.query(C).filter_by(client_id=cid,acc_no=code).first()
        s.add(db.JournalEntryDraftLine(client_id=cid,draft_id=j.id,line_no=i,account_code=code,account_name=a.account_name if a else code,description=desc,debit=debit,credit=credit,created_by=e.created_by,**segmen))
    s.add(db.JeAttachment(draft_id=j.id,filename=e.evidence_name,size=len(e.evidence),content=e.evidence,created_by=e.created_by))
    db._log_je(s,j,"Posted",desc,bc._nama(user),user["id"]);s.flush()
    return j.id
def audit(s,e,user,action):
    s.add(TransactionAudit(client_id=e.client_id,module=e.module,resource_id=e.invoice_id or e.id,event="SETTLEMENT_"+action,after={"event_id":str(e.id),"kind":e.kind,"amount":str(e.amount),"status":e.status,"journal_id":str(e.journal_id or "")},actor_id=user["id"]))
@router.get("/events")
def events(management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id)
    with db.SessionLocal() as s:
        events=s.query(E).options(defer(E.evidence)).filter_by(client_id=cid).order_by(E.created_at.desc()).limit(300).all()
        vouchers=event_vouchers(s,cid,events)
        return sukses(data=[event_dict(e,vouchers) for e in events])
@router.get("/documents")
def documents(management_client_id:UUID,module:Module,q:str="",user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id)
    with db.SessionLocal() as s:return sukses(data=[rp._dok_dict(d,rp.bc._hari_ini()) for d in reversed(docs(s,cid,module)) if d.total>0 and q.casefold() in (d.no+" "+d.pihak).casefold()][:200])
@router.get("/funding")
def sources(management_client_id:UUID,module:Module,kind:Literal["advance_apply","advance_refund","reallocate"],user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id)
    with db.SessionLocal() as s:return sukses(data=[dict(id=l.id,number=t.tx_number,party=t.counterparty,date=t.tx_date,account=l.account_code,remaining=n,invoice_id=l.sales_invoice_id if module=="sales" else l.purchase_transaction_id) for l,t,n in funding(s,cid,module,kind) if n>0][:300])
@router.get("/accounts")
def accounts(management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id)
    with db.SessionLocal() as s:return sukses(data=[dict(id=a.id,code=a.acc_no,name=a.account_name,classification=classification(a),bank=bool(bc._jenis_kas(a))) for a in s.query(C).filter(C.client_id==cid,C.deleted_at.is_(None),C.is_active.is_(True)).order_by(C.acc_no)])
class Create(BaseModel):
    management_client_id:UUID
    module:Module
    kind:Literal["credit_note","debit_note","return","write_off","advance_apply","advance_refund","reallocate"]
    invoice_id:UUID|None=None
    target_invoice_id:UUID|None=None
    source_line_id:UUID|None=None
    correction_id:UUID|None=None
    event_date:date
    amount:Decimal=Field(gt=0,max_digits=24,decimal_places=2)
    offset_code:str|None=None
    bank_coa_id:UUID|None=None
    reason:str=Field(min_length=5,max_length=2000)
    financial_only:bool=False
def correction(s,cid,e):
    if not e.correction_id:return None
    c=s.query(CorrectionRequest).filter_by(id=e.correction_id,client_id=cid).with_for_update().first()
    if not c or c.status!="approved" or (c.source_module,str(c.source_id),c.kind,c.amount,c.requested_date)!=(e.module,str(e.invoice_id),e.kind,e.amount,e.event_date):fail("V5 approved request must match the source, kind, date and amount.")
    return c
@router.post("/events")
def create(p:Create,user=Depends(_require_level_v1(3))):
    cid=scope(user,p.management_client_id,3)
    try:sd,td=policy.effects(p.kind,p.module,p.amount)
    except (ValueError,ArithmeticError) as exc:fail(str(exc))
    if p.kind=="return" and not p.financial_only:fail("Confirm financial-only return; no stock movement.")
    if bool(p.invoice_id)!=(p.kind!="advance_refund") or bool(p.target_invoice_id)!=(p.kind=="reallocate") or bool(p.source_line_id)!=(p.kind in ("reallocate","advance_apply","advance_refund")):fail("Incorrect source/target selection.")
    with db.SessionLocal() as s:
        lock(s,cid);period(s,cid,p.event_date)
        e=E(client_id=cid,module=p.module,kind=p.kind,event_date=p.event_date,amount=p.amount,source_delta=sd,target_delta=td,reason=p.reason.strip(),created_by=user["id"],status="draft",**{k:str(getattr(p,k)) if getattr(p,k) else None for k in ("invoice_id","target_invoice_id","source_line_id","correction_id","bank_coa_id")},offset_code=p.offset_code)
        if len(e.reason)<5:fail("Explain the adjustment.")
        correction(s,cid,e)
        if e.correction_id and s.query(E).filter_by(correction_id=e.correction_id).first():fail("Request already linked to a settlement.")
        try:validate(s,cid,e)
        except ValueError as exc:fail(str(exc))
        from . import duplicate_guard as ganda
        ganda.kembar(s,E,"settlement","event_date",client_id=cid,module=e.module,kind=e.kind,event_date=e.event_date,amount=e.amount,invoice_id=e.invoice_id,target_invoice_id=e.target_invoice_id,source_line_id=e.source_line_id,reason=e.reason)
        s.add(e);s.flush();audit(s,e,user,"DRAFT");s.commit();return sukses(data=event_dict(e,event_vouchers(s,cid,[e])))
@router.post("/events/{ident}/evidence")
async def upload(ident:UUID,management_client_id:UUID,file:UploadFile=File(...),user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3);name=Path(file.filename or "").name;content=await file.read(5*1024*1024+1)
    if not content or len(content)>5*1024*1024 or len(name)>255 or Path(name).suffix.lower() not in {".pdf",".png",".jpg",".jpeg",".webp",".xlsx",".docx"}:fail("Choose a supported evidence file, maximum 5 MB.")
    with db.SessionLocal() as s:
        lock(s,cid);e=event(s,cid,ident)
        if e.status!="draft" or str(e.created_by)!=str(user["id"]):fail("Only draft creator may attach evidence.")
        e.evidence_name=name;e.evidence=content;audit(s,e,user,"EVIDENCE");s.commit();return sukses(data=event_dict(e,event_vouchers(s,cid,[e])))
@router.get("/events/{ident}/evidence")
def download(ident:UUID,management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id)
    with db.SessionLocal() as s:
        e=event(s,cid,ident)
        if not e.evidence:raise HTTPException(404,"No evidence")
        return Response(content=e.evidence,media_type="application/octet-stream",headers={"Content-Disposition":"attachment; filename*=UTF-8''"+quote(e.evidence_name),"X-Content-Type-Options":"nosniff"})
class Action(BaseModel):
    management_client_id:UUID
    note:str=Field(min_length=5,max_length=2000)
    reversal_date:date|None=None
@router.post("/events/{ident}/{action}")
def review(ident:UUID,action:Literal["post","reject","reverse"],p:Action,user=Depends(_require_level_v1(4))):
    cid=scope(user,p.management_client_id,4)
    with db.SessionLocal() as s:
        lock(s,cid);e=event(s,cid,ident)
        if len(p.note.strip())<5:fail("Provide review reasoning.")
        if action in ("post","reject"):
            if e.status!="draft" or str(e.created_by)==str(user["id"]):fail("An independent reviewer must review a draft.")
            if action=="reject":e.status="rejected";e.review_note=p.note
            else:
                c=correction(s,cid,e)
                if c and str(c.created_by)==str(user["id"]):fail("Request creator cannot post its correction.")
                if not e.evidence:fail("Attach evidence first.")
                period(s,cid,e.event_date)
                try:lines=validate(s,cid,e)
                except ValueError as exc:fail(str(exc))
                e.journal_id=journal(s,cid,e,user,e.event_date,lines);e.status="posted";e.review_note=p.note;e.posted_by=user["id"];e.posted_at=utcnow()
                if c:c.status="handled";c.resolution_ref="V6 "+str(e.journal_id or e.id)
        else:
            if e.status!="posted" or not p.reversal_date or p.reversal_date<e.event_date:fail("Choose a valid reversal date for a posted settlement.")
            if str(e.created_by)==str(user["id"]):fail("An independent reviewer must reverse the settlement.")
            period(s,cid,p.reversal_date)
            validate(s,cid,e,True,p.reversal_date)
            if e.journal_id:
                # Bank reconciliation links must be removed before reversing its accounting entry.
                if s.query(TransactionLink).filter(TransactionLink.client_id==cid,TransactionLink.right_id==e.journal_id,TransactionLink.removed_at.is_(None)).first():fail("Remove reconciliation link before reversal.")
                lines=s.query(db.JournalEntryDraftLine).filter_by(draft_id=e.journal_id,deleted_at=None).order_by(db.JournalEntryDraftLine.line_no).all()
                if not lines:fail("Original journal lines missing.")
                e.reversal_journal_id=journal(s,cid,e,user,p.reversal_date,[(x.account_code,x.credit,x.debit) for x in lines],True)
            e.reversal_date=p.reversal_date;e.reversal_reason=p.note;e.reversed_by=user["id"];e.reversed_at=utcnow();e.status="reversed"
            if e.correction_id:
                c=s.get(CorrectionRequest,e.correction_id)
                if c:c.status="reversed"
        audit(s,e,user,action.upper());s.commit();return sukses(data=event_dict(e,event_vouchers(s,cid,[e])))
@router.get("/history")
def history(management_client_id:UUID,module:Module,invoice_id:UUID,user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id)
    with db.SessionLocal() as s:
        d=next((x for x in docs(s,cid,module) if x.id==str(invoice_id)),None)
        if not d:raise HTTPException(404,"Document not found")
        rows=[dict(date=p.tanggal,kind="cash_settlement",reference=p.tx_number,journal_voucher_no=p.journal_voucher_no,delta=-p.nilai) for p in d.pelunasan]
        rows += [dict(date=p.reversal_date,kind="cash_reversal",reference=p.tx_number,journal_voucher_no=p.reversal_voucher_no,delta=p.nilai) for p in d.pelunasan if p.reversal_date]
        ids={ident for _,_,ident,_ in d.adjustments}
        events=s.query(E).options(defer(E.evidence)).filter(E.client_id==cid,E.id.in_(ids)).all() if ids else []
        vouchers=event_vouchers(s,cid,events)
        lookup={(str(e.id),rev):vouchers.get(str(j)) for e in events for rev,j in ((False,e.journal_id),(True,e.reversal_journal_id)) if j}
        rows += [dict(date=day,kind=k,reference=id,journal_voucher_no=lookup.get((id,k=="reversal")),delta=n) for day,n,id,k in d.adjustments]
        return sukses(data={"document":rp._dok_dict(d,rp.bc._hari_ini()),"history":sorted(rows,key=lambda x:x["date"])})
@router.get("/reconcile")
def reconcile(management_client_id:UUID,as_of:date,user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id)
    with db.SessionLocal() as s:
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        result={}
        for module in ("sales","purchase"):
            for d in docs(s,cid,module):
                if d.tanggal>as_of:continue
                a=result.setdefault((module,d.akun_kode),dict(module=module,account=d.akun_kode,subledger=ZERO,ledger=ZERO,count=0))
                a["subledger"]+=d.effective_total(as_of)-d.dibayar(as_of);a["count"]+=1
        for r in db.ambil_baris_jurnal_posted_transaksi(management_client_id=cid,sampai_tanggal=as_of,termasuk_penutup=True,session_override=s):
            for module in ("sales","purchase"):
                a=result.get((module,r["account_code"]))
                if a:a["ledger"]+=(Decimal(str(r["debit"] or 0))-Decimal(str(r["kredit"] or 0)))*(1 if module=="sales" else -1)
        for a in result.values():a["difference"]=a["ledger"]-a["subledger"];a["shared_control"]=("sales",a["account"]) in result and ("purchase",a["account"]) in result
        return sukses(data=list(result.values()))
