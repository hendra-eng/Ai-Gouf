"""V10 independent team workflow; no mutations to native transaction tables."""
from .final_access import require_company
from datetime import date,timedelta
from collections import defaultdict
from io import StringIO
from typing import Literal
from uuid import UUID
import csv,json
from fastapi import APIRouter,Depends,HTTPException,Query
from fastapi.responses import Response
from pydantic import BaseModel,Field
from sqlalchemy import and_,or_,func,case,select,text
from sqlalchemy.exc import IntegrityError
import db_client as db
from ..management.clients_v1 import _require_level_v1
from ..auth.core import role_level,client_role_level
from ..api_response import sukses
from .advanced_v1 import records,get_record,get_resource,dictrow,escape_like,utcnow
from .advanced_policy import REVIEW,READY,ISSUES,POSTED
from .je_controls import company_access,today
from .advanced_models import TransactionAudit
from .evidence_models_v9 import EvidenceFile,EvidenceRule
from .evidence_policy_v9 import coverage
from .import_center_models import ImportTarget,ImportBatch
from .task_models_v10 import TransactionTask as T,TaskEvent as E
from . import task_policy_v10 as p

router=APIRouter(prefix="/api/v1/transactions/advanced/tasks",tags=["transaction-tasks-v10"])
Module=Literal["sales","purchase","bank-cash","journal-entry","other"]
Kind=Literal["review","correction","evidence","reconciliation","follow_up"]
Priority=Literal["low","normal","high","urgent"]
State=Literal["all","active","open","in_progress","blocked","ready_for_review","completed","cancelled"]
Scope=Literal["all","mine","unassigned","reviewable","created"]
Due=Literal["all","overdue","today","upcoming","no_due","closed"]
Action=Literal["claim","assign","plan","start","block","checklist","submit","resume","return","complete","cancel","reopen","comment"]
U,A=db.User,db.UserClientAccess
def fail(msg,status=422):raise HTTPException(status,msg)

def live_user(s,uid):
    return s.query(U).filter(U.id_user==str(uid),U.deleted_at.is_(None),U.is_active.is_(True)).first()
def mapping(s,cid,uid):
    return s.query(A).filter(A.client_id==cid,A.user_id==str(uid),A.active.is_(True)).first()
def permitted_level(s,cid,u,token_level=None):
    firm=role_level(u.role) if token_level is None else min(role_level(u.role),token_level)
    member=mapping(s,cid,u.id_user)
    return p.effective_level(firm,client_role_level(member.access_role) if member else None,global_access(u.role))
def global_access(role):return role in ("tahap_5","super_admin")
def access(s,user,cid):
    cid=str(cid)
    try:uid=str(UUID(str(user["id"])))
    except (ValueError,TypeError,KeyError):fail("Named user required for work tracking.",403)
    company_access(user,cid)
    u=live_user(s,uid)
    if not u:fail("User account is unavailable.",403)
    level=require_company(user,cid,3,s)
    if level<3:fail("Current company work access denied. Input firm role and an eligible client role (1–7) are required.",403)
    return cid,dict(id=uid,name=(u.nama_user or u.username or "")[:255],level=level)
def eligible(s,cid,target,actor_id):
    if target is None:return None,None
    u=live_user(s,target)
    if not u or permitted_level(s,cid,u)<3 or not (mapping(s,cid,target) or str(target)==str(actor_id) and global_access(u.role)):
        fail("Assignee must be an active input user mapped to this company (global users may select themselves).",403)
    return str(u.id_user),(u.nama_user or u.username or "")[:255]
def still_eligible(s,cid,target):
    if not target:return False
    u=live_user(s,target)
    return bool(u and permitted_level(s,cid,u)>=3)
def lock(s,cid,module,ident,kind):
    s.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":f"v10-task:{cid}:{module}:{ident}:{kind}"})
def task_get(s,cid,ident,for_update=False):
    q=s.query(T).filter(T.client_id==cid,T.id==str(ident))
    t=(q.populate_existing().with_for_update() if for_update else q).first()
    if not t:fail("Task not found in this company.",404)
    return t
