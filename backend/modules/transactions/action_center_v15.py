"""Read-only prioritized work queues; task creation stays in V10."""
from datetime import date,timedelta
from typing import Literal
from uuid import UUID
import csv,io
from fastapi import APIRouter,Depends,Query
from fastapi.responses import Response
from pydantic import BaseModel,Field
from sqlalchemy import select,func,case,and_,or_,literal,text
from sqlalchemy.exc import IntegrityError
import db_client as db
from ..management.clients_v1 import _require_level_v1
from ..api_response import sukses
from .advanced_v1 import records,dictrow,escape_like
from .advanced_models import WorkspacePreference as View
from .operations_v11_13 import company,read_tx
from .analytics_v14 import in_scope,dated,status_bucket,evidence_expr,norm_status
from .analytics_policy_v14 import ACTIVE,normalized
from .task_hub_v10 import fail
from .task_models_v10 import TransactionTask as Task
from .task_policy_v10 import ACTIVE as TASK_ACTIVE
from .je_controls import today
from . import action_policy_v15 as p

router=APIRouter(prefix="/api/v1/transactions/advanced/action-center",tags=["transaction-action-center-v15"])
input_user=_require_level_v1(3)
Module=Literal["all","sales","purchase","bank-cash","journal-entry","other"]
Queue=Literal["review","ready","issues","aging","missing_evidence","awaiting_evidence","bank_unmatched","bank_low","bank_invalid","my_tasks","overdue","due_today","unassigned","blocked","task_review"]
Mode=Literal["header","month","last30","custom"]
VIEW_KIND="v15-action-view"

def filters(queue,module,mode,start,end,only_new,q,now):
    try:
        q=p.validate_filters(queue,module,only_new,q)
        start,end=p.period(mode,start,end,now)
    except ValueError as e:fail(str(e))
    return start,end,q

def search(cols,q):
    return or_(*(x.ilike("%"+escape_like(q)+"%",escape="\\") for x in cols))

def doc_conditions(s,cid,r,module,start,end,now,*,evidence_needed=True):
    group=status_bucket(r.c.status)
    current=and_(group.in_(ACTIVE),or_(r.c.day<=now,r.c.day.is_(None)))
    result={
        "review":and_(current,group=="review"),
        "ready":and_(current,group=="ready"),
        "issues":and_(current,group.in_(("issues","unknown"))),
        "aging":and_(current,or_(r.c.day.is_(None),r.c.day<=now-timedelta(days=p.AGE_DAYS))),
    }
    if evidence_needed:
        ev=evidence_expr(s,cid,r,module)
        cohort=and_(dated(r,start,end),group!="terminal")
        result.update(missing_evidence=and_(cohort,ev=="missing"),awaiting_evidence=and_(cohort,ev=="awaiting_review"))
    return result

def bank_conditions(M,cid,start,end,now):
    B=db.BankCashTransaction
    posted=select(B.id).where(B.client_id==cid,B.id==M.transaction_id,B.deleted_at.is_(None),norm_status(B.status)=="posted").correlate(M).exists()
    cohort=and_(M.mutation_date>=start,M.mutation_date<=end)
    return {
        "bank_unmatched":and_(M.status=="unmatched",M.mutation_date<=now),
        "bank_low":and_(cohort,M.confidence=="low",M.status!="ignored"),
        "bank_invalid":and_(cohort,M.status=="matched",~posted),
    }

def task_conditions(actor,now):
    return {
        "my_tasks":Task.assignee_id==actor["id"],
        "overdue":Task.due_date<now,
        "due_today":Task.due_date==now,
        "unassigned":Task.assignee_id.is_(None),
        "blocked":Task.status=="blocked",
        "task_review":Task.status=="ready_for_review",
    }

def aggregate(s,source,where,conditions):
    # Conditional aggregates replace a query per queue. No union of amounts.
    row=s.execute(select(*(func.count().filter(cond).label(key) for key,cond in conditions.items())).select_from(source).where(*where)).one()
    return dictrow(row)

