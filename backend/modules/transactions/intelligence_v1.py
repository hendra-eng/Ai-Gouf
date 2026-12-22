"""V7 live exception scan, review triage and month-end evidence snapshots."""
from .final_access import require_company
from collections import defaultdict, Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID
import csv, io, json
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select, or_, and_, func
from sqlalchemy.orm import defer
import db_client as db
from ..auth.v1 import get_current_user_v1
from ..auth.core import role_level
from ..management.clients_v1 import _require_level_v1
from ..api_response import sukses
from ..financial_statements.general_ledger_v1 import susun_general_ledger
from ..financial_statements.trial_balance_core import susun_trial_balance
from ..finance import receivables_payables_v1 as rp
from .advanced_models import ClosingCheck, SalesSchedule, EvidencePolicy, TransactionLink
from .advanced_v1 import records, utcnow, CHECKS
from .integrity_models import CorrectionRequest
from .settlement_models import SettlementEvent
from .integrity_policy import analyze_rows, compare_activity, duplicate_signatures
from .je_controls import company_access, lock_reason
from .bank_cash_helpers import _jenis_kas
from .intelligence_models import ReviewCase as Case, ReviewEvent, CloseSnapshot
from . import intelligence_policy as p

router=APIRouter(prefix="/api/v1/transactions/advanced/intelligence",tags=["transaction-intelligence-v7"])
LIMIT=30000
HISTORY_LIMIT=60000
CASE_LIMIT=5000
PREFIX={"sales":"sales","purchase":"purchase","bank-cash":"cash_bank","journal-entry":"je","other":"other"}
GL_MODULE={"sales":"sales","purchase":"purchase","cash_bank":"bank-cash","journal_entry":"journal-entry","other":"other","year_end_closing":"journal-entry"}
ZERO=Decimal("0")
def scope(user,id,minimum=1):cid=str(id);require_company(user,cid,minimum);return cid
def monthrange(month):
    try:
        start,end=p.month_bounds(month)
        if not 1900<=start.year<=9998:raise ValueError("Year outside supported range")
        return start,end
    except (ValueError,OverflowError):raise HTTPException(422,"Select a valid reporting month.")
def data(v):return json.loads(p.stable(v))
def record(module,id,no=None,day=None,amount=None,status=None,party=None,currency="IDR"):
    return dict(module=module,id=str(id),number=no or str(id),day=day,amount=amount,status=status,party=party,currency=currency)
def case_dict(x):
    return dict(fingerprint=x.fingerprint,status=x.status,note=x.note,handler_id=x.handler_id,handler_name=x.handler_name,actor_id=x.actor_id,actor_name=x.actor_name,revision=x.revision,updated_at=x.updated_at)
def snapshot_dict(x):
    return dict(id=x.id,month=x.month,digest=x.digest,status=x.status,note=x.note,actor_id=x.actor_id,actor_name=x.actor_name,created_at=x.created_at)
def snapshot_session(s):
    s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
