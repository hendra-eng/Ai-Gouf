"""Company-scoped transaction management analytics; no accounting writes."""
from datetime import date, datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo
from typing import Literal
from uuid import UUID
from collections import defaultdict
import csv,io
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select, func, case, and_, or_, literal, cast, Date
import db_client as db
from ..management.clients_v1 import _require_level_v1
from ..api_response import sukses
from .advanced_v1 import records, dictrow, escape_like, MODULES, owner
from .je_controls import today
from .operations_v11_13 import company, read_tx, ensure_manager
from .task_hub_v10 import fail, live_user
from .task_models_v10 import TransactionTask as Task
from .evidence_models_v9 import EvidenceFile as File, EvidenceRule as Rule
from .evidence_policy_v9 import category_set
from .integrity_models import CorrectionRequest as Correction
from .settlement_models import SettlementEvent as Settlement
from .intelligence_models import ReviewCase,CloseSnapshot
from .import_center_models import ImportBatch,ImportTarget
from .operations_models_v11_13 import SmartRule,SmartFeedback,TaxReview,IntercompanyPair
from .analytics_models_v14 import AnalyticsSnapshot as Snapshot
from . import analytics_policy_v14 as p

router=APIRouter(prefix="/api/v1/transactions/advanced/analytics",tags=["transaction-analytics-v14"])
input_user=_require_level_v1(3)
Module=Literal["all","sales","purchase","bank-cash","journal-entry","other"]
Drill=Literal["documents","backlog","evidence","bank","tasks"]
Group=Literal["all","review","ready","posted","issues","terminal","unknown"]
Age=Literal["all","0–7","8–30","31–60","61+","undated"]
EvidenceState=Literal["all","complete","missing","awaiting_review","not_configured"]
TaskState=Literal["all","active","overdue","due_today","unassigned","ready_for_review"]
BankState=Literal["all","unmatched","matched","ignored","unknown"]
TASK_ACTIVE=("open","in_progress","blocked","ready_for_review")
TZ=ZoneInfo("Asia/Makassar")
def validate(start,end):
    try:return p.bounds(start,end,today())
    except ValueError as e:fail(str(e))
def modules(module):
    return p.MODULES if module=="all" else (module,)
def in_scope(r,module):return r.c.module.in_(modules(module))
def dated(r,start,end):return and_(r.c.day>=start,r.c.day<=end)
def norm_status(col):return func.lower(func.trim(func.coalesce(col,"")))
def status_bucket(col):
    st=norm_status(col)
    return case(*[(st.in_(v),k) for k,v in p.GROUPS.items()],else_="unknown")
def age_expr(day,now):
    return case((day.is_(None),"undated"),(day>=now-timedelta(days=7),"0–7"),(day>=now-timedelta(days=30),"8–30"),(day>=now-timedelta(days=60),"31–60"),else_="61+")
def interval(col,start,end):
    # Index-friendly timestamp boundaries use reporting timezone.
    lo=datetime.combine(start,time.min,TZ);hi=datetime.combine(end+timedelta(days=1),time.min,TZ)
    return and_(col>=lo,col<hi)
def day_of(col):return cast(func.timezone("Asia/Makassar",col),Date)
def group_rows(s,r,start,end,module):
    st=norm_status(r.c.status).label("status")
    return [dictrow(x) for x in s.execute(select(r.c.module,st,r.c.currency,func.count().label("count"),func.count(r.c.amount).label("amount_count"),func.sum(r.c.amount).label("amount")).where(in_scope(r,module),dated(r,start,end)).group_by(r.c.module,st,r.c.currency).order_by(r.c.module,st,r.c.currency)).all()]
def activity(s,cid,start,end,module):
    created=[];posted=[];stats=[]
    for mod in modules(module):
        model=MODULES[mod]
        cond=[owner(model)==cid,model.deleted_at.is_(None)]
        if mod in ("sales","purchase"):cond.append(model.is_opening_balance.is_(False))
        values={}
        for col,target,key in ((model.created_at,created,"created"),(model.posted_at,posted,"posted_activity")):
            day=day_of(col).label("day")
            rows=s.query(day,func.count(model.id)).filter(*cond,interval(col,start,end)).group_by(day).order_by(day).all()
            target.extend(dict(module=mod,day=x,count=n) for x,n in rows)
            values[key]=sum(n for _,n in rows)
        stats.append(dict(module=mod,**values))
    return created,posted,stats