def event_dict(e):
    return {k:getattr(e,k) for k in ("id","action","revision","note","actor_id","actor_name","before_state","after_state","created_at")}
FIELDS=("id","module","resource_id","source_number","source_date","kind","title","description","status","priority","due_date","assignee_id","assignee_name","checklist","created_by","created_by_name","created_at","updated_at","revision","submitted_by","submitted_at","submitted_fingerprint","submitted_snapshot","closed_by","closed_at","last_note")
def task_dict(t):
    row={k:getattr(t,k) for k in FIELDS}
    row.update(progress=p.progress(t.checklist),due_state=p.due_state(t.status,t.due_date,today()))
    return row
def json_dict(x):
    return json.loads(json.dumps(x,default=lambda v:str(v) if p.json_scalar(v) is v else p.json_scalar(v),ensure_ascii=False))
def event_state(t):
    return json_dict(task_dict(t))
def write_event(s,t,actor,action,before,note):
    s.add(E(client_id=t.client_id,task_id=t.id,revision=t.revision,action=action,note=note,before_state=before,after_state=event_state(t),actor_id=actor["id"],actor_name=actor["name"]))
    s.add(TransactionAudit(client_id=t.client_id,module=t.module,resource_id=t.resource_id,event="TASK_V10_"+action.upper(),before={"status":before["status"]} if before else None,after={"task_id":t.id,"status":t.status,"revision":t.revision},actor_id=actor["id"]))

def source_data(s,cid,module,ident,kind,lock_source=False):
    """Native header + latest non-task/evidence audit event + V9 evidence state for evidence tasks."""
    try:
        obj=get_resource(s,cid,module,ident,lock_source)
        r=get_record(s,cid,module,ident)
    except HTTPException as e:
        if e.status_code==404:return None
        raise
    rule=s.get(EvidenceRule,(cid,module))
    docs=s.query(EvidenceFile.id,EvidenceFile.category,EvidenceFile.status,EvidenceFile.revision,EvidenceFile.sha256).filter(EvidenceFile.client_id==cid,EvidenceFile.module==module,EvidenceFile.resource_id==str(ident)).order_by(EvidenceFile.id).all()
    evidence_docs=[dictrow(x) for x in docs]
    ev=coverage(rule.required if rule else [],evidence_docs)
    evidence_snapshot=dict(rule_revision=rule.revision if rule else 0,required=ev["required"],documents=evidence_docs) if kind=="evidence" else None
    snap=p.source_snapshot(r,getattr(obj,"edited_at",None) or getattr(obj,"updated_at",None),evidence_snapshot)
    latest=s.query(TransactionAudit.id).filter(TransactionAudit.client_id==cid,TransactionAudit.module==module,TransactionAudit.resource_id==str(ident),~TransactionAudit.event.startswith("TASK_V10_",autoescape=True),~TransactionAudit.event.startswith("EVIDENCE_V9_",autoescape=True),~TransactionAudit.event.startswith("SMART_V11_",autoescape=True)).order_by(TransactionAudit.created_at.desc(),TransactionAudit.id.desc()).first()
    snap["latest_native_audit_id"]=str(latest[0]) if latest else None
    snap=json_dict(snap)
    origin=s.query(ImportTarget.batch_id,ImportBatch.filename).join(ImportBatch,ImportBatch.id==ImportTarget.batch_id).filter(ImportTarget.client_id==cid,ImportBatch.client_id==cid,ImportTarget.module==module,ImportTarget.resource_id==str(ident)).first()
    return dict(record=r,snapshot=snap,fingerprint=p.digest(snap),evidence=ev,import_origin=dictrow(origin) if origin else None)

def source_map(s,cid,rows):
    if not rows:return {}
    r=records(cid)
    ids=list({str(t.resource_id) for t in rows})
    result=s.execute(select(r).where(r.c.id.in_(ids),r.c.module.in_(p.MODULES))).all()
    return {(x.module,str(x.id)):dictrow(x) for x in result}

def list_dict(t,sources):
    out=task_dict(t);r=sources.get((t.module,str(t.resource_id)))
    out["source"]=r;out["source_available"]=r is not None
    return out