def scan(s,cid,month):
    start,end=monthrange(month);today=rp.bc._hari_ini()
    as_of=min(today,end)
    if start>today:raise HTTPException(422,"Future reporting months are not available.")
    history_from=start-timedelta(days=183)
    r=records(cid);closed=p.POSTED|p.TERMINAL
    # Current month plus older still-open/undated records. Current status is not a historical lifecycle reconstruction.
    q=select(r).where(r.c.module!="bank-feed",or_(and_(r.c.day>=start,r.c.day<=as_of),and_(r.c.day<start,or_(~r.c.status.in_(closed),r.c.status.is_(None))),r.c.day.is_(None))).order_by(r.c.day.desc().nulls_last(),r.c.module,r.c.id).limit(LIMIT+1)
    current=[dict(x) for x in s.execute(q).mappings().all()]
    hq=select(r).where(r.c.module!="bank-feed",r.c.day>=history_from,r.c.day<start,~r.c.status.in_(p.TERMINAL)).order_by(r.c.day.desc(),r.c.module,r.c.id).limit(HISTORY_LIMIT+1)
    hist=[dict(x) for x in s.execute(hq).mappings().all()]
    complete=len(current)<=LIMIT and len(hist)<=HISTORY_LIMIT
    current=current[:LIMIT];hist=hist[:HISTORY_LIMIT] if len(hist)<=HISTORY_LIMIT else []
    peers=[r for r in current+hist if r["module"]=="bank-cash"]
    ids=sorted({str(r["id"]) for r in peers});directions={}
    for i in range(0,len(ids),1000):
        chunk=ids[i:i+1000]
        directions.update({str(tid):direction for tid,direction in s.query(db.BankCashTransaction.id,db.BankCashTransaction.direction).filter(db.BankCashTransaction.client_id==cid,db.BankCashTransaction.id.in_(chunk)).all()})
    for r in peers:r["peer_segment"]=directions.get(str(r["id"]))
    # Repeated refs also check prior non-posted documents; peer baselines only use posted.
    findings=p.current_rules(current,hist,start,end,as_of)
    def add(*args,**kw):findings.append(p.finding(*args,**kw))
    if not complete:add("SCAN_LIMIT","blocker","source","Source scan incomplete","Current/older unresolved rows or six-month comparison history exceeded the safety limit.","Review native reports; this scan cannot certify the period.",evidence={"current_limit":LIMIT,"history_limit":HISTORY_LIMIT})
    # Bank mutation coverage. A matched mutation linked to a nonposted or deleted transaction is not reconciled.
    M,T=db.BankCashMutation,db.BankCashTransaction
    bq=s.query(M,T.status,T.deleted_at,T.bank_coa_id,T.amount,T.direction,T.currency,T.tx_date).outerjoin(T,and_(T.id==M.transaction_id,T.client_id==cid)).filter(M.client_id==cid,M.deleted_at.is_(None),M.mutation_date<=as_of,or_(M.mutation_date>=start,M.status=="unmatched")).order_by(M.mutation_date.desc(),M.id).limit(LIMIT+1)
    bank=bq.all()
    if len(bank)>LIMIT:
        complete=False;add("SCAN_LIMIT","blocker","bank","Bank scan incomplete","Bank movement limit exceeded.","Review Bank Feed directly.",evidence={"limit":LIMIT})
    links={str(x.left_id):x for x in s.query(TransactionLink).filter_by(client_id=cid,left_module="bank-feed",kind="bank_reconciliation",removed_at=None).all()}
    active_targets={}
    for module,model,daycol in (("journal-entry",db.JournalEntryDraft,db.JournalEntryDraft.entry_date),("other",db.OtherTransaction,db.OtherTransaction.journal_date)):
        ids=sorted({str(x.right_id) for x in links.values() if x.right_module==module})
        owner=model.management_client_id if module=="journal-entry" else model.client_id
        for i in range(0,len(ids),1000):
            for target_id,status,day in s.query(model.id,model.status,daycol).filter(owner==cid,model.deleted_at.is_(None),model.id.in_(ids[i:i+1000])).all():
                active_targets[(module,str(target_id))]=(status,day)
    for m,tx_status,deleted,tx_bank,tx_amount,tx_direction,tx_currency,tx_date in bank[:LIMIT]:
        ident=str(m.id);b=record("bank-feed",m.id,m.reference,m.mutation_date,m.credit-m.debit,m.status)
        if m.status=="unmatched":
            add("BANK_UNMATCHED","blocker",ident,"Unmatched bank movement","Bank feed has no confirmed accounting match.","Reconcile the movement in Cash & Bank.",[b],dict(account_id=m.bank_coa_id,confidence=m.confidence))
        elif m.status=="matched" and (not m.transaction_id or tx_status!="posted" or deleted is not None):
            add("BANK_MATCH_NOT_POSTED","blocker",ident,"Bank match not posted","Matching exists but the associated Cash & Bank transaction is not posted or is missing.","Open the native cash transaction and verify/reverse the match.",[b],dict(transaction_id=m.transaction_id,transaction_status=tx_status))
        elif m.status=="matched" and (str(tx_bank)!=str(m.bank_coa_id) or (tx_currency=="IDR" and (p.money(tx_amount)!=abs(p.money(m.credit)-p.money(m.debit)) or tx_direction!=("receipt" if m.credit>m.debit else "payment")))):
            add("BANK_MATCH_MISMATCH","blocker",ident,"Bank match amount, direction or account differs","Native cash transaction no longer matches the IDR bank movement or mapped account.","Inspect cash transaction and statement; do not create a second journal.",[b],dict(transaction_id=m.transaction_id,transaction_amount=tx_amount,transaction_direction=tx_direction,transaction_bank=tx_bank))
        elif m.status=="matched" and tx_date and tx_date>as_of:
            add("BANK_MATCH_AFTER_CUTOFF","warning",ident,"Bank match posted after cutoff","Associated cash entry is dated after the reporting cutoff.","Document timing difference and verify bank reconciliation.",[b],dict(transaction_id=m.transaction_id,transaction_date=tx_date))
        elif m.status=="ignored":
            why=(m.ignore_reason or "").strip()
            if why.startswith("CROSS_MODULE_RECONCILED:"):
                link=links.get(ident)
                if not link or why!="CROSS_MODULE_RECONCILED:"+str(link.id) or str(link.bank_coa_id)!=str(m.bank_coa_id):
                    add("BANK_LINK_MISSING","blocker",ident,"Cross-module bank link missing or inconsistent","Bank feed indicates V4 reconciliation but the active link/account/marker does not match.","Inspect V4 Workbench reconciliation.",[b])
                else:
                    state=active_targets.get((link.right_module,str(link.right_id)))
                    if not state or state[0]!="posted":
                        add("BANK_LINK_TARGET_UNPOSTED","blocker",ident,"Cross-module target no longer posted","Linked accounting source is missing, reversed or not posted in its current lifecycle.","Inspect V4 Workbench link and original source.",[b],dict(target_module=link.right_module,target_id=link.right_id,status=state[0] if state else None))
                    elif state[1] and state[1]>as_of:
                        add("BANK_MATCH_AFTER_CUTOFF","warning",ident,"Cross-module journal dated after cutoff","Linked journal falls after the reporting cutoff.","Document timing difference in bank reconciliation.",[b],dict(target_module=link.right_module,target_id=link.right_id,target_date=state[1]))
            elif not why:add("BANK_IGNORE_REASON","warning",ident,"Ignored movement without reason","No reason was recorded for ignoring the bank movement.","Confirm the exclusion and document why.",[b])
        elif m.status not in {"matched","ignored"}:
            add("BANK_UNKNOWN_STATUS","blocker",ident,"Bank movement status unresolved","Native bank status is not recognised.","Inspect Bank Feed.",[b])
        if m.confidence=="low" and m.status!="ignored":
            add("BANK_LOW_CONFIDENCE","warning",ident,"Low-confidence bank extraction","Native statement parser identified low confidence.","Compare date and amount to original bank statement.",[b],dict(confidence=m.confidence,notes=m.confidence_notes))
    # Native ledger is read once for every accounting check in the same DB snapshot.
    ledger=db.ambil_baris_jurnal_posted_transaksi(management_client_id=cid,sampai_tanggal=as_of,termasuk_penutup=True,session_override=s)
    coa=s.query(db.ManagementClientCoa).filter_by(client_id=cid,deleted_at=None).all()
    coad=[{k:getattr(a,k) for k in ("acc_no","account_name","account_classification","account_head","normal_balance","is_active")} for a in coa]
    valid_ledger=[]; invalid=[]
    for x in ledger:
        try:p.money(x.get("debit"));p.money(x.get("kredit"))
        except (ValueError,InvalidOperation):invalid.append(str(x.get("jurnal_id")));continue
        valid_ledger.append(x)
    if invalid:
        complete=False;add("INVALID_GL_AMOUNT","blocker","ledger","Official ledger contains invalid amounts","Non-finite/invalid amounts make balance comparisons incomplete.","Investigate affected journals before closing.",evidence={"journal_count":len(set(invalid)),"journals":sorted(set(invalid))[:250]})
    ledger=valid_ledger
    per=[x for x in ledger if x.get("tanggal") and start<=x["tanggal"]<=as_of]
    journals,totals,issues=analyze_rows(per,{a.acc_no for a in coa})
    source={PREFIX[x["module"]]+":"+str(x["id"]):x for x in current if x["module"] in PREFIX and x.get("day") and start<=x["day"]<=as_of}
    findings.extend(p.unusual_accounts(ledger,source,start,as_of,history_from))
    for j in issues:
        refs=[source[j["id"]]] if j["id"] in source else []
        add("GL_JOURNAL","blocker",j["id"],"Invalid official ledger journal",", ".join(j["issues"]),"Inspect source in Integrity / GL and correct through supported workflow.",refs,dict(journal=j["id"],number=j["number"],date=j["date"],debit=j["debit"],credit=j["credit"],issues=j["issues"]))
    for ident,x in source.items():
        if x.get("status") not in p.POSTED:continue
        j=journals.get(ident)
        if not j:
            add("GL_SOURCE_MISSING","blocker",ident,"Posted source missing GL lines","Source is marked posted but no corresponding journal is present in official GL.","Investigate source in Integrity; do not repost blindly.",[x])
        elif x["module"] in {"sales","purchase","journal-entry","other"} and j["debit"]!=p.money(x["amount"]):
            add("GL_SOURCE_AMOUNT","blocker",ident,"Source total differs from GL","Source amount and ledger debit total differ.","Verify source and ledger before closing.",[x],dict(ledger_debit=j["debit"]))
    comparable=[x for x in ledger if not (x["sumber"]=="year_end_closing" and x.get("tanggal") and x["tanggal"]>=date(start.year,1,1))]
    gl=susun_general_ledger(comparable,coad,date(start.year,1,1),as_of,"all")
    tb=susun_trial_balance(comparable,coad,start.year,start.month,"all")
    for d in compare_activity(gl,tb):
        add("GL_TB_DIFFERENCE","blocker",d["account_code"],"GL and TB activity differ","Comparable year-to-date debit/credit totals disagree.","Open Integrity and verify official GL / TB.",evidence=d)
    for group in duplicate_signatures(per):
        group=sorted(group,key=lambda x:str(x["id"]))
        ids=sorted(str(x["id"]) for x in group)
        refs=[source[x["id"]] for x in group if x["id"] in source]
        add("CROSS_MODULE_DUPLICATE","warning",p.digest(ids),"Similar cross-module journals","Same date and balanced account signature across different modules; this is a candidate, not proof.","Compare source identifiers; avoid posting the same event twice.",refs,dict(journals=group[:250],journal_count=len(group),journal_digest=p.digest(group)))
    # Missing explicit Sales mapping would make future changes of defaults affect historic reports.
    S,A=db.SalesInvoice,db.SalesAccountMapping
    unmapped=s.query(S.id,S.invoice_no,S.invoice_date,S.gross_amount,S.posting_status).outerjoin(A,(A.invoice_id==S.id)&A.deleted_at.is_(None)).filter(S.management_client_id==cid,S.deleted_at.is_(None),S.is_opening_balance.is_(False),func.lower(S.posting_status).in_(["posted","partial","paid"]),S.invoice_date>=start,S.invoice_date<=as_of,A.id.is_(None)).all()
    for i,no,day,amt,st in unmapped:
        add("SALES_MAPPING_FALLBACK","warning",str(i),"Posted Sales uses fallback mapping","Historical ledger may depend on current default account configuration.","Review original mapping in Integrity. Use a supported correction if needed.",[record("sales",i,no,day,amt,st)])
    # JE evidence: existing required-evidence settings are authoritative; no retroactive posting/change.
    J,Att=db.JournalEntryDraft,db.JeAttachment
    rules={x.source_type for x in s.query(EvidencePolicy).filter_by(client_id=cid,required=True).all()}
    if rules:
        q=s.query(J.id,J.je_number,J.entry_date,J.status,J.source_type,J.adjustment_category,J.total_debit).filter(J.management_client_id==cid,J.deleted_at.is_(None),J.entry_date>=start,J.entry_date<=as_of,func.lower(J.status).in_(["posted","approved"]),J.reversal_of.is_(None),~J.source_type.in_(["Opening Balance","Year-End Closing"]))
        q=q.filter(~s.query(Att.id).filter(Att.draft_id==J.id).exists())
        for i,no,day,st,typ,adj,amt in q.all():
            if not {"*",typ,"Adjustment:"+str(adj or "")}&rules:continue
            add("JE_EVIDENCE","warning",str(i),"Required JE evidence not found","Current evidence policy applies, but no attachment is recorded (policy may postdate historical entry).","Review supporting evidence and native journal controls.",[record("journal-entry",i,no,day,amt,st)],dict(source_type=typ,adjustment=adj))
    # AR/AP balances include V6 dated adjustments. Include explicit standardized trade controls even with zero documents.
    balances=defaultdict(lambda:ZERO);activity=set()
    for x in ledger:
        code=x.get("account_code")
        if code:
            d,c=p.money(x.get("debit")),p.money(x.get("kredit"))
            balances[code]+=d-c
            if x.get("tanggal") and start<=x["tanggal"]<=as_of and (d or c):activity.add(code)
    arap={};open_items=[]
    for module,side in (("sales",rp.AR),("purchase",rp.AP)):
        for d in rp._muat_dokumen(s,cid,side):
            if d.tanggal>as_of:continue
            key=(module,d.akun_kode);a=arap.setdefault(key,dict(module=module,account=d.akun_kode,subledger=ZERO,count=0))
            remaining=d.effective_total(as_of)-d.dibayar(as_of)
            open_items.append(dict(module=module,id=d.id,party=d.pihak,date=d.tanggal,account=d.akun_kode,original=d.total,effective=d.effective_total(as_of),paid=d.dibayar(as_of),adjustments=sorted([a for a in d.adjustments if a[0]<=as_of],key=lambda a:(str(a[0]),str(a[2]),str(a[3]),str(a[1]))),payments=sorted([(x.tx_id,x.tanggal,x.nilai,x.reversal_date if x.reversal_date and x.reversal_date<=as_of else None) for x in d.pelunasan if x.tanggal<=as_of],key=lambda a:(str(a[1]),str(a[0])))))
            a["subledger"]+=remaining;a["count"]+=1
            if remaining<ZERO:
                add("NEGATIVE_OPEN_ITEM","blocker",module+":"+str(d.id),"Negative open-item balance","Payments and adjustments exceed effective document total at cutoff.","Review allocation and V6 corrections; do not offset against another party.",[record(module,d.id,d.no,d.tanggal,d.total,party=d.pihak)],dict(account=d.akun_kode,remaining=remaining,cutoff=as_of))
    for a in coa:
        mapping={"std_asset_current_receivable_trade":"sales","std_liability_current_payable_trade":"purchase"}.get((a.standard_account_code or "").lower())
        if mapping and (a.is_active or balances[a.acc_no]):
            arap.setdefault((mapping,a.acc_no),dict(module=mapping,account=a.acc_no,subledger=ZERO,count=0))
    for (module,code),a in sorted(arap.items(),key=lambda x:str(x[0])):
        a["ledger"]=balances[code]*(1 if module=="sales" else -1);a["difference"]=a["ledger"]-a["subledger"]
        a["shared"]=("sales",code) in arap and ("purchase",code) in arap
        if a["shared"]:
            add("SHARED_ARAP_CONTROL","blocker",str(code),"AR and AP share a control account","Cannot isolate receivables from payables on one GL account.","Review account mappings and reconcile manually before closing.",evidence={"account":code})
        elif a["difference"]:
            add("ARAP_DIFFERENCE","blocker",module+":"+str(code),"AR/AP differs from ledger","Dated open-item total differs from official control-account balance.","Inspect Settlement reconciliation, opening balances, payments and manual journals.",evidence=a.copy())
    # Statement closing balance vs official GL as of same date; timing differences may be legitimate.
    B=db.BankCashStatement
    bank_balances=[]
    for a in coa:
        if _jenis_kas(a)!="bank" or not (a.acc_no in activity or balances[a.acc_no]):continue
        bs=s.query(B.id,B.file_name,B.closing_balance).filter(B.client_id==cid,B.bank_coa_id==a.id,B.deleted_at.is_(None),B.period_end==as_of,B.closing_balance.isnot(None)).order_by(B.id).all()
        vals={p.money(x.closing_balance) for x in bs}
        row=dict(account=a.acc_no,name=a.account_name,ledger=balances[a.acc_no],statement_balance=None,difference=None,statements=len(bs))
        if not vals:
            add("BANK_NO_CLOSING_BALANCE","warning",a.acc_no,"No statement closing balance at cutoff","No imported statement with a closing balance exactly at cutoff was found for this active/nonzero bank account.","Upload/verify bank statement or document external reconciliation.",evidence=dict(account=a.acc_no,ledger=balances[a.acc_no],cutoff=as_of))
        elif len(vals)>1:
            add("BANK_CONFLICTING_CLOSING","blocker",a.acc_no,"Conflicting bank ending balances","Multiple imported statements have different closing balances for the same account and cutoff.","Confirm correct statement and remove duplicate/incorrect imports using native workflow.",evidence=dict(account=a.acc_no,values=sorted(vals),cutoff=as_of))
        else:
            row["statement_balance"]=next(iter(vals));row["difference"]=row["ledger"]-row["statement_balance"]
            if row["difference"]:
                add("BANK_BALANCE_DIFFERENCE","warning",a.acc_no,"Bank balance differs from GL","Imported closing balance differs from GL at the same cutoff; timing differences may be valid.","Reconcile outstanding deposits/payments and document differences.",evidence=dict(**row,cutoff=as_of,statement_ids=[str(x.id) for x in bs]))
        bank_balances.append(row)
    # Outstanding correction/settlement workflow and schedules from V4–V6, no auto-run.
    for x in s.query(CorrectionRequest).filter(CorrectionRequest.client_id==cid,CorrectionRequest.requested_date<=as_of,CorrectionRequest.status.in_(["open","approved"])).all():
        add("CORRECTION_PENDING","blocker",str(x.id),"Unresolved correction request","V5 correction is still open or approved but unhandled.","Review the V5 request or post a supported V6 settlement.",[record(x.source_module,x.source_id,x.source_number,x.requested_date,x.amount,x.status)],dict(request_id=x.id,kind=x.kind))
    for x in s.query(SettlementEvent).options(defer(SettlementEvent.evidence)).filter(SettlementEvent.client_id==cid,SettlementEvent.event_date<=as_of,SettlementEvent.status=="draft").all():
        add("SETTLEMENT_PENDING","blocker",str(x.id),"Settlement awaiting review","V6 settlement has not posted; no open-item/GL effect has occurred.","Review supporting evidence and post/reject in Settlement.",evidence=dict(event_id=x.id,module=x.module,kind=x.kind,date=x.event_date,amount=x.amount,evidence_name=x.evidence_name))
    for model,module in ((db.JeSchedule,"journal-entry"),(SalesSchedule,"sales")):
        for x in s.query(model).filter(model.client_id==cid,model.enabled.is_(True),model.next_date<=as_of,model.next_date<=model.end_date).all():
            add("RECURRING_OVERDUE","blocker",module+":"+str(x.id),"Recurring schedule overdue","An enabled schedule has an unprocessed occurrence dated on or before cutoff.","Inspect the schedule, source and error before generating or skipping.",evidence=dict(module=module,schedule_id=x.id,name=x.name,next_date=x.next_date,error=x.error))
    # V4 approvals are independent; existing check notes are never silently ticked.
    cs={x.check_key:x for x in s.query(ClosingCheck).filter_by(client_id=cid,month=start).all()}
    manual=[dict(key=k,done=bool(cs.get(k) and cs[k].done),note=cs[k].note if k in cs else None,actor_id=cs[k].actor_id if k in cs else None,updated_at=cs[k].updated_at if k in cs else None) for k in sorted(CHECKS)]
    state={x.case_key:case_dict(x) for x in s.query(Case).filter_by(client_id=cid,month=start).all()}
    # Dedupe identity; independent checks may target same evidence, but same key must be deterministic.
    bykey={}
    for f in findings:bykey[f["key"]]=f
    findings=[p.apply_review(f,state.get(f["key"])) for f in bykey.values()]
    findings.sort(key=lambda f:(p.RANK[f["severity"]],f["rule"],f["scope"]))
    if len(findings)>CASE_LIMIT:
        complete=False
        findings=findings[:CASE_LIMIT-1]+[p.apply_review(p.finding("FINDING_LIMIT","blocker","limit","Finding limit exceeded","Only the first findings are displayed; readiness is incomplete.","Resolve native queues, then rerun.",evidence={"limit":CASE_LIMIT,"actual":len(bykey)}),None)]
    readiness=p.readiness(findings,manual,today>end,complete)
    summary=dict(month=month,start=start,end=end,as_of=as_of,history_from=history_from,period_lock=lock_reason(s,cid,start,as_of),readiness=readiness,manual_checks=manual,source_rows=len(current),history_rows=len(hist),ledger_journal_count=len(journals),ledger_module_totals=totals,arap=sorted(arap.values(),key=lambda x:(x["module"],str(x["account"]))),bank_balances=sorted(bank_balances,key=lambda x:x["account"]),findings=findings,inactive_review_count=sum(k not in bykey for k in state) if complete else None)
    # Digest represents reviewable data, including review decisions and source/ledger totals, not wallclock generation.
    summary["source_digest"]=p.digest(sorted(current+hist,key=lambda x:(x["module"],str(x["id"]))))
    summary["ledger_digest"]=p.digest(sorted([(str(x.get("jurnal_id")),str(x.get("tanggal")),str(x.get("account_code")),str(p.money(x.get("debit"))),str(p.money(x.get("kredit")))) for x in ledger]))
    summary["open_item_digest"]=p.digest(sorted(open_items,key=lambda x:(x["module"],str(x["id"]))))
    summary["bank_digest"]=p.digest(sorted([(str(m.id),str(m.bank_coa_id),str(m.mutation_date),str(m.debit),str(m.credit),str(m.status),str(m.transaction_id),str(m.ignore_reason),str(m.confidence),str(links[str(m.id)].id) if str(m.id) in links else "",str(st),str(day)) for m,st,deleted,tx_bank,tx_amount,tx_direction,tx_currency,day in bank[:LIMIT]]))
    summary["digest"]=p.digest(summary)
    return summary