def backlog_condition(r,now,module):
    return and_(in_scope(r,module),status_bucket(r.c.status).in_(p.ACTIVE),or_(r.c.day<=now,r.c.day.is_(None)))
def backlog(s,r,module,now):
    b=status_bucket(r.c.status).label("bucket");a=age_expr(r.c.day,now).label("age")
    rows=s.execute(select(r.c.module,b,a,func.count().label("count")).where(backlog_condition(r,now,module)).group_by(r.c.module,b,a).order_by(r.c.module,b,a)).all()
    out={m:dict(module=m,total=0,buckets=dict.fromkeys(p.ACTIVE,0),ages=dict.fromkeys(p.AGES,0)) for m in modules(module)}
    for mod,group,age,count in rows:
        x=out[mod];x["total"]+=count;x["buckets"][group]+=count;x["ages"][age]+=count
    return list(out.values())
def evidence_expr(s,cid,r,module):
    branches=[]
    try:rules={x.module:category_set(x.required) for x in s.query(Rule).filter(Rule.client_id==cid,Rule.module.in_(modules(module))).all()}
    except ValueError:fail("Evidence policy contains invalid categories; review the evidence rules before opening analytics.",409)
    for mod,required in sorted(rules.items()):
        if not required:continue
        miss=[];unverified=[]
        for cat in required:
            base=and_(File.client_id==cid,File.module==r.c.module,File.resource_id==r.c.id,File.category==cat)
            # Explicit correlation to native record; metadata only, no file content.
            usable=select(File.id).where(base,File.status.in_(("pending","verified"))).correlate(r).exists()
            verified=select(File.id).where(base,File.status=="verified").correlate(r).exists()
            miss.append(~usable);unverified.append(~verified)
        branches.append((r.c.module==mod,case((or_(*miss),"missing"),(or_(*unverified),"awaiting_review"),else_="complete")))
    # Bukan konstanta: PostgreSQL menolak GROUP BY atas konstanta (halaman Analytics error 500 kalau aturan bukti belum dibuat).
    return case(*(branches or [(r.c.module.is_(None),"not_configured")]),else_="not_configured")
def evidence_summary(s,cid,r,start,end,module):
    expr=evidence_expr(s,cid,r,module).label("coverage")
    # Same document cohort as overview, including all native statuses. Current V9 rules.
    rows=s.execute(select(r.c.module,expr,func.count()).where(in_scope(r,module),dated(r,start,end)).group_by(r.c.module,expr).order_by(r.c.module,expr)).all()
    result={m:dict(module=m,complete=0,missing=0,awaiting_review=0,not_configured=0) for m in modules(module)}
    for mod,state,n in rows:result[mod][state]=n
    for x in result.values():
        x["configured"]=x["complete"]+x["missing"]+x["awaiting_review"]
        x["coverage_share"]=p.percentage(x["complete"],x["configured"])
    return list(result.values())
def bank_summary(s,cid,start,end,now):
    M=db.BankCashMutation;B=db.BankCashTransaction
    base=[M.client_id==cid,M.deleted_at.is_(None)]
    by=s.query(M.status,func.count(M.id)).filter(*base,M.mutation_date>=start,M.mutation_date<=end).group_by(M.status).order_by(M.status).all()
    counts=dict(matched=0,unmatched=0,ignored=0,unknown=0)
    for st,n in by:counts[st if st in counts else "unknown"]+=n
    # V15: one conditional aggregate instead of four independent round-trips.
    cohort=and_(M.mutation_date>=start,M.mutation_date<=end)
    valid=select(B.id).where(B.client_id==cid,B.id==M.transaction_id,B.deleted_at.is_(None),norm_status(B.status)=="posted").correlate(M).exists()
    values=s.query(
        func.count().filter(M.status=="unmatched",M.mutation_date<=now).label("unmatched_current"),
        func.count().filter(M.status=="unmatched",M.mutation_date<start).label("older_unmatched"),
        func.count().filter(cohort,M.confidence=="low",M.status!="ignored").label("low_confidence"),
        func.count().filter(cohort,M.status=="matched",~valid).label("matched_not_posted"),
    ).select_from(M).filter(*base,M.mutation_date<=now).one()
    return dict(counts=counts,total=sum(counts.values()),**dictrow(values))
