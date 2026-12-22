"""V11 Smart Automation, V12 Tax Tracking, V13 Intercompany reconciliation.
Native accounting writes are intentionally delegated to existing workflows.
"""
from datetime import date, timedelta
from typing import Literal
from uuid import UUID
import csv, io, json
from hashlib import sha256
from collections import Counter, defaultdict
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, or_, func, text
from sqlalchemy.exc import IntegrityError
import db_client as db
from ..management.clients_v1 import _require_level_v1
from ..api_response import sukses
from .advanced_v1 import records, dictrow, get_resource, get_record, bank_movements, escape_like, utcnow, MODULES, owner
from .je_controls import today, lock_reason
from .task_hub_v10 import access, permitted_level, live_user, json_dict, fail
from .advanced_models import TransactionAudit
from .operations_models_v11_13 import SmartRule as Rule, SmartFeedback as Feedback, TaxReview, IntercompanyPair as Pair, IntercompanyClaim as Claim, PairEvent
from . import operations_policy_v11_13 as p
from . import bank_cash_willi as bc

router=APIRouter(prefix="/api/v1/transactions/advanced/operations",tags=["transaction-operations-v11-v13"])
input_user=_require_level_v1(3)
Module=Literal["sales","purchase","bank-cash","journal-entry","other"]
SmartModule=Literal["sales","purchase","bank-cash","journal-entry","other","bank-feed"]
C=db.ManagementClientCoa

def ensure_manager(actor):
    if actor["level"]<4:fail("Manager access is required in this company.",403)

def read_tx(s):
    s.connection(execution_options={"isolation_level":"REPEATABLE READ"})

def company(s,user,cid):
    cid,actor=access(s,user,cid)
    if not s.query(db.Client.id).filter(db.Client.id==cid,db.Client.deleted_at.is_(None)).first():fail("Company unavailable.",404)
    return cid,actor

def coa(s,cid,code=None,active=True):
    q=s.query(C).filter(C.client_id==cid,C.deleted_at.is_(None))
    if active:q=q.filter(C.is_active.is_(True))
    if code is not None:
        item=q.filter(C.acc_no==code).first()
        if not item:fail("Account not found or inactive in this company.",404)
        return item
    return q.order_by(C.acc_no).all()

def account_dict(x):return dict(code=x.acc_no,name=x.account_name,classification=x.account_classification,active=x.is_active)
def gl(s,cid,end):return db.ambil_baris_jurnal_posted_transaksi(management_client_id=cid,sampai_tanggal=end,session_override=s)
def fields(x,keys):return {k:getattr(x,k) for k in keys.split()}
def rule_dict(x):return fields(x,"id module field pattern account_code active created_by created_at disabled_by disabled_at")
def fb_dict(x):return fields(x,"id account_code decision note actor_id actor_name created_at")
def csv_response(name,columns,rows,import_csv=False):
    f=io.StringIO();w=csv.writer(f);w.writerow(columns)
    for r in rows:w.writerow([str(x if x is not None else "") if import_csv else p.csv_safe(x) for x in r])
    return StreamingResponse(iter([f.getvalue().encode("utf-8-sig")]),media_type="text/csv",headers={"Content-Disposition":f'attachment; filename="{name}"'})

@router.get("/options")
def options(management_client_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        cid,actor=company(s,user,management_client_id)
        return sukses(data=dict(actor=actor,accounts=[account_dict(x) for x in coa(s,cid)]))

@router.get("/sources")
def sources(management_client_id:UUID,module:SmartModule|None=None,start:date|None=None,end:date|None=None,q:str=Query("",max_length=150),page:int=Query(1,ge=1,le=10000),user=Depends(input_user)):
    if start and end and (end<start or (end-start).days>366):fail("Select a valid date range up to 367 days.")
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id)
        r=records(cid);cond=[]
        if module:cond.append(r.c.module==module)
        if start:cond.append(r.c.day>=start)
        if end:cond.append(r.c.day<=end)
        if q.strip():
            like="%"+escape_like(q.strip())+"%"
            cond.append(or_(*(c.ilike(like,escape="\\") for c in (r.c.number,r.c.reference,r.c.party,r.c.description))))
        total=s.execute(select(func.count()).select_from(r).where(*cond)).scalar_one()
        data=s.execute(select(r).where(*cond).order_by(r.c.day.desc().nulls_last(),r.c.module,r.c.id).limit(30).offset((page-1)*30)).all()
        return sukses(data=dict(rows=[dictrow(x) for x in data],total=total,page=page))