@router.get("/scan")
def get_scan(management_client_id:UUID,month:str=Query(...,pattern=r"^\d{4}-\d{2}$"),user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id)
    with db.SessionLocal() as s:
        snapshot_session(s)
        return sukses(data=data(scan(s,cid,month)))

class ReviewIn(BaseModel):
    management_client_id:UUID
    month:str=Field(pattern=r"^\d{4}-\d{2}$")
    case_key:str=Field(pattern=r"^[a-f0-9]{64}$")
    fingerprint:str=Field(pattern=r"^[a-f0-9]{64}$")
    expected_revision:int=Field(ge=0)
    action:Literal["investigate","acknowledge","reopen"]
    note:str=Field(min_length=5,max_length=2000)
@router.post("/review")
def review(q:ReviewIn,user=Depends(_require_level_v1(3))):
    cid=scope(user,q.management_client_id,3);start,_=monthrange(q.month)
    try:UUID(str(user["id"]))
    except (ValueError,KeyError,TypeError):raise HTTPException(403,"Sign in with a named user to review.")
    if q.action=="acknowledge" and require_company(user,cid,3)<4:raise HTTPException(403,"Manager review is required.")
    note=q.note.strip()
    if len(note)<5:raise HTTPException(422,"A meaningful review note is required.")
    with db.SessionLocal() as s:
        # Serialize decisions for a company (no posting/ledger writes); lock before the live scan.
        db.je_company_lock(s,cid)
        with db.SessionLocal() as reader:
            snapshot_session(reader);report=scan(reader,cid,q.month)
        f=next((x for x in report["findings"] if x["key"]==q.case_key),None)
        if not f or f["fingerprint"]!=q.fingerprint:raise HTTPException(409,"Finding has changed or cleared. Rerun the scan.")
        if not p.decision_allowed(f["severity"],q.action):raise HTTPException(409,"A live blocker cannot be acknowledged away.")
        old=s.query(Case).filter_by(client_id=cid,month=start,case_key=q.case_key).with_for_update().one_or_none()
        if (old.revision if old else 0)!=q.expected_revision:raise HTTPException(409,"Another reviewer updated this finding. Refresh.")
        before=data(case_dict(old)) if old else None
        if old and old.fingerprint==f["fingerprint"] and old.handler_id and str(old.handler_id)!=str(user["id"]) and require_company(user,cid,3)<4:raise HTTPException(409,"Finding is assigned to another reviewer. A manager can reassign it.")
        if not old:
            old=Case(client_id=cid,month=start,case_key=q.case_key,revision=0);s.add(old)
        old.fingerprint=q.fingerprint;old.note=note;old.actor_id=user["id"];old.actor_name=str(user.get("nama") or user.get("username") or "")[:255];old.updated_at=utcnow();old.revision+=1
        old.status={"investigate":"investigating","acknowledge":"acknowledged","reopen":"open"}[q.action]
        old.handler_id=user["id"] if q.action=="investigate" else None
        old.handler_name=old.actor_name if q.action=="investigate" else None
        s.flush()
        after=data(case_dict(old))
        s.add(ReviewEvent(client_id=cid,month=start,case_key=q.case_key,fingerprint=q.fingerprint,action=q.action,actor_id=user["id"],actor_name=old.actor_name,note=note,before_state=before,after_state=after,evidence=data({k:v for k,v in f.items() if k!="review"})))
        s.commit();return sukses(data=after)