def task_base(s,cid,module):
    q=s.query(Task).filter(Task.client_id==cid)
    if module!="all":q=q.filter(Task.module==module)
    return q
def task_summary(s,cid,module,now,actor,*,workload=True):
    base=task_base(s,cid,module)
    counts={k:n for k,n in base.with_entities(Task.status,func.count(Task.id)).group_by(Task.status).order_by(Task.status).all()}
    active=base.filter(Task.status.in_(TASK_ACTIVE))
    # V15: reduce active-task counters from five SQL queries to one.
    metrics=active.with_entities(
        func.count().label("active"),
        func.count().filter(Task.due_date<now).label("overdue"),
        func.count().filter(Task.due_date==now).label("due_today"),
        func.count().filter(Task.assignee_id.is_(None)).label("unassigned"),
        func.count().filter(Task.assignee_id==actor["id"]).label("my_active"),
    ).one()
    result=dict(counts=counts,ready_for_review=counts.get("ready_for_review",0),**dictrow(metrics))
    if workload and actor["level"]>=4:
        n=func.count(Task.id).label("active")
        rows=active.with_entities(Task.assignee_id,func.max(Task.assignee_name).label("assignee_name"),n,func.sum(case((Task.due_date<now,1),else_=0)).label("overdue"),func.sum(case((Task.status=="ready_for_review",1),else_=0)).label("review")).group_by(Task.assignee_id).order_by(n.desc(),Task.assignee_id).limit(101).all()
        result["workload"]=[dictrow(x) for x in rows[:100]]
        result["workload_truncated"]=len(rows)>100
    else:result["workload"]=[];result["workload_truncated"]=False
    return result
def count_status(s,model,conds):
    return {str(st or "unknown"):n for st,n in s.query(model.status,func.count(model.id)).filter(*conds).group_by(model.status).order_by(model.status).all()}
def support_summary(s,cid,module,start,end):
    # Company-wide unless a native record has an explicit module; each card labels the basis.
    cor=[Correction.client_id==cid];sett=[Settlement.client_id==cid];imp=[ImportBatch.client_id==cid];fb=[SmartFeedback.client_id==cid];rule=[SmartRule.client_id==cid,SmartRule.active.is_(True)]
    if module!="all":
        cor.append(Correction.source_module==module);sett.append(Settlement.module==module);imp.append(ImportBatch.module==module);fb.append(SmartFeedback.module==module);rule.append(SmartRule.module==module)
    first=start.replace(day=1);last=end.replace(day=1)
    ex=[db.TaxException.client_id==cid,db.TaxException.deleted_at.is_(None),db.TaxException.tax_period>=first,db.TaxException.tax_period<=last]
    fil=[db.TaxFiling.client_id==cid,db.TaxFiling.deleted_at.is_(None),db.TaxFiling.tax_period>=first,db.TaxFiling.tax_period<=last]
    tax_count=s.query(func.count(db.TaxLedgerEntry.id)).filter(db.TaxLedgerEntry.client_id==cid,db.TaxLedgerEntry.deleted_at.is_(None),db.TaxLedgerEntry.tax_period>=first,db.TaxLedgerEntry.tax_period<=last).scalar()
    corrections=count_status(s,Correction,cor)
    settlement=count_status(s,Settlement,sett)
    imports=count_status(s,ImportBatch,imp)
    imported=s.query(func.count(ImportTarget.id)).join(ImportBatch,and_(ImportBatch.id==ImportTarget.batch_id,ImportBatch.client_id==cid)).filter(ImportTarget.client_id==cid,*imp,ImportBatch.status=="committed",interval(ImportBatch.committed_at,start,end)).scalar()
    feedback={k:n for k,n in s.query(SmartFeedback.decision,func.count(SmartFeedback.id)).filter(*fb,interval(SmartFeedback.created_at,start,end)).group_by(SmartFeedback.decision).order_by(SmartFeedback.decision).all()}
    review_cases=count_status(s,ReviewCase,[ReviewCase.client_id==cid,ReviewCase.month>=first,ReviewCase.month<=last])
    monthly=[]
    # One latest snapshot per month (no payload or review notes retrieved).
    close=s.query(CloseSnapshot.month,CloseSnapshot.status,CloseSnapshot.created_at).filter(CloseSnapshot.client_id==cid,CloseSnapshot.month>=first,CloseSnapshot.month<=last).distinct(CloseSnapshot.month).order_by(CloseSnapshot.month,CloseSnapshot.created_at.desc(),CloseSnapshot.id.desc()).all()
    close_map={m:dict(status=st,created_at=ts) for m,st,ts in close}
    tax_reviews=s.query(TaxReview.period,func.max(TaxReview.created_at)).filter(TaxReview.client_id==cid,TaxReview.period>=first,TaxReview.period<=last).group_by(TaxReview.period).all()
    tax_map=dict(tax_reviews)
    locked={x.month:x.locked for x in s.query(db.JeMonthLock).filter(db.JeMonthLock.client_id==cid,db.JeMonthLock.month>=first,db.JeMonthLock.month<=last).all()}
    fiscal=s.query(func.max(db.ManagementClientFiscalClosing.period_end)).filter(db.ManagementClientFiscalClosing.client_id==cid,db.ManagementClientFiscalClosing.status=="closed").scalar()
    m=first
    while m<=last:
        nxt=(m.replace(day=28)+timedelta(days=4)).replace(day=1);month_end=nxt-timedelta(days=1)
        monthly.append(dict(month=m.strftime("%Y-%m"),monthly_locked=bool(locked.get(m)),fiscal_locked=bool(fiscal and fiscal>=month_end),fiscal_partial=bool(fiscal and m<=fiscal<month_end),close_snapshot=close_map.get(m),tax_checkpoint=tax_map.get(m)))
        m=nxt
    return dict(corrections=corrections,settlements=settlement,imports=imports,import_targets_period=imported,feedback=feedback,active_rules=s.query(func.count(SmartRule.id)).filter(*rule).scalar(),review_cases=review_cases,tax_entries=tax_count,tax_exceptions=count_status(s,db.TaxException,ex),filings=count_status(s,db.TaxFiling,fil),months=monthly)