@router.get("/smart/{module}/{ident}")
def smart(module:SmartModule,ident:UUID,management_client_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id)
        obj=get_resource(s,cid,module,ident);source=get_record(s,cid,module,ident)
        if module=="bank-feed":
            fx=s.query(db.FxBankAccount).filter_by(client_id=cid,coa_id=obj.bank_coa_id).first()
            movement=dict(debit=obj.debit,credit=obj.credit,status=obj.status,transaction_id=obj.transaction_id,day=obj.mutation_date,reference=obj.reference,description=obj.description,currency=fx.currency if fx else "IDR")
            blocked=bool(fx or obj.status!="unmatched" or obj.transaction_id or obj.confidence=="low" or obj.auto_rule_skip or obj.debit<0 or obj.credit<0 or (obj.debit>0)==(obj.credit>0))
            candidates=[];cross=[]
            if not blocked:
                a=coa(s,cid)
                if not any(x.id==obj.bank_coa_id and bc._jenis_kas(x) for x in a):fail("Bank account inactive or unavailable.")
                direction="sales" if obj.credit>0 else "purchase"
                candidates=p.bank_rank(movement,bc._daftar_invoice(s,cid,direction,hanya_terbuka=True))
                if (obj.debit>0)!=(obj.credit>0):cross=bank_movements(s,cid,obj)
            return sukses(data=dict(source=source,invoice_candidates=candidates,bank_candidates=cross,blocked=blocked,confidence=obj.confidence,skip=obj.auto_rule_skip,currency=movement["currency"],locked=lock_reason(s,cid,obj.mutation_date)))
        active={x.acc_no:account_dict(x) for x in coa(s,cid)}
        rules=[rule_dict(x) for x in s.query(Rule).filter_by(client_id=cid,module=module,active=True).order_by(Rule.created_at.desc()).limit(500).all()]
        end=min(source["day"] or today(),today())
        related=[l for l in gl(s,cid,end) if l.get("tanggal") and end-timedelta(days=365)<=l["tanggal"]<=end]
        suggestions=p.rank_history(source,related,active,rules)
        for x in suggestions:x.update(account=active[x["account_code"]])
        feedback=s.query(Feedback).filter_by(client_id=cid,module=module,resource_id=str(ident)).order_by(Feedback.created_at.desc()).limit(50).all()
        selected=defaultdict(list)
        for f in feedback:selected[f.account_code].append(fb_dict(f))
        for x in suggestions:x["latest_feedback"]=selected[x["account_code"]][0] if selected[x["account_code"]] else None
        return sukses(data=dict(source=source,suggestions=suggestions,feedback=[fb_dict(x) for x in feedback],locked=lock_reason(s,cid,source["day"]),history_start=end-timedelta(days=365),history_end=end))

class FeedbackIn(BaseModel):
    management_client_id:UUID
    module:Module
    resource_id:UUID
    account_code:str=Field(min_length=1,max_length=50)
    decision:Literal["use","reject","correction"]
    note:str=Field(min_length=5,max_length=1000)
@router.post("/feedback")
def feedback(body:FeedbackIn,user=Depends(input_user)):
    with db.SessionLocal() as s:
        cid,actor=company(s,user,body.management_client_id)
        get_resource(s,cid,body.module,body.resource_id);coa(s,cid,body.account_code)
        if len(body.note.strip())<5:fail("Enter a meaningful review note.")
        f=Feedback(client_id=cid,module=body.module,resource_id=str(body.resource_id),account_code=body.account_code,decision=body.decision,note=body.note.strip(),actor_id=actor["id"],actor_name=actor["name"])
        s.add(f);s.flush()
        s.add(TransactionAudit(client_id=cid,module=body.module,resource_id=str(body.resource_id),event="SMART_V11_FEEDBACK",after=dict(account_code=body.account_code,decision=body.decision),actor_id=actor["id"]))
        result=fb_dict(f);s.commit();return sukses(data=result)
