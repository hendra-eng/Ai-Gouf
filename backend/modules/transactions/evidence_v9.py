"""V9 evidence document registry; no native accounting changes or posting."""
from .final_access import require_company
from collections import defaultdict
from datetime import date
from hashlib import sha256
from io import StringIO
from typing import Literal
from uuid import UUID
from urllib.parse import quote
import csv
from fastapi import APIRouter,Depends,HTTPException,Query,File,Form,UploadFile
from fastapi.responses import Response
from pydantic import BaseModel,Field
from sqlalchemy import func,select,or_,and_,text
from sqlalchemy.orm import defer
from sqlalchemy.exc import IntegrityError
import db_client as db
from ..management.clients_v1 import _require_level_v1
from ..auth.core import role_level
from ..api_response import sukses
from .je_controls import company_access
from .advanced_v1 import records,get_record,get_resource,dictrow,escape_like,utcnow
from .advanced_models import TransactionAudit
from .import_center_models import ImportBatch,ImportTarget
from .evidence_models_v9 import EvidenceFile as F,EvidenceEvent as E,EvidenceRule as R,EvidenceRuleEvent as RE
from . import evidence_policy_v9 as p
from .evidence_export_v9 import build_audit_pack

router=APIRouter(prefix="/api/v1/transactions/advanced/evidence",tags=["transaction-evidence-v9"])
Module=Literal["sales","purchase","bank-cash","journal-entry","other"]
Category=Literal["invoice","contract","payment_proof","bank_statement","tax_document","calculation","approval_note","other"]
Coverage=Literal["all","missing","awaiting_review","complete","not_configured"]
ReviewFilter=Literal["all","pending","reviewable","rejected","verified","withdrawn"]
def fail(msg,code=422):raise HTTPException(code,msg)
def scope(user,ident,minimum=1):
    cid=str(ident);require_company(user,cid,minimum)
    try:UUID(str(user["id"]))
    except (ValueError,TypeError,KeyError):fail("A named user session is required for evidence access.",403)
    return cid
def actor(user):return str(user.get("nama") or user.get("username") or "")[:255]
def lock(s,cid,key):
    s.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":"v9-evidence:"+cid+":"+key})
def event_dict(e):
    return {k:getattr(e,k) for k in ("id","action","before_status","after_status","before_category","after_category","revision","note","actor_id","actor_name","created_at")}
def file_dict(f):
    return {k:getattr(f,k) for k in ("id","module","resource_id","source_number","source_date","category","filename","mime","size_bytes","sha256","origin","native_id","native_uploaded_by","note","status","revision","uploaded_by","uploaded_by_name","uploaded_at","updated_at")}
def rule_dict(row,module):
    return dict(module=module,required=row.required if row else [],revision=row.revision if row else 0,updated_at=row.updated_at if row else None)
def rules_map(s,cid):
    return {x.module:x.required for x in s.query(R).filter_by(client_id=cid).all()}
def file_query(s,cid):
    return s.query(F).options(defer(F.content)).filter(F.client_id==cid)
def file_get(s,cid,ident,for_update=False):
    q=file_query(s,cid).filter(F.id==str(ident))
    row=(q.with_for_update() if for_update else q).first()
    if not row:fail("Evidence not found in this company.",404)
    return row
def active_source(s,cid,module,ident,user,allow_archive=True):
    try:return get_record(s,cid,module,ident),False
    except HTTPException as e:
        if e.status_code!=404 or not allow_archive or require_company(user,cid,3,s)<4:raise
        f=file_query(s,cid).filter_by(module=module,resource_id=str(ident)).order_by(F.uploaded_at,F.id).first()
        if not f:raise e
        return dict(module=module,id=str(ident),number=f.source_number,day=f.source_date,status="source_unavailable",amount=None,currency=None,party=None,description=None,reference=None),True
def native_list(s,cid,module,ident):
    """Only metadata; download/capture separately validates source and file IDs."""
    if module=="journal-entry":
        A=db.JeAttachment
        rows=s.query(A.id,A.filename,A.size,A.created_at,A.created_by).filter(A.draft_id==str(ident)).order_by(A.created_at,A.id).limit(101).all()
        return [dict(id=x.id,filename=x.filename,size_bytes=x.size,created_at=x.created_at,uploaded_by=x.created_by) for x in rows[:100]],len(rows)>100
    if module=="other":
        A=db.OtherTransactionAttachment
        rows=s.query(A.id,A.file_name,A.size_bytes,A.uploaded_at,A.uploaded_by).filter(A.client_id==cid,A.transaction_id==str(ident)).order_by(A.uploaded_at,A.id).limit(101).all()
        return [dict(id=x.id,filename=x.file_name,size_bytes=x.size_bytes,created_at=x.uploaded_at,uploaded_by=x.uploaded_by) for x in rows[:100]],len(rows)>100
    return [],False