def dashboard(s,cid,actor,start,end,module,*,workload=True):
    prev_start,prev_end=validate(start,end);now=today();r=records(cid)
    current=p.summarize(group_rows(s,r,start,end,module),modules(module))
    previous=p.summarize(group_rows(s,r,prev_start,prev_end,module),modules(module))
    cur=p.totals(current);prev=p.totals(previous)
    prev_map={x["module"]:x for x in previous}
    for x in current:x["comparison"]=p.change(x["total"],prev_map[x["module"]]["total"])
    daily=[dictrow(x) for x in s.execute(select(r.c.day,r.c.module,norm_status(r.c.status).label("status"),func.count().label("count")).where(in_scope(r,module),dated(r,start,end)).group_by(r.c.day,r.c.module,norm_status(r.c.status)).order_by(r.c.day,r.c.module,norm_status(r.c.status))).all()]
    created,posted,activity_rows=activity(s,cid,start,end,module)
    back=backlog(s,r,module,now)
    ev=evidence_summary(s,cid,r,start,end,module)
    bank=bank_summary(s,cid,start,end,now)
    tasks=task_summary(s,cid,module,now,actor,workload=workload)
    support=support_summary(s,cid,module,start,end)
    # Personal activity is not captured in company history.
    mine=tasks.pop("my_active")
    summary=dict(total=cur["total"],**cur["counts"],backlog=sum(x["total"] for x in back),bank_unmatched=bank["unmatched_current"],task_overdue=tasks["overdue"],evidence_missing=sum(x["missing"] for x in ev))
    payload=p.normalized(dict(schema_version=1,company_id=cid,period=dict(start=start,end=end,previous_start=prev_start,previous_end=prev_end,module=module),observed_on=now,summary=summary,overview=cur,comparison=p.change(cur["total"],prev["total"]),previous=prev,modules=current,activity=activity_rows,trend=p.trend(start,end,daily,created,posted),backlog=back,evidence=ev,bank=bank,tasks=tasks,support=support))
    return payload,mine
def visible_company_ids(s,user,actor,*,manager=False,limit=1000):
    u=live_user(s,actor["id"])
    q=s.query(db.Client.id,db.Client.nama).filter(db.Client.deleted_at.is_(None))
    if u.role not in ("tahap_5","super_admin") or user.get("role") not in ("tahap_5","super_admin"):
        q=q.join(db.UserClientAccess,db.UserClientAccess.client_id==db.Client.id).filter(db.UserClientAccess.user_id==actor["id"],db.UserClientAccess.active.is_(True))
    rows=q.order_by(db.Client.nama,db.Client.id).limit(limit+1).all()
    if len(rows)>limit:fail("Company list exceeds the supported access scan. Narrow your company access or use native modules.",413)
    result=[]
    from fastapi import HTTPException
    for ident,name in rows:
        try:cid,a=company(s,user,ident)
        except HTTPException as e:
            if e.status_code in (403,404):continue
            raise
        if not manager or a["level"]>=4:result.append(dict(id=cid,name=name,level=a["level"]))
    return result