@router.get("/rules")
def rules(management_client_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        cid,actor=company(s,user,management_client_id)
        return sukses(data=[rule_dict(r) for r in s.query(Rule).filter_by(client_id=cid,active=True).order_by(Rule.created_at.desc()).limit(500).all()])
class RuleIn(BaseModel):
    management_client_id:UUID
    module:Module
    field:Literal["party","description"]
    pattern:str=Field(min_length=3,max_length=200)
    account_code:str=Field(min_length=1,max_length=50)
@router.post("/rules")
def add_rule(body:RuleIn,user=Depends(input_user)):
    pattern=p.norm(body.pattern)
    if len(pattern)<3:fail("Enter at least three normalized characters.")
    with db.SessionLocal() as s:
        cid,actor=company(s,user,body.management_client_id);ensure_manager(actor);coa(s,cid,body.account_code)
        db.je_company_lock(s,cid)
        if s.query(func.count(Rule.id)).filter_by(client_id=cid,active=True).scalar()>=500:fail("Limit of 500 active rules per company reached.")
        r=Rule(client_id=cid,module=body.module,field=body.field,pattern=pattern,account_code=body.account_code,active=True,created_by=actor["id"])
        s.add(r)
        try:s.flush()
        except IntegrityError:fail("An identical active rule already exists.",409)
        out=rule_dict(r);s.commit();return sukses(data=out)
@router.post("/rules/{ident}/disable")
def disable_rule(ident:UUID,management_client_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        cid,actor=company(s,user,management_client_id);ensure_manager(actor)
        r=s.query(Rule).filter_by(id=str(ident),client_id=cid,active=True).with_for_update().first()
        if not r:fail("Active rule not found.",404)
        r.active=False;r.disabled_by=actor["id"];r.disabled_at=utcnow();s.commit()
        return sukses(data={"id":str(ident)})
class DraftIn(BaseModel):
    management_client_id:UUID
    source_id:UUID
    reference:str=Field(min_length=3,max_length=100)
    day:date
    description:str=Field(min_length=5,max_length=500)
    confirmed:bool=False
    expected_fingerprint:str|None=Field(default=None,min_length=64,max_length=64)
def draft_rows(s,cid,body):
    j=get_resource(s,cid,"journal-entry",body.source_id)
    ref=body.reference.strip()
    if len(ref)<3 or ref.upper()=="AUTO" or ref[0] in "=+-@" or "\n" in ref or "\r" in ref:fail("Enter a new safe, explicit journal reference.")
    if j.status!="posted" or j.currency!="IDR" or j.auto_reverse or j.reversal_of or p.norm(j.source_type) in {"opening balance","year end closing","settlement"}:fail("Only regular posted IDR journals may seed a draft.")
    if len(body.description.strip())<5:fail("Provide a meaningful new description.")
    if s.query(db.JournalEntryDraft.id).filter(db.JournalEntryDraft.management_client_id==cid,db.JournalEntryDraft.reversal_of==j.je_number,db.JournalEntryDraft.deleted_at.is_(None),db.JournalEntryDraft.status!="rejected").first():fail("Source has a reversal; use native correction workflow.")
    if s.query(db.JournalEntryDraft.id).filter(db.JournalEntryDraft.management_client_id==cid,func.lower(db.JournalEntryDraft.je_number)==ref.lower()).first():fail("Journal reference already exists.",409)
    if body.day>today() or not 1900<=body.day.year<=9998:fail("Choose a valid non-future draft date.")
    locked=lock_reason(s,cid,body.day)
    if locked:fail(locked,409)
    lines=s.query(db.JournalEntryDraftLine).filter_by(draft_id=str(j.id),deleted_at=None).order_by(db.JournalEntryDraftLine.line_no).limit(201).all()
    if not 2<=len(lines)<=200:fail("Select a journal with 2–200 lines.")
    available={a.acc_no for a in coa(s,cid)}
    result=[]
    for l in lines:
        d,c=p.money(l.debit),p.money(l.credit)
        if l.account_code not in available or d<0 or c<0 or max(d,c)>=p.money("1000000000000") or (d>0)==(c>0):fail("Source contains inactive account or invalid debit/credit line.")
        # Preserve the selected description, not sensitive historical memo/segment information.
        if any(str(x).lstrip().startswith(("=","+","-","@","\t","\r","\n")) for x in (l.account_code,body.description)):fail("Use text safe for CSV/spreadsheets.")
        result.append(dict(reference=ref,date=body.day,description=body.description.strip(),account=l.account_code,debit=d,credit=c))
    d=sum(x["debit"] for x in result);c=sum(x["credit"] for x in result)
    if d!=c or d<=0:fail("Draft lines must balance.")
    return result
@router.post("/draft-preview")
def draft_preview(body:DraftIn,user=Depends(input_user)):
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,body.management_client_id)
        rows=draft_rows(s,cid,body)
        return sukses(data=dict(rows=rows,total=sum(x["debit"] for x in rows),fingerprint=p.fingerprint(rows),warning="Amounts copied from history; validate accounts, tax, dimensions and dates in V8. No draft saved."))
@router.post("/draft.csv")
def draft_csv(body:DraftIn,user=Depends(input_user)):
    if not body.confirmed:fail("Confirm the preview before export.")
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,body.management_client_id);rows=draft_rows(s,cid,body)
        if p.fingerprint(rows)!=body.expected_fingerprint:fail("Draft preview changed; preview again.",409)
        cols=["reference","date","description","account","debit","credit"]
        return csv_response("smart-journal-v11.csv",cols,([r[k] for k in cols] for r in rows),True)

@router.post("/draft-stage")
def draft_stage(body:DraftIn,user=Depends(input_user)):
    """Stage the reviewed CSV via the same V8 endpoint, with all native validation.
    User must still explicitly commit in Import Center to produce a native draft.
    """
    if not body.confirmed:fail("Confirm the preview before staging.")
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,body.management_client_id);rows=draft_rows(s,cid,body)
        if p.fingerprint(rows)!=body.expected_fingerprint:fail("Draft preview changed; preview again.",409)
        cols=["reference","date","description","account","debit","credit"]
        f=io.StringIO();w=csv.writer(f);w.writerow(cols)
        for r in rows:w.writerow([str(r[k]) for k in cols])
        raw=f.getvalue().encode("utf-8-sig")
    from .import_center_v1 import stage
    return stage(management_client_id=body.management_client_id,module="journal-entry",mapping=json.dumps({k:k for k in cols}),expected_file_sha256=sha256(raw).hexdigest(),sheet=None,delimiter=",",file=UploadFile(file=io.BytesIO(raw),filename=f"V11-JournalSeed-{body.source_id}.csv"),user=user)