def native_file(s,cid,module,ident,native_id):
    if module=="journal-entry":
        n=s.query(db.JeAttachment).filter_by(id=str(native_id),draft_id=str(ident)).first()
        if n:return n.filename,n.content,n.created_by,"native-je"
    elif module=="other":
        n=s.query(db.OtherTransactionAttachment).filter_by(id=str(native_id),transaction_id=str(ident),client_id=cid).first()
        if n:return n.file_name,n.content,n.uploaded_by,"native-other"
    fail("Native document not found for this transaction.",404)
def source_import(s,cid,module,ident):
    r=s.query(ImportTarget,ImportBatch.filename,ImportBatch.file_sha256).join(ImportBatch,ImportTarget.batch_id==ImportBatch.id).filter(ImportTarget.client_id==cid,ImportBatch.client_id==cid,ImportTarget.module==module,ImportTarget.resource_id==str(ident)).first()
    return dict(batch_id=r[0].batch_id,filename=r[1],file_sha256=r[2],row_numbers=r[0].row_numbers) if r else None
def dossier(s,cid,module,ident,user):
    record,archived=active_source(s,cid,module,ident,user)
    rows=file_query(s,cid).filter_by(module=module,resource_id=str(ident)).order_by(F.uploaded_at.desc(),F.id).all()
    docs=[file_dict(x) for x in rows]
    events=defaultdict(list)
    if docs:
        for e in s.query(E).filter(E.client_id==cid,E.file_id.in_([x["id"] for x in docs])).order_by(E.created_at,E.revision,E.id).all():
            events[e.file_id].append(event_dict(e))
    for d in docs:d["events"]=events[d["id"]]
    native,truncated=([],False) if archived else native_list(s,cid,module,ident)
    cap=coverage_for(s,cid,module,docs)
    return dict(record=record,archived=archived,files=docs,native=native,native_truncated=truncated,import_origin=source_import(s,cid,module,ident),coverage=cap,total_size=sum(x["size_bytes"] for x in docs),limits=dict(files=p.MAX_FILES,bytes=p.MAX_TOTAL,file_bytes=p.MAX_FILE))
def coverage_for(s,cid,module,docs):
    r=s.get(R,(cid,module))
    return p.coverage(r.required if r else [],docs)
def write_event(s,f,user,action,before,note,before_category=None):
    s.add(E(client_id=f.client_id,file_id=f.id,action=action,before_status=before,after_status=f.status,before_category=before_category,after_category=f.category,revision=f.revision,note=note,actor_id=user["id"],actor_name=actor(user)))
    s.add(TransactionAudit(client_id=f.client_id,module=f.module,resource_id=f.resource_id,event="EVIDENCE_V9_"+action.upper(),before={"status":before} if before else None,after={"evidence_id":f.id,"status":f.status,"revision":f.revision},actor_id=user["id"]))
def add_file(s,cid,module,ident,user,name,data,category,note,origin="upload",native_id=None,native_by=None):
    try:name,mime,checksum=p.validate_file(name,data)
    except ValueError as e:fail(str(e))
    note=note.strip()
    if len(note)<3 or len(note)>1000:fail("Provide a document description of 3–1,000 characters.")
    lock(s,cid,module+":"+str(ident))
    get_resource(s,cid,module,ident,True);record=get_record(s,cid,module,ident)
    found=file_query(s,cid).filter_by(module=module,resource_id=str(ident),sha256=checksum).first()
    if found:fail(f"This data is already in the app, so it was not processed. This file is registered as {found.filename} ({found.status}).",409)
    count,total=s.query(func.count(F.id),func.coalesce(func.sum(F.size_bytes),0)).filter(F.client_id==cid,F.module==module,F.resource_id==str(ident)).one()
    if count>=p.MAX_FILES or total+len(data)>p.MAX_TOTAL:fail("Transaction evidence archive limit reached (25 files / 50 MB, including withdrawn files).",409)
    f=F(client_id=cid,module=module,resource_id=str(ident),source_number=(record["number"] or str(ident))[:255],source_date=record["day"],category=category,filename=name,mime=mime,size_bytes=len(data),sha256=checksum,content=data,origin=origin,native_id=str(native_id) if native_id else None,native_uploaded_by=str(native_by) if native_by else None,note=note,uploaded_by=user["id"],uploaded_by_name=actor(user),status="pending",revision=1)
    s.add(f);s.flush();write_event(s,f,user,"registered",None,note);s.flush()
    result=file_dict(f);s.commit();return result