def intercompany_meta(s,user,cid,actor,start,end):
    # Cross-tenant counts are only returned live, never inside shared company snapshots.
    # Check actual counterparties in scope rather than scanning the entire client directory.
    from fastapi import HTTPException
    x=IntercompanyPair
    date_filter=or_(and_(x.left_day>=start,x.left_day<=end),and_(x.right_day>=start,x.right_day<=end))
    other=case((x.left_client_id==cid,x.right_client_id),else_=x.left_client_id).label("counterparty")
    candidates=s.query(other).filter(or_(x.left_client_id==cid,x.right_client_id==cid),date_filter).distinct().limit(201).all()
    if len(candidates)>200:return None
    allowed=[]
    for ident, in candidates:
        try:c,_=company(s,user,ident)
        except HTTPException as e:
            if e.status_code in (403,404):continue
            raise
        allowed.append(c)
    scope=or_(and_(x.left_client_id==cid,x.right_client_id.in_(allowed)),and_(x.right_client_id==cid,x.left_client_id.in_(allowed)))
    return count_status(s,x,[scope,date_filter])
@router.get("/overview")
def overview(management_client_id:UUID,start:date,end:date,module:Module="all",user=Depends(input_user)):
    validate(start,end)
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id)
        payload,mine=dashboard(s,cid,actor,start,end,module)
        # Avoid per-company history disclosure: live pair counts not captured/exported.
        return sukses(data=dict(data=payload,digest=p.digest(payload),actor=actor,my_active=mine,intercompany=intercompany_meta(s,user,cid,actor,start,end),observed_at=datetime.now(timezone.utc)))

def source_drill(s,cid,start,end,module,kind,group,age,evidence,bank_state,bank_scope,task_state,q,offset,limit):
    now=today()
    if kind=="tasks":
        query=task_base(s,cid,module)
        if task_state!="all":query=query.filter(Task.status.in_(TASK_ACTIVE))
        if task_state=="overdue":query=query.filter(Task.due_date<now)
        elif task_state=="due_today":query=query.filter(Task.due_date==now)
        elif task_state=="unassigned":query=query.filter(Task.assignee_id.is_(None))
        elif task_state=="ready_for_review":query=query.filter(Task.status=="ready_for_review")
        if q.strip():
            needle="%"+escape_like(q.strip())+"%"
            query=query.filter(or_(*(col.ilike(needle,escape="\\") for col in (Task.source_number,Task.title,Task.assignee_name))))
        total=query.count()
        # Fetch only projected columns, never private task notes or snapshots.
        rows=query.with_entities(Task.id,Task.module,Task.resource_id,Task.source_number,Task.source_date,Task.title,Task.status,Task.due_date,Task.priority,Task.assignee_name).order_by(Task.due_date.asc().nulls_last(),Task.id).offset(offset).limit(limit).all()
        return total,[dict(id=x.id,module=x.module,resource_id=x.resource_id,number=x.source_number,day=x.source_date,description=x.title,status=x.status,due_date=x.due_date,assignee=x.assignee_name,priority=x.priority) for x in rows]
    r=records(cid);cond=[];extra=[]
    if kind=="bank":
        cond.append(r.c.module=="bank-feed")
        if bank_scope=="current":cond.append(r.c.day<=now)
        elif bank_scope=="older":cond.append(r.c.day<start)
        else:cond.append(dated(r,start,end))
        if bank_state=="unknown":cond.append(or_(r.c.status.is_(None),~r.c.status.in_(("matched","unmatched","ignored"))))
        elif bank_state!="all":cond.append(r.c.status==bank_state)
        # Raw bank-feed amount is statement currency; do not display V4 IDR label.
        # Map currency from native FX marker, not from V4 record.
        M=db.BankCashMutation;FX=db.FxBankAccount
        curr=select(FX.currency).join(M,and_(M.client_id==cid,M.bank_coa_id==FX.coa_id)).where(FX.client_id==cid,M.id==r.c.id).correlate(r).limit(1).scalar_subquery()
        extra.append(func.coalesce(curr,"IDR").label("statement_currency"))
    else:
        cond.append(in_scope(r,module))
        if kind=="backlog":
            cond.append(backlog_condition(r,now,module))
            if age!="all":cond.append(age_expr(r.c.day,now)==age)
        else:cond.append(dated(r,start,end))
        if group!="all":cond.append(status_bucket(r.c.status)==group)
        if kind=="evidence":
            ex=evidence_expr(s,cid,r,module)
            if evidence!="all":cond.append(ex==evidence)
            extra.append(ex.label("coverage"))
        if kind=="backlog":extra.append(age_expr(r.c.day,now).label("age"))
    if q.strip():
        needle="%"+escape_like(q.strip())+"%"
        cond.append(or_(*(x.ilike(needle,escape="\\") for x in (r.c.number,r.c.reference,r.c.party,r.c.description))))
    total=s.execute(select(func.count()).select_from(r).where(*cond)).scalar_one()
    # Select only projected metadata. Stable pagination by module and ID.
    columns=[r.c.id,r.c.module,r.c.number,r.c.day,r.c.party,r.c.description,r.c.status,r.c.amount,r.c.currency]
    order=(r.c.day.asc().nulls_first(),r.c.module,r.c.id) if kind=="backlog" else (r.c.day.desc().nulls_last(),r.c.module,r.c.id)
    rows=[dictrow(x) for x in s.execute(select(*columns,*extra).where(*cond).order_by(*order).offset(offset).limit(limit)).all()]
    for row in rows:
        if kind=="bank":row["currency"]=row.pop("statement_currency")
        row["bucket"]=p.bucket(row["status"]) if kind!="bank" else None
    return total,rows