# V12: one read-only period dossier, with a separate review checkpoint.
L,P,F,E=db.TaxLedgerEntry,db.TaxPayment,db.TaxFiling,db.TaxException
TAX_MODULE={"sales":"sales","purchase":"purchase","journal_entry":"journal-entry","cash_bank":"bank-cash","other":"other"}
def tax_data(s,cid,month):
    try:start,end=p.month_range(month)
    except ValueError as e:fail(str(e))
    led=s.query(L).filter(L.client_id==cid,L.deleted_at.is_(None),L.tax_period==start).order_by(L.id).limit(10001).all()
    if len(led)>10000:fail("Period has over 10,000 ledger rows; use native Tax Compliance export.",413)
    pay=s.query(P).filter(P.client_id==cid,P.deleted_at.is_(None),P.tax_period==start).order_by(P.id).limit(5001).all()
    filings=s.query(F).filter(F.client_id==cid,F.deleted_at.is_(None),or_(F.tax_period==start,and_(F.return_type=="annual_corporate",F.tax_period==start.replace(month=1)))).order_by(F.id).all()
    exc=s.query(E).filter(E.client_id==cid,E.deleted_at.is_(None),E.tax_period==start).order_by(E.id).limit(5001).all()
    if len(pay)>5000 or len(exc)>5000:fail("Period exceeds review limits; use native Tax Compliance.",413)
    r=records(cid)
    ids={str(x.source_id) for x in led if x.source_id}|{str(x.bank_cash_transaction_id) for x in pay if x.bank_cash_transaction_id}
    native={(x.module,str(x.id)):dictrow(x) for x in s.execute(select(r).where(r.c.id.in_(ids))).all()} if ids else {}
    dup=Counter((x.tax_type,p.norm(x.tax_document_no)) for x in led if p.norm(x.tax_document_no))
    rows=[];summary=defaultdict(lambda:dict(ledger= p.ZERO,dpp=p.ZERO,entries=0,flagged=0,recorded_paid=p.ZERO,pending=p.ZERO))
    linked=defaultdict(lambda:p.ZERO)
    for x in led:
        row=fields(x,"id entry_date tax_period tax_type tax_code tax_object source_module source_id source_document journal_no party_name dpp dpp_estimated rate tax_amount gl_account_code tax_document_no tax_document_date is_manual synced_at edited_at")
        mod=TAX_MODULE.get(x.source_module);src=native.get((mod,str(x.source_id)))
        row["source"]=src;row["flags"]=p.tax_flags(row,src,dup[(x.tax_type,p.norm(x.tax_document_no))]>1)
        rows.append(row);g=summary[x.tax_type];g["ledger"]+=p.money(x.tax_amount);g["dpp"]+=p.money(x.dpp);g["entries"]+=1;g["flagged"]+=bool(row["flags"])
        if mod and x.source_id:linked[(mod,str(x.source_id),x.tax_type)]+=p.money(x.tax_amount)
    payments=[]
    for x in pay:
        row=fields(x,"id payment_no payment_date tax_type amount billing_code ntpn bank_cash_transaction_id status edited_at")
        src=native.get(("bank-cash",str(x.bank_cash_transaction_id)))
        status=x.status
        if x.bank_cash_transaction_id:status="cancelled" if not src or src["status"]=="reversed" else "paid" if src["status"]=="posted" else "pending"
        row.update(effective_status=status,source=src,flags=(["ntpn_missing"] if status=="paid" and not x.ntpn else [])+(["unlinked_payment_record"] if not x.bank_cash_transaction_id else [])+(["payment_pending"] if status=="pending" else [])+(["native_payment_status_changed"] if status!=x.status else []))
        if status=="paid":summary[x.tax_type]["recorded_paid"]+=p.money(x.amount)
        elif status=="pending":summary[x.tax_type]["pending"]+=p.money(x.amount)
        payments.append(row)
    file_rows=[dict(fields(x,"id return_type tax_period due_date filed_date status receipt_no amount is_amendment edited_at"),flags=p.filing_flags(x.status,x.receipt_no,x.filed_date)) for x in filings]
    # Reuse existing native tax classification only as a record-coverage prompt;
    # do not calculate deadlines, penalties or declare a statutory obligation.
    from ..planning.tax_compliance_v1 import JENIS
    expected={JENIS[x.tax_type].spt for x in led if x.tax_type in JENIS and JENIS[x.tax_type].spt}
    for kind in sorted(expected-{x.return_type for x in filings}):
        file_rows.append(dict(id="missing:"+kind,return_type=kind,tax_period=start.replace(month=1) if kind=="annual_corporate" else start,due_date=None,filed_date=None,status="not_recorded",receipt_no=None,amount=None,is_amendment=False,flags=p.filing_flags("not_recorded",None,None)))
    exceptions=[fields(x,"id exception_no rule_code ledger_id tax_type source_document party_name reason severity assigned_to status potential_tax edited_at") for x in exc]
    # Verify explicit tax amounts carried on posted invoice headers against the selected tax-period ledger.
    # Period shifts can be intentional; flags are review candidates rather than tax liabilities.
    gaps=[]
    for module,model,day,number,party,status,taxes in (
        ("sales",db.SalesInvoice,db.SalesInvoice.invoice_date,db.SalesInvoice.invoice_no,db.SalesInvoice.customer_name,db.SalesInvoice.posting_status,(("vat_output",db.SalesInvoice.ppn),("pph_credit",db.SalesInvoice.pph))),
        ("purchase",db.PurchaseTransaction,func.coalesce(db.PurchaseTransaction.invoice_date,db.PurchaseTransaction.purchase_date),db.PurchaseTransaction.purchase_no,db.PurchaseTransaction.vendor_name,db.PurchaseTransaction.status,(("vat_input",db.PurchaseTransaction.tax_amount),))):
        for kind,col in taxes:
            data=s.query(model.id,day.label("day"),number.label("number"),party.label("party"),col.label("amount")).filter(model.management_client_id==cid,model.deleted_at.is_(None),model.is_opening_balance.is_(False),func.lower(status).in_(("posted","partial","paid")),day>=start,day<=end,col!=0).order_by(model.id).limit(10001).all()
            if len(data)>10000:fail("Too many invoice tax candidates; use native tax review.",413)
            for x in data:
                got=linked[(module,str(x.id),kind)]
                if p.money(x.amount)!=got:gaps.append(dict(module=module,id=x.id,day=x.day,number=x.number,party=x.party,tax_type=kind,header_amount=p.money(x.amount),ledger_amount=got,difference=p.money(x.amount)-got))
    metrics=dict(entries=len(rows),flagged=sum(bool(x["flags"]) for x in rows),payment_flags=sum(bool(x["flags"]) for x in payments),filing_flags=sum(bool(x["flags"]) for x in file_rows),open_exceptions=sum(x["status"] not in ("resolved","dismissed") for x in exceptions),source_gaps=len(gaps))
    payload=dict(month=month,metrics=metrics,summary=dict(summary),ledger=rows,payments=payments,filings=file_rows,exceptions=exceptions,gaps=gaps)
    normalized=json_dict(payload)
    normalized["fingerprint"]=p.fingerprint(normalized)
    previous=s.query(TaxReview).filter_by(client_id=cid,period=start).order_by(TaxReview.created_at.desc(),TaxReview.id.desc()).limit(20).all()
    normalized["reviews"]=[dict(fields(x,"id fingerprint summary note actor_id actor_name created_at"),current=x.fingerprint==normalized["fingerprint"]) for x in previous]
    return normalized