@router.get("/summary")
def summary(management_client_id:UUID,module:Module="all",mode:Mode="month",start:date|None=None,end:date|None=None,user=Depends(input_user)):
    now=today();start,end,_=filters("review",module,mode,start,end,False,"",now)
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id);r=records(cid)
        docs=aggregate(s,r,[in_scope(r,module),or_(r.c.day<=now,r.c.day.is_(None))],doc_conditions(s,cid,r,module,start,end,now,evidence_needed=False))
        # Restrict evidence correlation to the requested cohort, not all historical backlog.
        ev=evidence_expr(s,cid,r,module).label("coverage")
        coverage=select(ev).select_from(r).where(in_scope(r,module),dated(r,start,end),status_bucket(r.c.status)!="terminal").subquery()
        evidence_counts=dict(s.execute(select(coverage.c.coverage,func.count()).group_by(coverage.c.coverage)).all())
        docs.update(missing_evidence=evidence_counts.get("missing",0),awaiting_evidence=evidence_counts.get("awaiting_review",0))
        M=db.BankCashMutation
        bank=aggregate(s,M,[M.client_id==cid,M.deleted_at.is_(None),M.mutation_date<=now],bank_conditions(M,cid,start,end,now))
        tasks=aggregate(s,Task,[Task.client_id==cid,Task.status.in_(TASK_ACTIVE),*([] if module=="all" else [Task.module==module])],task_conditions(actor,now))
        return sukses(data=normalized(dict(actor=actor,counts={**docs,**bank,**tasks},today=now,start=start,end=end)))

def queue_query(s,cid,actor,queue,module,start,end,now,only_new,q):
    family,kind=p.QUEUES[queue]
    if family=="documents":
        r=records(cid)
        existing=select(Task.id).where(Task.client_id==cid,Task.module==r.c.module,Task.resource_id==r.c.id,Task.kind==kind,Task.status.in_(TASK_ACTIVE)).correlate(r).limit(1).scalar_subquery()
        cond=[in_scope(r,module),doc_conditions(s,cid,r,module,start,end,now,evidence_needed=queue.endswith("evidence"))[queue]]
        if only_new:cond.append(existing.is_(None))
        if q:cond.append(search((r.c.number,r.c.reference,r.c.party,r.c.description),q))
        cols=[r.c.id,r.c.module,r.c.number,r.c.day,r.c.party,r.c.description,r.c.status,r.c.amount,r.c.currency,existing.label("task_id")]
        return r,cond,cols,(r.c.day.asc().nulls_first(),r.c.module,r.c.id)
    if family=="bank":
        M=db.BankCashMutation;FX=db.FxBankAccount
        currency=select(FX.currency).where(FX.client_id==cid,FX.coa_id==M.bank_coa_id).correlate(M).limit(1).scalar_subquery()
        cond=[M.client_id==cid,M.deleted_at.is_(None),bank_conditions(M,cid,start,end,now)[queue]]
        if q:cond.append(search((M.reference,M.description),q))
        cols=[M.id,literal("bank-feed").label("module"),M.reference.label("number"),M.mutation_date.label("day"),M.description,M.status,(M.credit-M.debit).label("amount"),func.coalesce(currency,"IDR").label("currency"),M.confidence]
        return M,cond,cols,(M.mutation_date,M.id)
    cond=[Task.client_id==cid,Task.status.in_(TASK_ACTIVE),task_conditions(actor,now)[queue]]
    if module!="all":cond.append(Task.module==module)
    if q:cond.append(search((Task.source_number,Task.title,Task.assignee_name),q))
    priority=case((Task.priority=="urgent",0),(Task.priority=="high",1),(Task.priority=="normal",2),else_=3)
    cols=[Task.id,Task.module,Task.resource_id,Task.source_number.label("number"),Task.source_date.label("day"),Task.title.label("description"),Task.status,Task.priority,Task.due_date,Task.assignee_name,Task.kind]
    return Task,cond,cols,(priority,Task.due_date.asc().nulls_last(),Task.created_at,Task.id)

def fetch(s,cid,actor,queue,module,start,end,now,only_new,q,offset,limit):
    src,cond,cols,order=queue_query(s,cid,actor,queue,module,start,end,now,only_new,q)
    total=s.execute(select(func.count()).select_from(src).where(*cond)).scalar_one()
    rows=[dictrow(x) for x in s.execute(select(*cols).select_from(src).where(*cond).order_by(*order).offset(offset).limit(limit)).all()]
    return total,rows