@router.get("/options")
def options(management_client_id:UUID,user=Depends(_require_level_v1(3))):
    with db.SessionLocal() as s:
        cid,actor=access(s,user,management_client_id)
        # Do not expose unmapped global administrators to other companies.
        q=s.query(U.id_user,U.nama_user,U.username,U.role,A.access_role).select_from(U).outerjoin(A,and_(A.user_id==U.id_user,A.client_id==cid,A.active.is_(True))).filter(U.deleted_at.is_(None),or_(A.id.is_not(None),U.id_user==actor["id"])).order_by(U.nama_user,U.id_user).all()
        members=[dict(id=x.id_user,name=x.nama_user or x.username,role=x.role) for x in q if p.effective_level(role_level(x.role),client_role_level(x.access_role),global_access(x.role))>=3]
        return sukses(data=dict(actor=actor,members=members,templates={k:p.checklist(k) for k in p.KINDS},priorities=list(p.PRIORITIES),today=today()))

@router.get("/candidates")
def candidates(management_client_id:UUID,kind:Kind,module:Module|None=None,bucket:Literal["all","review","ready","issues","posted"]="all",start:date|None=None,end:date|None=None,q:str=Query("",max_length=150),page:int=Query(1,ge=1,le=10000),exclude_existing:bool=False,user=Depends(_require_level_v1(3))):
    if start and end and (end<start or (end-start).days>365):fail("Choose a valid source date range of at most 366 days.")
    with db.SessionLocal() as s:
        cid,actor=access(s,user,management_client_id)
        r=records(cid);cond=[r.c.module.in_(p.MODULES)]
        if module:cond.append(r.c.module==module)
        if start:cond.append(r.c.day>=start)
        if end:cond.append(r.c.day<=end)
        if bucket!="all":cond.append(r.c.status.in_({"review":REVIEW,"ready":READY,"issues":ISSUES,"posted":POSTED}[bucket]))
        if q.strip():
            needle="%"+escape_like(q.strip())+"%"
            cond.append(or_(*(x.ilike(needle,escape="\\") for x in (r.c.number,r.c.reference,r.c.party,r.c.description))))
        if exclude_existing:
            cond.append(~select(T.id).where(T.client_id==cid,T.module==r.c.module,T.resource_id==r.c.id,T.kind==kind,T.status.in_(p.ACTIVE)).correlate(r).exists())
        total=s.execute(select(func.count()).select_from(r).where(*cond)).scalar_one()
        raw=s.execute(select(r).where(*cond).order_by(r.c.day.desc().nulls_last(),r.c.module,r.c.id).offset((page-1)*30).limit(30)).all()
        rows=[dictrow(x) for x in raw];existing={}
        if rows:
            for t in s.query(T.id,T.module,T.resource_id,T.status).filter(T.client_id==cid,T.kind==kind,T.status.in_(p.ACTIVE),T.resource_id.in_([x["id"] for x in rows])).all():
                existing[(t.module,str(t.resource_id))]=dict(id=t.id,status=t.status)
        for row in rows:row["existing_task"]=existing.get((row["module"],str(row["id"])))
        return sukses(data=dict(rows=rows,total=total,page=page))