@router.get("/tax")
def tax(management_client_id:UUID,month:str=Query(...,pattern=r"^\d{4}-\d{2}$"),user=Depends(input_user)):
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id)
        return sukses(data=tax_data(s,cid,month))
class TaxReviewIn(BaseModel):
    management_client_id:UUID
    month:str=Field(pattern=r"^\d{4}-\d{2}$")
    expected_fingerprint:str=Field(min_length=64,max_length=64)
    note:str=Field(min_length=10,max_length=2000)
@router.post("/tax/review")
def tax_review(body:TaxReviewIn,user=Depends(input_user)):
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,body.management_client_id);ensure_manager(actor)
        data=tax_data(s,cid,body.month)
        if body.expected_fingerprint!=data["fingerprint"]:fail("Tax period data has changed. Refresh before recording review.",409)
        if len(body.note.strip())<10:fail("Provide a substantive review note.")
        item=TaxReview(client_id=cid,period=p.month_range(body.month)[0],fingerprint=data["fingerprint"],summary=data["metrics"],note=body.note.strip(),actor_id=actor["id"],actor_name=actor["name"])
        s.add(item);s.flush();res=fields(item,"id fingerprint summary note actor_id actor_name created_at");s.commit()
        return sukses(data=res)
@router.get("/tax/export.csv")
def tax_export(management_client_id:UUID,month:str,section:Literal["ledger","payments","filings","exceptions","gaps"]="ledger",user=Depends(input_user)):
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id);data=tax_data(s,cid,month)
        cols={
            "ledger":"entry_date tax_type source_module source_id source_document party_name dpp tax_amount tax_document_no flags",
            "payments":"payment_no payment_date tax_type amount billing_code ntpn effective_status flags",
            "filings":"return_type tax_period due_date filed_date status receipt_no amount flags",
            "exceptions":"exception_no tax_type source_document party_name severity status reason potential_tax",
            "gaps":"module id day number party tax_type header_amount ledger_amount difference"
        }[section].split()
        amount_columns={"dpp","tax_amount","amount","potential_tax","header_amount","ledger_amount","difference"}
        return csv_response("tax-"+month+"-"+section+".csv",cols,([", ".join(r.get(k,[])) if k=="flags" else p.money(r[k]) if k in amount_columns and r.get(k) is not None else r.get(k) for k in cols] for r in data[section]))