@router.get("/drill")
def drill(management_client_id:UUID,start:date,end:date,module:Module="all",kind:Drill="documents",group:Group="all",age:Age="all",evidence:EvidenceState="all",bank_state:BankState="all",bank_scope:Literal["period","current","older"]="period",task_state:TaskState="active",q:str=Query("",max_length=150),page:int=Query(1,ge=1,le=100000),user=Depends(input_user)):
    validate(start,end)
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id)
        total,rows=source_drill(s,cid,start,end,module,kind,group,age,evidence,bank_state,bank_scope,task_state,q,(page-1)*30,30)
        return sukses(data=dict(rows=p.normalized(rows),total=total,page=page))
@router.get("/drill.csv")
def drill_export(management_client_id:UUID,start:date,end:date,module:Module="all",kind:Drill="documents",group:Group="all",age:Age="all",evidence:EvidenceState="all",bank_state:BankState="all",bank_scope:Literal["period","current","older"]="period",task_state:TaskState="active",q:str=Query("",max_length=150),user=Depends(input_user)):
    validate(start,end)
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id)
        total,rows=source_drill(s,cid,start,end,module,kind,group,age,evidence,bank_state,bank_scope,task_state,q,0,5001)
        if total>5000:fail("Over 5,000 drill records. Narrow filters before export.",413)
        cols=["id","module","resource_id","number","day","party","description","status","bucket","amount","currency","age","coverage","due_date","priority","assignee"]
        f=io.StringIO();w=csv.writer(f);w.writerow(cols)
        for r in rows:w.writerow([p.safe_text(r.get(k)) if r.get(k) is not None else "" for k in cols])
        return Response(f.getvalue().encode("utf-8-sig"),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=v14-drill.csv","Cache-Control":"private, no-store"})

@router.get("/portfolio/options")
def portfolio_options(management_client_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id);ensure_manager(actor)
        return sukses(data=visible_company_ids(s,user,actor,manager=True))
class PortfolioIn(BaseModel):
    management_client_id:UUID
    companies:list[UUID]=Field(min_length=1,max_length=p.MAX_PORTFOLIO)
    start:date
    end:date
    module:Module="all"
@router.post("/portfolio")
def portfolio(body:PortfolioIn,user=Depends(input_user)):
    validate(body.start,body.end)
    ids=[str(x) for x in body.companies]
    if len(set(ids))!=len(ids):fail("Select distinct companies.")
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,body.management_client_id);ensure_manager(actor)
        # Validate all requested companies before any data is returned. No partial access.
        authorized=[]
        for ident in ids:
            c,a=company(s,user,ident);ensure_manager(a);authorized.append((c,a))
        names=dict(s.query(db.Client.id,db.Client.nama).filter(db.Client.id.in_(ids)).all())
        prior_start,prior_end=validate(body.start,body.end);now=today()
        result=[]
        for c,a in authorized:
            r=records(c)
            cur=p.totals(p.summarize(group_rows(s,r,body.start,body.end,body.module),modules(body.module)))
            prior=p.totals(p.summarize(group_rows(s,r,prior_start,prior_end,body.module),modules(body.module)))
            back=backlog(s,r,body.module,now)
            task=task_summary(s,c,body.module,now,a,workload=False)
            bank=bank_summary(s,c,body.start,body.end,now)
            result.append(dict(id=c,name=names.get(c,c),overview=cur,comparison=p.change(cur["total"],prior["total"]),backlog=sum(x["total"] for x in back),task_active=task["active"],task_overdue=task["overdue"],bank_unmatched=bank["unmatched_current"]))
        return sukses(data=dict(rows=result,period=dict(start=body.start,end=body.end,module=body.module),observed_on=now))