@router.get("/reviews")
def reviews(management_client_id:UUID,month:str=Query(...,pattern=r"^\d{4}-\d{2}$"),case_key:str|None=None,page:int=Query(1,ge=1,le=100000),user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id);start,_=monthrange(month)
    with db.SessionLocal() as s:
        q=s.query(ReviewEvent).filter_by(client_id=cid,month=start)
        if case_key:q=q.filter_by(case_key=case_key)
        total=q.count()
        return sukses(data=dict(total=total,rows=[dict(id=x.id,case_key=x.case_key,action=x.action,actor_id=x.actor_id,actor_name=x.actor_name,note=x.note,created_at=x.created_at,evidence=x.evidence,after=x.after_state) for x in q.order_by(ReviewEvent.created_at.desc(),ReviewEvent.id).offset((page-1)*50).limit(50).all()]))

class SnapshotIn(BaseModel):
    management_client_id:UUID
    month:str=Field(pattern=r"^\d{4}-\d{2}$")
    digest:str=Field(pattern=r"^[a-f0-9]{64}$")
    note:str=Field(min_length=5,max_length=2000)
@router.post("/snapshots")
def create_snapshot(q:SnapshotIn,user=Depends(_require_level_v1(4))):
    cid=scope(user,q.management_client_id,4);start,_=monthrange(q.month)
    try:UUID(str(user["id"]))
    except (ValueError,KeyError,TypeError):raise HTTPException(403,"Sign in with a named user to save evidence.")
    if len(q.note.strip())<5:raise HTTPException(422,"Provide a snapshot note.")
    with db.SessionLocal() as s:
        snapshot_session(s)
        report=scan(s,cid,q.month)
        if report["digest"]!=q.digest:raise HTTPException(409,"Scan data changed; refresh before saving a snapshot.")
        if not report["readiness"]["complete"]:raise HTTPException(409,"Incomplete scan cannot be saved as a closing evidence snapshot.")
        x=CloseSnapshot(client_id=cid,month=start,digest=q.digest,status=report["readiness"]["status"],note=q.note.strip(),actor_id=user["id"],actor_name=str(user.get("nama") or user.get("username") or "")[:255],payload=data(report))
        s.add(x);s.flush();ans=snapshot_dict(x);s.commit();return sukses(data=ans)