# V13 Intercompany: two companies explicitly chosen, two book-account movements,
# exact opposite IDR book amounts, segregated review. No consolidation entries.
def period(start,end):
    if end<start or (end-start).days>92:fail("Choose a date range of at most 93 days.")
def dual(s,user,left,right):
    if str(left)==str(right):fail("Select two different companies.")
    a,actor=company(s,user,left);b,other=company(s,user,right)
    return a,b,actor,min(actor["level"],other["level"])
def pair_query(s,a,b):
    return s.query(Pair).filter(or_(and_(Pair.left_client_id==a,Pair.right_client_id==b),and_(Pair.left_client_id==b,Pair.right_client_id==a)))
def pair_record(s,x,gl_cache=None,movement_cache=None):
    if gl_cache is None:gl_cache={}
    if movement_cache is None:movement_cache={}
    def get(cid,code,jid,day):
        if cid not in gl_cache:gl_cache[cid]=gl(s,cid,max(today(),x.left_day,x.right_day))
        key=(cid,code,day)
        if key not in movement_cache:
            try:
                movement_cache[key]={r["journal_id"]:r for r in account_moves(s,cid,code,day,day,gl_cache[cid])}
            except HTTPException as e:
                if e.status_code!=404:raise
                movement_cache[key]={}
        r=movement_cache[key].get(jid)
        return r if r and r["day"]==day else None
    a=get(x.left_client_id,x.left_account,x.left_journal,x.left_day)
    b=get(x.right_client_id,x.right_account,x.right_journal,x.right_day)
    data=fields(x,"id left_client_id right_client_id left_account right_account left_journal right_journal left_day right_day snapshot fingerprint status revision created_by created_at updated_at reviewed_by created_by_name reviewed_by_name")
    data.update(live_state=p.pair_state(x.status,a,b,x.fingerprint),current=[a,b])
    return data
def claims(s,cid,account):
    return {x[0] for x in s.query(Claim.journal_id).filter_by(client_id=cid,account_code=account).all()}
def account_moves(s,cid,code,start,end,lines=None):
    account=coa(s,cid,code,False)
    rows=p.aggregate_movements(gl(s,cid,end) if lines is None else lines,code,start,end)
    # GL amounts are book IDR, but native source currency and FX allocations
    # must still be reviewed. Do not auto-propose foreign or reversible sources.
    grouped=defaultdict(list)
    for r in rows:
        if r["eligible"]:grouped[r["module"]].append(r)
    for module,items in grouped.items():
        model=MODULES[module]
        ids=[r["resource_id"] for r in items]
        native={str(o.id):o for o in s.query(model).filter(owner(model)==cid,model.deleted_at.is_(None),model.id.in_(ids)).all()}
        fx_ids=set()
        reversed_numbers=set()
        if module=="bank-cash":
            bank_ids={o.bank_coa_id for o in native.values()}
            fx_coas={i for i, in s.query(db.FxBankAccount.coa_id).filter(db.FxBankAccount.client_id==cid,db.FxBankAccount.coa_id.in_(bank_ids)).all()}
            for i,o in native.items():
                if o.bank_coa_id in fx_coas or o.fx_amount is not None:fx_ids.add(i)
            B=db.BankCashTransactionLine
            fx_ids.update(str(i) for i, in s.query(B.transaction_id).filter(B.transaction_id.in_(ids),or_(B.fx_amount.is_not(None),B.is_fx_difference.is_(True))).distinct().all())
        if module=="journal-entry":
            nums=[o.je_number for o in native.values()]
            reversed_numbers={n for n, in s.query(model.reversal_of).filter(owner(model)==cid,model.deleted_at.is_(None),model.status!="rejected",model.reversal_of.in_(nums)).all()}
        for r in items:
            o=native.get(r["resource_id"])
            eligible=bool(o and getattr(o,"currency",None)=="IDR" and r["resource_id"] not in fx_ids and not getattr(o,"is_opening_balance",False)
                and not getattr(o,"auto_reverse",False) and not getattr(o,"reversal_of",None) and getattr(o,"je_number",None) not in reversed_numbers and p.norm(getattr(o,"source_type",None)) not in {"opening balance","year end closing"})
            r["eligible"]=eligible and account.is_active and abs(r["net"])<p.money("1000000000000")
    return rows
def movement_totals(rows):
    return dict(debit=sum((r["debit"] for r in rows),p.ZERO),credit=sum((r["credit"] for r in rows),p.ZERO),net=sum((r["net"] for r in rows),p.ZERO),count=len(rows))