@router.get("/rules")
def get_rules(management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:
        rows={x.module:x for x in s.query(R).filter_by(client_id=cid).all()}
        return sukses(data=dict(categories=list(p.CATEGORIES),rules=[rule_dict(rows.get(m),m) for m in p.MODULES]))
class RuleIn(BaseModel):
    management_client_id:UUID
    required:list[Category]=Field(max_length=8)
    expected_revision:int=Field(ge=0)
    reason:str=Field(min_length=5,max_length=1000)
@router.put("/rules/{module}")
def set_rules(module:Module,body:RuleIn,user=Depends(_require_level_v1(5))):
    cid=scope(user,body.management_client_id,5)
    try:required=p.category_set(body.required)
    except ValueError as e:fail(str(e))
    if len(body.reason.strip())<5:fail("Provide a change reason.")
    with db.SessionLocal() as s:
        lock(s,cid,"rule:"+module)
        r=s.get(R,(cid,module))
        if (r.revision if r else 0)!=body.expected_revision:fail("Policy has changed. Reload first.",409)
        before=list(r.required) if r else []
        if r and before==required:return sukses(data=rule_dict(r,module))
        if not r:
            r=R(client_id=cid,module=module,required=required,revision=1,updated_by=user["id"],updated_at=utcnow());s.add(r)
        else:
            r.required=required;r.revision+=1;r.updated_by=user["id"];r.updated_at=utcnow()
        s.add(RE(client_id=cid,module=module,old_required=before,new_required=required,revision=r.revision,reason=body.reason.strip(),actor_id=user["id"]))
        s.flush();result=rule_dict(r,module);s.commit();return sukses(data=result)
@router.get("/rules/{module}/history")
def rule_history(module:Module,management_client_id:UUID,user=Depends(_require_level_v1(4))):
    cid=scope(user,management_client_id,4)
    with db.SessionLocal() as s:
        rows=s.query(RE).filter_by(client_id=cid,module=module).order_by(RE.revision.desc()).limit(100).all()
        return sukses(data=[{k:getattr(x,k) for k in ("revision","old_required","new_required","reason","actor_id","created_at")} for x in rows])

def queue_rows(s,cid,start,end,module,q,include_undated,user):
    level=require_company(user,cid,3,s)
    try:p.date_range(start,end)
    except ValueError as e:fail(str(e))
    r=records(cid);cond=[r.c.module.in_(p.MODULES)]
    dated=and_(r.c.day>=start,r.c.day<=end)
    cond.append(or_(dated,r.c.day.is_(None)) if include_undated else dated)
    if module:cond.append(r.c.module==module)
    if q.strip():
        needle="%"+escape_like(q.strip())+"%"
        cond.append(or_(*(x.ilike(needle,escape="\\") for x in (r.c.number,r.c.reference,r.c.party,r.c.description))))
    rows=[dictrow(x) for x in s.execute(select(r).where(*cond).order_by(r.c.day.desc().nulls_last(),r.c.module,r.c.id).limit(p.MAX_RECORDS+1)).all()]
    if len(rows)>p.MAX_RECORDS:fail("More than 3,000 transactions match. Narrow the date range, module or search to avoid incomplete coverage.")
    ids=[str(x["id"]) for x in rows]
    if not ids:return []
    rules=rules_map(s,cid);docs=defaultdict(list)
    for x in s.query(F.module,F.resource_id,F.category,F.status,F.uploaded_by,F.native_uploaded_by).filter(F.client_id==cid,F.resource_id.in_(ids)).all():
        docs[(x.module,str(x.resource_id))].append(dict(category=x.category,status=x.status,uploaded_by=x.uploaded_by,native_uploaded_by=x.native_uploaded_by))
    native={}
    jids=[x["id"] for x in rows if x["module"]=="journal-entry"]
    oids=[x["id"] for x in rows if x["module"]=="other"]
    if jids:
        for ident,n in s.query(db.JeAttachment.draft_id,func.count()).filter(db.JeAttachment.draft_id.in_(jids)).group_by(db.JeAttachment.draft_id).all():native[("journal-entry",str(ident))]=n
    if oids:
        for ident,n in s.query(db.OtherTransactionAttachment.transaction_id,func.count()).filter(db.OtherTransactionAttachment.client_id==cid,db.OtherTransactionAttachment.transaction_id.in_(oids)).group_by(db.OtherTransactionAttachment.transaction_id).all():native[("other",str(ident))]=n
    imported={(x.module,str(x.resource_id)) for x in s.query(ImportTarget.module,ImportTarget.resource_id).filter(ImportTarget.client_id==cid,ImportTarget.resource_id.in_(ids)).all()}
    for r in rows:
        key=(r["module"],str(r["id"]))
        r.update(coverage=p.coverage(rules.get(r["module"],[]),docs[key]),native_count=native.get(key,0),has_import=key in imported,reviewable_files=sum(p.reviewable(d["status"],user["id"],d["uploaded_by"],d["native_uploaded_by"],level) for d in docs[key]))
    return rows

def matches_review(row,review_filter):
    if review_filter=="all":return True
    if review_filter=="reviewable":return row["reviewable_files"]>0
    return row["coverage"]["counts"][review_filter]>0

@router.get("/queue")
def queue(management_client_id:UUID,start:date,end:date,module:Module|None=None,q:str=Query("",max_length=150),state:Coverage="all",file_status:ReviewFilter="all",include_undated:bool=False,page:int=Query(1,ge=1,le=1000),user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        rows=queue_rows(s,cid,start,end,module,q,include_undated,user)
        counts={k:sum(r["coverage"]["state"]==k for r in rows) for k in ("missing","awaiting_review","complete","not_configured")}
        matches=[r for r in rows if (state=="all" or r["coverage"]["state"]==state) and matches_review(r,file_status)]
        return sukses(data=dict(rows=matches[(page-1)*30:page*30],total=len(matches),counts=counts,scanned=len(rows),reviewable=sum(r["reviewable_files"] for r in rows),pending_files=sum(r["coverage"]["counts"]["pending"] for r in rows)))

@router.get("/queue.csv")
def queue_export(management_client_id:UUID,start:date,end:date,module:Module|None=None,q:str=Query("",max_length=150),state:Coverage="all",file_status:ReviewFilter="all",include_undated:bool=False,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        rows=queue_rows(s,cid,start,end,module,q,include_undated,user)
        out=StringIO();w=csv.writer(out)
        w.writerow(["Module","Number","Date","Native status","Amount","Book currency","Evidence coverage","Required","Missing","Awaiting verified review","Verified files","Pending files","Rejected files","Withdrawn files","Native attachments","V8 origin"])
        for r in rows:
            c=r["coverage"]
            if (state!="all" and state!=c["state"]) or not matches_review(r,file_status):continue
            w.writerow([p.csv_safe(v) for v in [r["module"],r["number"],r["day"],r["status"],r["amount"],r["currency"],c["state"],", ".join(c["required"]),", ".join(c["missing"]),", ".join(c["awaiting"]),c["counts"]["verified"],c["counts"]["pending"],c["counts"]["rejected"],c["counts"]["withdrawn"],r["native_count"],r["has_import"]]])
        return Response("\ufeff"+out.getvalue(),media_type="text/csv; charset=utf-8",headers={"Content-Disposition":"attachment; filename=v9-evidence-queue.csv","Cache-Control":"private, no-store"})

@router.get("/archives")
def archives(management_client_id:UUID,page:int=Query(1,ge=1,le=100000),user=Depends(_require_level_v1(4))):
    cid=scope(user,management_client_id,4)
    with db.SessionLocal() as s:
        r=records(cid)
        q=s.query(F.module,F.resource_id,func.min(F.source_number).label("number"),func.min(F.source_date).label("day"),func.count(F.id).label("files"),func.max(F.uploaded_at).label("latest")).filter(F.client_id==cid,~select(r.c.id).where(r.c.module==F.module,r.c.id==F.resource_id).correlate(F).exists()).group_by(F.module,F.resource_id)
        total=q.count()
        rows=q.order_by(func.max(F.uploaded_at).desc(),F.module,F.resource_id).offset((page-1)*30).limit(30).all()
        return sukses(data=dict(total=total,rows=[dictrow(x) for x in rows]))

@router.get("/transactions/{module}/{ident}")
def get_dossier(module:Module,ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        return sukses(data=dossier(s,cid,module,ident,user))

@router.post("/transactions/{module}/{ident}/upload")
def upload(module:Module,ident:UUID,management_client_id:UUID=Form(...),category:Category=Form(...),note:str=Form(...,min_length=3,max_length=1000),file:UploadFile=File(...),user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    try:raw=file.file.read(p.MAX_FILE+1)
    finally:file.file.close()
    with db.SessionLocal() as s:
        try:return sukses(data=add_file(s,cid,module,ident,user,file.filename,raw,category,note))
        except IntegrityError:fail("File already registered or document changed. Reload.",409)

class CaptureIn(BaseModel):
    management_client_id:UUID
    native_id:UUID
    category:Category
    note:str=Field(min_length=3,max_length=1000)
@router.post("/transactions/{module}/{ident}/capture")
def capture(module:Module,ident:UUID,body:CaptureIn,user=Depends(_require_level_v1(3))):
    cid=scope(user,body.management_client_id,3)
    with db.SessionLocal() as s:
        get_resource(s,cid,module,ident)
        name,raw,native_by,origin=native_file(s,cid,module,ident,body.native_id)
        try:return sukses(data=add_file(s,cid,module,ident,user,name,raw,body.category,body.note,origin,body.native_id,native_by))
        except IntegrityError:fail("Native document already captured or changed. Reload.",409)

def attachment_response(name,raw):
    return Response(raw,media_type="application/octet-stream",headers={"Content-Disposition":"attachment; filename*=UTF-8''"+quote(name,safe=""),"X-Content-Type-Options":"nosniff","Cache-Control":"private, no-store"})
@router.get("/transactions/{module}/{ident}/native/{native_id}")
def download_native(module:Module,ident:UUID,native_id:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:
        get_resource(s,cid,module,ident)
        name,raw,_,_=native_file(s,cid,module,ident,native_id)
        return attachment_response(name,raw)
@router.get("/files/{ident}/download")
def download(ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:
        f=file_get(s,cid,ident);active_source(s,cid,f.module,f.resource_id,user)
        if f.status=="withdrawn" and require_company(user,cid,3,s)<4:fail("Withdrawn files are available to managers for audit only.",403)
        raw=f.content
        if sha256(raw).hexdigest()!=f.sha256:fail("Stored evidence checksum mismatch. Contact administrator.",409)
        return attachment_response(f.filename,raw)
class ReviewIn(BaseModel):
    management_client_id:UUID
    action:Literal["verify","reject","reopen","withdraw","restore","reclassify"]
    new_category:Category|None=None
    expected_revision:int=Field(ge=1)
    note:str=Field(min_length=5,max_length=1000)
@router.post("/files/{ident}/review")
def review(ident:UUID,body:ReviewIn,user=Depends(_require_level_v1(3))):
    cid=scope(user,body.management_client_id,3);level=require_company(user,cid,3)
    with db.SessionLocal() as s:
        f=file_get(s,cid,ident,True)
        get_resource(s,cid,f.module,f.resource_id,True)
        if f.revision!=body.expected_revision:fail("Evidence changed. Refresh and review latest revision.",409)
        if body.action in ("verify","reject") and f.native_uploaded_by and str(f.native_uploaded_by)==str(user["id"]):fail("Original native uploader cannot review own evidence.",403)
        try:new=p.transition(f.status,body.action,user["id"],f.uploaded_by,level,body.note)
        except PermissionError as e:fail(str(e),403)
        except ValueError as e:fail(str(e),409)
        if body.action=="verify" and sha256(f.content).hexdigest()!=f.sha256:fail("Stored evidence checksum mismatch. Cannot verify.",409)
        before=f.status;before_category=f.category
        if body.action=="reclassify":
            if not body.new_category or body.new_category==f.category:fail("Select a different document category.")
            f.category=body.new_category
        elif body.new_category is not None:fail("Category can only be changed using reclassify.")
        f.status=new;f.revision+=1;f.updated_at=utcnow();write_event(s,f,user,body.action,before,body.note.strip(),before_category)
        s.flush();out=file_dict(f);s.commit();return sukses(data=out)

@router.get("/transactions/{module}/{ident}/audit.zip")
def audit_pack(module:Module,ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(4))):
    cid=scope(user,management_client_id,4)
    with db.SessionLocal() as s:
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        data=dossier(s,cid,module,ident,user)
        if data["total_size"]>p.MAX_TOTAL:fail("Archive exceeds safe download limit.",409)
        data["generated_at"]=utcnow();data["generated_by"]=str(user["id"]);data["company_id"]=cid
        data["scope_note"]="V9 immutable registered files (including withdrawn), current source header, evidence review events, native file metadata and V8 origin only; not a full ledger or audit opinion."
        try:raw=build_audit_pack(data,lambda file_id:file_get(s,cid,file_id).content)
        except ValueError as e:fail(str(e),409)
        return attachment_response(f"v9-audit-{module}-{ident}.zip",raw)