@router.get("/snapshots")
def snapshots(management_client_id:UUID,month:str=Query(...,pattern=r"^\d{4}-\d{2}$"),page:int=Query(1,ge=1,le=100000),user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id);start,_=monthrange(month)
    with db.SessionLocal() as s:
        q=s.query(CloseSnapshot).options(defer(CloseSnapshot.payload)).filter_by(client_id=cid,month=start)
        return sukses(data=dict(total=q.count(),rows=[snapshot_dict(x) for x in q.order_by(CloseSnapshot.created_at.desc(),CloseSnapshot.id).offset((page-1)*50).limit(50).all()]))
@router.get("/snapshots/{ident}")
def get_snapshot(ident:UUID,management_client_id:UUID,user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id)
    with db.SessionLocal() as s:
        x=s.query(CloseSnapshot).filter_by(id=str(ident),client_id=cid).one_or_none()
        if not x:raise HTTPException(404,"Snapshot not found.")
        return sukses(data=dict(meta=snapshot_dict(x),report=x.payload))
@router.get("/export")
def export(management_client_id:UUID,month:str=Query(...,pattern=r"^\d{4}-\d{2}$"),snapshot_id:UUID|None=None,format:Literal["csv","xlsx"]="csv",user=Depends(get_current_user_v1)):
    cid=scope(user,management_client_id);start,_=monthrange(month)
    with db.SessionLocal() as s:
        meta=None
        if snapshot_id:
            x=s.query(CloseSnapshot).filter_by(id=str(snapshot_id),client_id=cid,month=start).one_or_none()
            if not x:raise HTTPException(404,"Snapshot not found.")
            report=x.payload;meta=snapshot_dict(x)
        else:
            snapshot_session(s);report=scan(s,cid,month)
        if format=="xlsx":
            from .intelligence_export import workbook_bytes
            try:content=workbook_bytes(report,meta)
            except ValueError as exc:raise HTTPException(422,str(exc))
            return Response(content=content,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",headers={"Content-Disposition":f'attachment; filename="closing-pack-{month}.xlsx"',"X-Content-Type-Options":"nosniff"})
        output=io.StringIO();w=csv.writer(output)
        w.writerow(["Month","As of","Readiness","Complete","Digest","Severity","Rule","Finding","Detail","References","Evidence","Action","Review status","Review note","Reviewer ID"])
        for f in report["findings"]:
            rev=f.get("review") or {}
            w.writerow([p.csv_cell(v) for v in [month,report["as_of"],report["readiness"]["status"],report["readiness"]["complete"],report["digest"],f["severity"],f["rule"],f["title"],f["detail"],p.stable(f["references"]),p.stable(f["evidence"]),f["action"],f["review_status"],rev.get("note"),rev.get("actor_id")]])
        if not report["findings"]:w.writerow([month,str(report["as_of"]),report["readiness"]["status"],report["readiness"]["complete"],report["digest"]])
        return Response(content="\ufeff"+output.getvalue(),media_type="text/csv; charset=utf-8",headers={"Content-Disposition":f'attachment; filename="transaction-review-{month}.csv"',"X-Content-Type-Options":"nosniff"})