@router.get("/batch/{batch_id}")
def batch_candidates(batch_id:UUID,management_client_id:UUID,kind:Kind,page:int=Query(1,ge=1,le=20),user=Depends(_require_level_v1(3))):
    """Pick real native draft targets of a committed V8 batch without reading the uploaded file."""
    with db.SessionLocal() as s:
        cid,actor=access(s,user,management_client_id)
        batch=s.query(ImportBatch.id,ImportBatch.module,ImportBatch.filename,ImportBatch.status).filter(ImportBatch.client_id==cid,ImportBatch.id==str(batch_id)).first()
        if not batch:fail("Import batch not found in this company.",404)
        if batch.status!="committed":fail("Only a committed import batch has native task sources.",409)
        targets=s.query(ImportTarget.module,ImportTarget.resource_id,ImportTarget.row_numbers).filter(ImportTarget.client_id==cid,ImportTarget.batch_id==str(batch_id),ImportTarget.module==batch.module).order_by(ImportTarget.number,ImportTarget.resource_id).limit(301).all()
        if len(targets)>300:fail("Batch exceeds the import batch limit; use ordinary source search.",409)
        ids=[x.resource_id for x in targets];r=records(cid)
        native={str(x.id):dictrow(x) for x in s.execute(select(r).where(r.c.module==batch.module,r.c.id.in_(ids))).all()} if ids else {}
        active={str(x.resource_id):dict(id=x.id,status=x.status) for x in s.query(T.resource_id,T.id,T.status).filter(T.client_id==cid,T.module==batch.module,T.kind==kind,T.status.in_(p.ACTIVE),T.resource_id.in_(ids)).all()} if ids else {}
        result=[]
        for t in targets:
            key=str(t.resource_id)
            if key in native:
                result.append(dict(native[key],existing_task=active.get(key),import_rows=t.row_numbers))
        return sukses(data=dict(rows=result[(page-1)*30:page*30],total=len(result),page=page,batch=dict(id=batch.id,module=batch.module,filename=batch.filename,total_sources=len(targets),unavailable=len(targets)-len(result))))