def snapshot_meta(x):
    return {k:getattr(x,k) for k in ("id","period_start","period_end","module","digest","note","captured_by","captured_by_name","created_at")}
@router.get("/snapshots")
def snapshots(management_client_id:UUID,start:date,end:date,module:Module="all",page:int=Query(1,ge=1,le=10000),user=Depends(input_user)):
    validate(start,end)
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id);ensure_manager(actor)
        from sqlalchemy.orm import defer
        q=s.query(Snapshot).options(defer(Snapshot.payload)).filter_by(client_id=cid,period_start=start,period_end=end,module=module)
        return sukses(data=dict(rows=[snapshot_meta(x) for x in q.order_by(Snapshot.created_at.desc(),Snapshot.id.desc()).offset((page-1)*20).limit(20).all()],total=q.count(),page=page))
class SnapshotIn(BaseModel):
    management_client_id:UUID
    start:date
    end:date
    module:Module="all"
    expected_digest:str=Field(pattern=r"^[0-9a-f]{64}$")
    note:str=Field(min_length=10,max_length=1000)
@router.post("/snapshots")
def capture(body:SnapshotIn,user=Depends(input_user)):
    validate(body.start,body.end)
    if len(body.note.strip())<10:fail("Enter a meaningful management observation.")
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,body.management_client_id);ensure_manager(actor)
        payload,_=dashboard(s,cid,actor,body.start,body.end,body.module)
        digest=p.digest(payload)
        if digest!=body.expected_digest:fail("Dashboard values changed. Refresh and review the new observation before saving.",409)
        item=Snapshot(client_id=cid,period_start=body.start,period_end=body.end,module=body.module,digest=digest,note=body.note.strip(),captured_by=actor["id"],captured_by_name=actor["name"],payload=payload)
        s.add(item);s.flush();out=snapshot_meta(item);s.commit();return sukses(data=out)
def get_snapshot(s,cid,ident):
    x=s.query(Snapshot).filter_by(client_id=cid,id=str(ident)).first()
    if not x:fail("Snapshot not found for this company.",404)
    return x
@router.get("/snapshots/{ident}")
def snapshot_detail(ident:UUID,management_client_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id);ensure_manager(actor)
        obj=get_snapshot(s,cid,ident);current,_=dashboard(s,cid,actor,obj.period_start,obj.period_end,obj.module)
        return sukses(data=dict(snapshot=snapshot_meta(obj),data=obj.payload,current_digest=p.digest(current),changes=p.snapshot_compare(obj.payload["summary"],current["summary"])))
def xlsx_response(data,observation=None):
    from .analytics_export_v14 import make_workbook
    content=make_workbook(data,observation)
    return Response(content,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",headers={"Content-Disposition":"attachment; filename=v14-management-pack.xlsx","Cache-Control":"private, no-store"})
@router.get("/management.xlsx")
def export_management(management_client_id:UUID,start:date,end:date,module:Module="all",user=Depends(input_user)):
    validate(start,end)
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id)
        payload,_=dashboard(s,cid,actor,start,end,module)
        return xlsx_response(payload)
@router.get("/snapshots/{ident}/management.xlsx")
def export_snapshot(ident:UUID,management_client_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id);ensure_manager(actor)
        obj=get_snapshot(s,cid,ident)
        return xlsx_response(obj.payload,snapshot_meta(obj))