@router.get("/queue")
def get_queue(management_client_id:UUID,queue:Queue="review",module:Module="all",mode:Mode="month",start:date|None=None,end:date|None=None,only_new:bool=False,q:str=Query("",max_length=150),page:int=Query(1,ge=1,le=10000),user=Depends(input_user)):
    now=today();start,end,q=filters(queue,module,mode,start,end,only_new,q,now)
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id)
        total,rows=fetch(s,cid,actor,queue,module,start,end,now,only_new,q,(page-1)*p.PAGE_SIZE,p.PAGE_SIZE)
        return sukses(data=normalized(dict(rows=rows,total=total,page=page,queue=queue,task_kind=p.QUEUES[queue][1],start=start,end=end,today=now)))

@router.get("/queue.csv")
def export_queue(management_client_id:UUID,queue:Queue="review",module:Module="all",mode:Mode="month",start:date|None=None,end:date|None=None,only_new:bool=False,q:str=Query("",max_length=150),user=Depends(input_user)):
    now=today();start,end,q=filters(queue,module,mode,start,end,only_new,q,now)
    with db.SessionLocal() as s:
        read_tx(s);cid,actor=company(s,user,management_client_id)
        total,rows=fetch(s,cid,actor,queue,module,start,end,now,only_new,q,0,p.MAX_EXPORT+1)
        if total>p.MAX_EXPORT:fail("More than 5,000 records. Narrow the filter before export.",413)
        cols=("id","module","resource_id","number","day","party","description","status","amount","currency","confidence","task_id","kind","priority","due_date","assignee_name")
        out=io.StringIO();w=csv.writer(out);w.writerow(["queue",*cols])
        for row in rows:w.writerow([queue,*[p.safe_csv(row.get(c)) for c in cols]])
        return Response(out.getvalue().encode("utf-8-sig"),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=v15-action-queue.csv","Cache-Control":"private, no-store"})

class ViewIn(BaseModel):
    management_client_id:UUID
    name:str=Field(min_length=1,max_length=80)
    queue:Queue
    module:Module="all"
    mode:Mode="month"
    start:date|None=None
    end:date|None=None
    only_new:bool=False
    q:str=Field("",max_length=150)

def views(s,cid,actor):
    return s.query(View).filter_by(client_id=cid,user_id=actor["id"],kind=VIEW_KIND)
def view_dict(x):return dict(id=x.id,name=x.name,payload=x.payload,updated_at=x.updated_at)

@router.get("/views")
def list_views(management_client_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        cid,actor=company(s,user,management_client_id)
        return sukses(data=[view_dict(x) for x in views(s,cid,actor).order_by(View.updated_at.desc(),View.id).limit(p.MAX_VIEWS).all()])

@router.post("/views")
def save_view(body:ViewIn,user=Depends(input_user)):
    now=today();start,end,q=filters(body.queue,body.module,body.mode,body.start,body.end,body.only_new,body.q,now)
    try:
        name=p.name(body.name)
        saved=p.view_payload(body.queue,body.module,body.mode,start,end,body.only_new,q,now)
    except ValueError as e:fail(str(e))
    with db.SessionLocal() as s:
        cid,actor=company(s,user,body.management_client_id)
        s.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":f"v15-views:{cid}:{actor['id']}"})
        base=views(s,cid,actor)
        if base.filter(View.name==name).first():fail("A view with this name already exists; choose another name or delete the old view.",409)
        if base.count()>=p.MAX_VIEWS:fail("Maximum 20 personal views. Delete a view before saving another.",409)
        x=View(client_id=cid,user_id=actor["id"],kind=VIEW_KIND,name=name,payload=saved)
        try:s.add(x);s.flush();result=view_dict(x);s.commit()
        except IntegrityError:s.rollback();fail("View could not be saved; refresh your saved views.",409)
        return sukses(data=result)

@router.delete("/views/{ident}")
def delete_view(ident:UUID,management_client_id:UUID,user=Depends(input_user)):
    with db.SessionLocal() as s:
        cid,actor=company(s,user,management_client_id)
        x=views(s,cid,actor).filter(View.id==str(ident)).first()
        if not x:fail("Personal view not found.",404)
        s.delete(x);s.commit()
        return sukses(data=dict(id=str(ident)))