@router.get("/source/{module}/{ident}")
def source_tasks(module:Module,ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    with db.SessionLocal() as s:
        cid,actor=access(s,user,management_client_id)
        src=source_data(s,cid,module,ident,"review")
        if src is None:fail("Transaction is unavailable.",404)
        rows=s.query(T).filter(T.client_id==cid,T.module==module,T.resource_id==str(ident)).order_by(T.created_at.desc(),T.id).limit(101).all()
        return sukses(data=dict(source=src,rows=[task_dict(t) for t in rows[:100]],truncated=len(rows)>100))
class SourceIn(BaseModel):
    module:Module
    id:UUID
class CreateIn(BaseModel):
    management_client_id:UUID
    sources:list[SourceIn]=Field(min_length=1,max_length=p.MAX_BULK)
    kind:Kind
    title:str|None=Field(default=None,max_length=150)
    description:str=Field(min_length=5,max_length=1000)
    priority:Priority="normal"
    due_date:date|None=None
    assignee_id:UUID|None=None

@router.post("/create")
def create(body:CreateIn,user=Depends(_require_level_v1(3))):
    try:note=p.note_text(body.description)
    except ValueError as ex:fail(str(ex))
    try:sources=p.normalize_sources([(x.module,x.id) for x in body.sources])
    except ValueError as ex:fail(str(ex))
    with db.SessionLocal() as s:
        cid,actor=access(s,user,body.management_client_id)
        if actor["level"]<4:
            if len(sources)>1 or (body.assignee_id and str(body.assignee_id)!=actor["id"]):fail("Only managers may allocate multiple or other users' tasks.",403)
            assignee_id,assignee_name=actor["id"],actor["name"]
        else:assignee_id,assignee_name=eligible(s,cid,body.assignee_id,actor["id"])
        result=[]
        try:
            for module,ident in sources:
                lock(s,cid,module,ident,body.kind)
                get_resource(s,cid,module,ident,True)
                record=get_record(s,cid,module,ident)
                exists=s.query(T.id).filter(T.client_id==cid,T.module==module,T.resource_id==ident,T.kind==body.kind,T.status.in_(p.ACTIVE)).first()
                if exists:fail("An active task of this type already exists for "+str(record["number"])+". No tasks were created.",409)
                title=(body.title or "").strip() or f"{body.kind.replace('_',' ').title()} · {record['number'] or ident}"
                t=T(client_id=cid,module=module,resource_id=ident,source_number=(record["number"] or ident)[:255],source_date=record["day"],kind=body.kind,title=title[:150],description=note,status="open",priority=body.priority,due_date=body.due_date,assignee_id=assignee_id,assignee_name=assignee_name,checklist=p.checklist(body.kind),created_by=actor["id"],created_by_name=actor["name"],last_note=note,revision=1)
                s.add(t);s.flush();write_event(s,t,actor,"created",None,note);result.append(task_dict(t))
            s.flush();s.commit()
        except IntegrityError:
            s.rollback();fail("A competing task or source change prevented creation. No tasks were created; refresh.",409)
        return sukses(data=dict(rows=result,count=len(result)))

def base_query(s,cid,actor,scope,module,kind,priority,assignee_id,q):
    qry=s.query(T).filter(T.client_id==cid)
    if scope=="mine":qry=qry.filter(T.assignee_id==actor["id"])
    elif scope=="created":qry=qry.filter(T.created_by==actor["id"])
    elif scope=="unassigned":qry=qry.filter(T.assignee_id.is_(None))
    elif scope=="reviewable":
        if actor["level"]<4:fail("Manager review access required.",403)
        qry=qry.filter(T.status=="ready_for_review",T.assignee_id!=actor["id"],T.submitted_by!=actor["id"])
    if module:qry=qry.filter(T.module==module)
    if kind:qry=qry.filter(T.kind==kind)
    if priority:qry=qry.filter(T.priority==priority)
    if assignee_id:qry=qry.filter(T.assignee_id==str(assignee_id))
    if q.strip():
        needle="%"+escape_like(q.strip())+"%"
        qry=qry.filter(or_(*(col.ilike(needle,escape="\\") for col in (T.title,T.source_number,T.description,T.assignee_name))))
    return qry
def due_filter(q,which,day):
    if which=="all":return q
    if which=="closed":return q.filter(T.status.in_(p.TERMINAL))
    q=q.filter(T.status.in_(p.ACTIVE))
    if which=="overdue":return q.filter(T.due_date<day)
    if which=="today":return q.filter(T.due_date==day)
    if which=="upcoming":return q.filter(T.due_date>day)
    return q.filter(T.due_date.is_(None))
def state_filter(q,state):
    if state=="all":return q
    if state=="active":return q.filter(T.status.in_(p.ACTIVE))
    return q.filter(T.status==state)
def order(q):
    return q.order_by(case((T.status.in_(p.TERMINAL),1),else_=0),case((T.priority=="urgent",0),(T.priority=="high",1),(T.priority=="normal",2),else_=3),T.due_date.asc().nulls_last(),T.updated_at.desc(),T.id)
@router.get("/queue")
def queue(management_client_id:UUID,scope:Scope="mine",state:State="active",due:Due="all",module:Module|None=None,kind:Kind|None=None,priority:Priority|None=None,assignee_id:UUID|None=None,q:str=Query("",max_length=150),page:int=Query(1,ge=1,le=100000),user=Depends(_require_level_v1(3))):
    with db.SessionLocal() as s:
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        cid,actor=access(s,user,management_client_id);day=today()
        b=base_query(s,cid,actor,scope,module,kind,priority,assignee_id,q)
        counts={x:0 for x in p.STATUSES}
        for state_name,n in b.with_entities(T.status,func.count()).group_by(T.status).all():counts[state_name]=n
        stats=dict(counts=counts,active=sum(counts[x] for x in p.ACTIVE),overdue=due_filter(b,"overdue",day).count(),due_today=due_filter(b,"today",day).count(),unassigned=b.filter(T.status.in_(p.ACTIVE),T.assignee_id.is_(None)).count())
        if actor["level"]>=4 and scope=="all":
            active_count=func.count(T.id).label("active")
            overdue_count=func.sum(case((T.due_date<day,1),else_=0)).label("overdue")
            review_count=func.sum(case((T.status=="ready_for_review",1),else_=0)).label("ready_for_review")
            stats["workload"]=[dictrow(x) for x in b.filter(T.status.in_(p.ACTIVE)).with_entities(T.assignee_id,func.max(T.assignee_name).label("assignee_name"),active_count,overdue_count,review_count).group_by(T.assignee_id).order_by(active_count.desc(),T.assignee_id).limit(100).all()]
        filtered=due_filter(state_filter(b,state),due,day)
        total=filtered.count();rows=order(filtered).offset((page-1)*30).limit(30).all()
        sources=source_map(s,cid,rows)
        return sukses(data=dict(rows=[list_dict(t,sources) for t in rows],total=total,page=page,stats=stats,today=day))

@router.get("/queue.csv")
def export(management_client_id:UUID,scope:Scope="mine",state:State="active",due:Due="all",module:Module|None=None,kind:Kind|None=None,priority:Priority|None=None,assignee_id:UUID|None=None,q:str=Query("",max_length=150),user=Depends(_require_level_v1(3))):
    with db.SessionLocal() as s:
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        cid,actor=access(s,user,management_client_id)
        qry=due_filter(state_filter(base_query(s,cid,actor,scope,module,kind,priority,assignee_id,q),state),due,today())
        rows=order(qry).limit(p.MAX_EXPORT+1).all()
        if len(rows)>p.MAX_EXPORT:fail("Export exceeds 5,000 tasks. Apply narrower filters.")
        sources=source_map(s,cid,rows);out=StringIO();w=csv.writer(out)
        w.writerow(["Task ID","Type","Module","Source at creation","Current number","Native status","Task title","Task status","Assignee","Priority","Due date","Due state","Checklist done","Checklist total","Created at","Updated at","Last note","Revision"])
        for t in rows:
            src=sources.get((t.module,str(t.resource_id)));items=p.progress(t.checklist)
            w.writerow([p.csv_safe(v) for v in [t.id,t.kind,t.module,t.source_number,src["number"] if src else "",src["status"] if src else "source_unavailable",t.title,t.status,t.assignee_name,t.priority,t.due_date,p.due_state(t.status,t.due_date,today()),items["done"],items["total"],t.created_at,t.updated_at,t.last_note,t.revision]])
        return Response("\ufeff"+out.getvalue(),media_type="text/csv; charset=utf-8",headers={"Content-Disposition":"attachment; filename=v10-task-queue.csv","Cache-Control":"private, no-store"})

@router.get("/detail/{ident}")
def detail(ident:UUID,management_client_id:UUID,event_page:int=Query(1,ge=1,le=100000),user=Depends(_require_level_v1(3))):
    with db.SessionLocal() as s:
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        cid,actor=access(s,user,management_client_id);t=task_get(s,cid,ident)
        src=source_data(s,cid,t.module,t.resource_id,t.kind)
        q=s.query(E).filter(E.client_id==cid,E.task_id==t.id)
        count=q.count();events=q.order_by(E.revision.desc()).offset((event_page-1)*30).limit(30).all()
        eligible_now=still_eligible(s,cid,t.assignee_id)
        available_actions=p.actions(t.status,actor["id"],t.assignee_id,t.created_by,actor["level"],src is not None)
        if "complete" in available_actions and not eligible_now:available_actions.remove("complete")
        return sukses(data=dict(task=task_dict(t),source=src,source_changed=bool(t.submitted_fingerprint and (not src or src["fingerprint"]!=t.submitted_fingerprint)),assignee_eligible=eligible_now,actions=available_actions,events=[event_dict(x) for x in events],event_total=count,event_page=event_page))

class ActionIn(BaseModel):
    management_client_id:UUID
    action:Action
    expected_revision:int=Field(ge=1)
    note:str=Field(min_length=5,max_length=1000)
    assignee_id:UUID|None=None
    priority:Priority|None=None
    due_date:date|None=None
    title:str|None=Field(default=None,max_length=150)
    description:str|None=Field(default=None,max_length=1000)
    checked:list[str]|None=Field(default=None,max_length=20)

def clear_submission(t):
    t.submitted_by=None;t.submitted_at=None;t.submitted_fingerprint=None;t.submitted_snapshot=None
def clear_closed(t):t.closed_by=None;t.closed_at=None

@router.post("/detail/{ident}/action")
def act(ident:UUID,body:ActionIn,user=Depends(_require_level_v1(3))):
    try:note=p.note_text(body.note)
    except ValueError as ex:fail(str(ex))
    with db.SessionLocal() as s:
        cid,actor=access(s,user,body.management_client_id)
        initial=task_get(s,cid,ident);lock(s,cid,initial.module,initial.resource_id,initial.kind)
        t=task_get(s,cid,ident,True)
        if t.revision!=body.expected_revision:fail("Task changed. Reload the latest revision.",409)
        # Read locking native source for submission/completion/reopen coordinates with native header writes.
        src=source_data(s,cid,t.module,t.resource_id,t.kind,body.action in ("submit","complete","reopen"))
        before=event_state(t)
        try:new_status=p.verify_transition(before,body.action,actor["id"],actor["level"],src is not None,t.checklist,note,src["fingerprint"] if src else None)
        except PermissionError as ex:fail(str(ex),403)
        except ValueError as ex:fail(str(ex),409)
        a=body.action
        if a=="claim":
            t.assignee_id,t.assignee_name=actor["id"],actor["name"]
        elif a=="assign":
            if "assignee_id" not in body.model_fields_set:fail("Explicitly select an assignee or unassigned.")
            target,name=eligible(s,cid,body.assignee_id,actor["id"])
            if target==t.assignee_id:fail("Select a different assignee (or unassigned).")
            t.assignee_id,t.assignee_name=target,name;t.checklist=p.checklist(t.kind);clear_submission(t)
        elif a=="plan":
            if body.priority is None or body.title is None or body.description is None or not body.title.strip() or len(body.description.strip())<5:fail("Supply title, description, priority and optional due date.")
            if "due_date" not in body.model_fields_set:fail("Explicitly supply a due date or null.")
            if t.title!=body.title.strip() or t.description!=body.description.strip():
                t.checklist=p.checklist(t.kind);clear_submission(t);new_status="open"
            t.title=body.title.strip();t.description=body.description.strip();t.priority=body.priority;t.due_date=body.due_date
        elif a=="checklist":
            if body.checked is None:fail("Supply checklist selections.")
            try:t.checklist=p.checked_items(t.checklist,body.checked)
            except ValueError as ex:fail(str(ex))
        elif a=="submit":
            t.submitted_by=actor["id"];t.submitted_at=utcnow();t.submitted_fingerprint=src["fingerprint"];t.submitted_snapshot=src["snapshot"]
        elif a in ("resume","return"):
            t.checklist=p.checklist(t.kind);clear_submission(t)
        elif a=="complete":
            if not still_eligible(s,cid,t.assignee_id):fail("Assignee no longer has company work access; return and reassign.",409)
            t.closed_by=actor["id"];t.closed_at=utcnow()
        elif a=="cancel":
            t.closed_by=actor["id"];t.closed_at=utcnow()
        elif a=="reopen":
            exists=s.query(T.id).filter(T.client_id==cid,T.module==t.module,T.resource_id==t.resource_id,T.kind==t.kind,T.status.in_(p.ACTIVE),T.id!=t.id).first()
            if exists:fail("An active task of this type already exists. Open that task instead.",409)
            if t.assignee_id and not still_eligible(s,cid,t.assignee_id):t.assignee_id=None;t.assignee_name=None
            t.checklist=p.checklist(t.kind);clear_submission(t);clear_closed(t)
        t.status=new_status;t.revision+=1;t.updated_at=utcnow();t.last_note=note
        try:
            s.flush();write_event(s,t,actor,a,before,note);s.flush();out=task_dict(t);s.commit()
        except IntegrityError:
            s.rollback();fail("A competing task change prevented this action. Reload.",409)
        return sukses(data=out)

@router.get("/detail/{ident}/history.json")
def export_history(ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    with db.SessionLocal() as s:
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        cid,actor=access(s,user,management_client_id);t=task_get(s,cid,ident)
        events=s.query(E).filter(E.client_id==cid,E.task_id==t.id).order_by(E.revision).limit(p.MAX_EXPORT+1).all()
        if len(events)>p.MAX_EXPORT:fail("History exceeds safe export limit; contact administrator for archival extraction.",409)
        payload=dict(company_id=cid,generated_by=actor["id"],generated_at=utcnow(),task=task_dict(t),events=[event_dict(e) for e in events],note="Work task history only; not accounting approval or posting evidence.")
        return Response(json.dumps(json_dict(payload),ensure_ascii=False,indent=2),media_type="application/json",headers={"Content-Disposition":f"attachment; filename=v10-task-{ident}-history.json","Cache-Control":"private, no-store"})