@router.get("/intercompany/companies")
def companies(management_client_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        cid,actor=company(s,user,management_client_id)
        u=live_user(s,actor["id"])
        q=s.query(db.Client).filter(db.Client.id!=cid,db.Client.deleted_at.is_(None))
        if u.role not in ("tahap_5","super_admin") or user.get("role") not in ("tahap_5","super_admin"):
            q=q.join(db.UserClientAccess,db.UserClientAccess.client_id==db.Client.id).filter(db.UserClientAccess.user_id==actor["id"],db.UserClientAccess.active.is_(True))
        result=[]
        for x in q.order_by(db.Client.nama,db.Client.id).limit(1000).all():
            # Enforce the exact same access policy as both subsequent independent reads.
            try:_,a=company(s,user,x.id)
            except HTTPException as ex:
                if ex.status_code in (403,404):continue
                raise
            result.append(dict(id=x.id,name=x.nama,code=x.client_code,level=a["level"]))
        return sukses(data=result)
@router.get("/intercompany/accounts")
def other_accounts(management_client_id:UUID,counterparty_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        a,b,actor,lvl=dual(s,user,management_client_id,counterparty_id)
        return sukses(data=dict(left=[account_dict(x) for x in coa(s,a,active=False)],right=[account_dict(x) for x in coa(s,b,active=False)],level=lvl))
def comparison(s,a,b,left_account,right_account,start,end,window):
    lines_a=gl(s,a,end);lines_b=gl(s,b,end)
    left=account_moves(s,a,left_account,start,end,lines_a);right=account_moves(s,b,right_account,start,end,lines_b)
    if len(left)>1500 or len(right)>1500:fail("More than 1,500 movements in one account. Select a smaller period.",413)
    ca=claims(s,a,left_account);cb=claims(s,b,right_account)
    candidates=p.candidate_pairs(left,right,ca,cb,window)
    aa={r["journal_id"]:r for r in left};bb={r["journal_id"]:r for r in right}
    for c in candidates:
        c["fingerprint"]=p.fingerprint(json_dict([aa[c["left"]],bb[c["right"]]]))
    for r in left:r["claimed"]=r["journal_id"] in ca
    for r in right:r["claimed"]=r["journal_id"] in cb
    # exclude display-only 'claimed' from fingerprint computation after candidate generation
    q=pair_query(s,a,b).filter(or_(and_(Pair.left_client_id==a,Pair.left_account==left_account,Pair.right_account==right_account),and_(Pair.left_client_id==b,Pair.left_account==right_account,Pair.right_account==left_account)),or_(and_(Pair.left_day>=start,Pair.left_day<=end),and_(Pair.right_day>=start,Pair.right_day<=end)))
    pairs=q.order_by(Pair.created_at.desc(),Pair.id.desc()).limit(501).all()
    if len(pairs)>500:fail("More than 500 pair records; narrow the date range.",413)
    # Full current snapshot through the end of either side's original day, even when outside display period.
    cache={a:lines_a,b:lines_b}
    for cid in (a,b):
        max_day=max([end]+[x.left_day if x.left_client_id==cid else x.right_day for x in pairs])
        if max_day>end:cache[cid]=gl(s,cid,max_day)
    move_cache={}
    details=[pair_record(s,x,cache,move_cache) for x in pairs]
    totals=dict(left=movement_totals(left),right=movement_totals(right))
    totals["net_difference"]=totals["left"]["net"]+totals["right"]["net"]
    return dict(left=left,right=right,candidates=candidates,pairs=details,totals=totals,window=window)
@router.get("/intercompany/compare")
def compare(management_client_id:UUID,counterparty_id:UUID,left_account:str=Query(...,min_length=1,max_length=50),right_account:str=Query(...,min_length=1,max_length=50),start:date=Query(...),end:date=Query(...),window:int=Query(7,ge=0,le=31),user=Depends(input_user)):
    period(start,end)
    with db.SessionLocal() as s:
        read_tx(s);a,b,actor,lvl=dual(s,user,management_client_id,counterparty_id)
        return sukses(data={**comparison(s,a,b,left_account,right_account,start,end,window),"actor":actor,"level":lvl})
@router.get("/intercompany/export.csv")
def intercompany_export(management_client_id:UUID,counterparty_id:UUID,left_account:str,right_account:str,start:date,end:date,window:int=Query(7,ge=0,le=31),user=Depends(input_user)):
    period(start,end)
    with db.SessionLocal() as s:
        read_tx(s);a,b,actor,lvl=dual(s,user,management_client_id,counterparty_id)
        data=comparison(s,a,b,left_account,right_account,start,end,window)
        cols=["company_id","journal_id","number","day","account_code","party","status","debit","credit","net","claimed"]
        return csv_response("intercompany-movements.csv",cols,([cid]+[r[k] for k in cols[1:]] for cid,rows in ((a,data["left"]),(b,data["right"])) for r in rows))
class PairIn(BaseModel):
    management_client_id:UUID
    counterparty_id:UUID
    left_account:str=Field(min_length=1,max_length=50)
    right_account:str=Field(min_length=1,max_length=50)
    left_journal:str=Field(min_length=3,max_length=100)
    right_journal:str=Field(min_length=3,max_length=100)
    start:date
    end:date
    expected_fingerprint:str=Field(min_length=64,max_length=64)
    note:str=Field(min_length=5,max_length=1000)
def pair_event(s,x,actor,action,note):
    if len(note.strip())<5:fail("Provide a meaningful reason.")
    s.add(PairEvent(pair_id=x.id,revision=x.revision,action=action,note=note.strip(),actor_id=actor["id"],actor_name=actor["name"]))
@router.post("/intercompany/propose")
def propose(body:PairIn,user=Depends(input_user)):
    period(body.start,body.end)
    with db.SessionLocal() as s:
        a,b,actor,lvl=dual(s,user,body.management_client_id,body.counterparty_id)
        for cid in sorted([a,b]):db.je_company_lock(s,cid)
        # Use the same authoritative GL movements as the comparison, re-read after locking.
        left=next((r for r in account_moves(s,a,body.left_account,body.start,body.end) if r["journal_id"]==body.left_journal),None)
        right=next((r for r in account_moves(s,b,body.right_account,body.start,body.end) if r["journal_id"]==body.right_journal),None)
        if not p.opposites(left,right) or abs((left["day"]-right["day"]).days)>31:fail("Both movements must exist, be eligible, opposite in sign and equal in book amount within 31 days.",409)
        if p.fingerprint(json_dict([left,right]))!=body.expected_fingerprint:fail("Source movements changed; refresh comparison.",409)
        if b<a:a,b,left,right=b,a,right,left
        snap=json_dict([left,right])
        x=Pair(left_client_id=a,right_client_id=b,left_account=left["account_code"],right_account=right["account_code"],left_journal=left["journal_id"],right_journal=right["journal_id"],left_day=left["day"],right_day=right["day"],snapshot=snap,fingerprint=p.fingerprint(snap),status="proposed",revision=1,created_by=actor["id"],created_by_name=actor["name"])
        s.add(x)
        try:
            s.flush()
            for cid,r in ((a,left),(b,right)):
                s.add(Claim(client_id=cid,journal_id=r["journal_id"],account_code=r["account_code"],pair_id=x.id))
            pair_event(s,x,actor,"propose",body.note);s.flush()
        except IntegrityError:fail("One movement is already reserved by another active intercompany pair.",409)
        result=fields(x,"id status revision");s.commit()
        return sukses(data=result)
def get_pair(s,user,cid,ident,locked=False):
    cid,actor=company(s,user,cid)
    q=s.query(Pair).filter(Pair.id==str(ident),or_(Pair.left_client_id==cid,Pair.right_client_id==cid))
    x=q.first()
    if not x:fail("Pair not found.",404)
    a,b,actor,lvl=dual(s,user,x.left_client_id,x.right_client_id)
    if locked:
        for c in sorted([a,b]):db.je_company_lock(s,c)
        x=q.populate_existing().with_for_update().first()
    return x,actor,lvl
@router.get("/intercompany/pairs/{ident}")
def detail(ident:UUID,management_client_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        read_tx(s);x,actor,lvl=get_pair(s,user,management_client_id,ident)
        events=s.query(PairEvent).filter_by(pair_id=x.id).order_by(PairEvent.revision).all()
        return sukses(data=dict(pair=pair_record(s,x),events=[fields(e,"id revision action note actor_id actor_name created_at") for e in events],actor=actor,level=lvl))
class PairAction(BaseModel):
    management_client_id:UUID
    expected_revision:int=Field(ge=1)
    action:Literal["confirm","reject","cancel"]
    note:str=Field(min_length=5,max_length=1000)
@router.post("/intercompany/pairs/{ident}/action")
def action(ident:UUID,body:PairAction,user=Depends(input_user)):
    with db.SessionLocal() as s:
        x,actor,lvl=get_pair(s,user,body.management_client_id,ident,True)
        if x.revision!=body.expected_revision:fail("Pair revision changed; refresh.",409)
        # Evaluate the live source only for confirmation; cancellation remains available for stale sources.
        live=pair_record(s,x)["live_state"] if body.action=="confirm" and lvl>=4 and actor["id"]!=x.created_by and x.status=="proposed" else x.status
        try:x.status=p.review_transition(x.status,body.action,lvl,actor["id"],x.created_by,live)
        except PermissionError as e:fail(str(e),403)
        except ValueError as e:fail(str(e),409)
        x.reviewed_by=actor["id"];x.reviewed_by_name=actor["name"]
        if x.status in ("rejected","cancelled"):s.query(Claim).filter_by(pair_id=x.id).delete(synchronize_session=False)
        x.revision+=1;x.updated_at=utcnow();pair_event(s,x,actor,body.action,body.note);s.flush()
        result=fields(x,"id status revision");s.commit();return sukses(data=result)
