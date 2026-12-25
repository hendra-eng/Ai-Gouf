"""V8 company-scoped upload, mapping, staging, all-or-nothing draft creation."""
from .final_access import require_company
from hashlib import sha256
from datetime import date
from pathlib import Path
from uuid import UUID
from urllib.parse import quote
from io import BytesIO,StringIO
import csv,json,logging
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,File,Form,UploadFile,Query
from fastapi.responses import Response
from pydantic import BaseModel,Field
from sqlalchemy.orm import defer
from sqlalchemy.exc import IntegrityError,SQLAlchemyError
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill
from openpyxl.utils import get_column_letter
import db_client as db
from ..auth.core import role_level
from ..management.clients_v1 import _require_level_v1
from ..api_response import sukses
from ..assets_and_equity import other_transactions_v1 as other
from .advanced_v1 import utcnow
from .advanced_models import TransactionAudit
from .je_controls import company_access
from . import bank_cash_willi as bc
from . import import_center_policy as p
from . import import_center_native as native
from .import_center_models import ImportBatch as B, ImportPackage as Package, ImportTarget as Target
router=APIRouter(prefix="/api/v1/transactions/advanced/import-center",tags=["transaction-import-v8"])
Module=Literal["sales","purchase","bank-cash","journal-entry","other"]
logger=logging.getLogger(__name__)
def scope(user,id,minimum=1):
    cid=str(id);require_company(user,cid,minimum)
    try:UUID(str(user["id"]))
    except (ValueError,TypeError,KeyError):raise HTTPException(403,"Sign in with a named user to use imports.")
    return cid
def err(message,code=422):raise HTTPException(code,message)
def batch(s,cid,ident,lock=False):
    q=s.query(B).options(defer(B.source_file)).filter_by(id=str(ident),client_id=cid)
    b=(q.with_for_update() if lock else q).one_or_none()
    if not b:err("Import batch not found.",404)
    return b
def edit_access(b,user):
    if str(b.created_by)!=str(user["id"]) and require_company(user,b.client_id,3)<4:err("Only the batch creator or manager can change this batch.",403)
def summary(b):
    preview=b.preview or []
    return dict(id=b.id,module=b.module,filename=b.filename,sheet=b.sheet,file_sha256=b.file_sha256,canonical_digest=b.canonical_digest,preview_digest=b.preview_digest,status=b.status,revision=b.revision,created_by=b.created_by,created_by_name=b.created_by_name,created_at=b.created_at,updated_at=b.updated_at,committed_at=b.committed_at,committed_by=b.committed_by,cancel_reason=b.cancel_reason,documents=len(preview),rows=sum(len(x["row_numbers"]) for x in preview),error_documents=sum(bool(x["errors"]) for x in preview),warning_documents=sum(bool(x["warnings"]) for x in preview),manifest=b.manifest or [])
def create_drafts(s,cid,b,ctx,rows,plans,user):
    """Draft di modul aslinya + jejak asal file. Dipakai impor per modul dan impor paket."""
    manifest=[]
    for result,plan in zip(rows,plans):
        try:receipt=ctx.create(plan,b.id)
        except Exception:
            logger.error("Import draft failed for %s %s",b.module,result["reference"]);raise
        receipt["row_numbers"]=result["row_numbers"]
        manifest.append(receipt)
        s.add(Target(client_id=cid,batch_id=b.id,module=b.module,resource_id=receipt["id"],reference=receipt["reference"],number=receipt["number"],row_numbers=receipt["row_numbers"]))
        s.add(TransactionAudit(client_id=cid,module=b.module,resource_id=receipt["id"],event="IMPORT_V8_DRAFT",after={"batch_id":str(b.id),"file_sha256":b.file_sha256,"source_rows":receipt["row_numbers"],"reference":receipt["reference"],"draft_number":receipt["number"]},actor_id=user["id"]))
    return manifest
def details(b):
    return dict(**summary(b),mapping=b.mapping,preview=b.preview,groups=b.groups)
def safe_filename(filename):return Path((filename or "import.csv").replace("\\","/")).name[:255]
def upload_bytes(file):
    try:raw=file.file.read(p.MAX_BYTES+1)
    finally:file.file.close()
    if not raw or len(raw)>p.MAX_BYTES:err("File must be nonempty and no larger than 3 MB.")
    return raw
def parse(raw,filename,sheet,delimiter):
    try:return p.parse_file(raw,filename,sheet,delimiter)
    except (ValueError,TypeError) as e:err(str(e))

@router.get("/schema")
def schema(management_client_id:UUID,module:Module,user=Depends(_require_level_v1(3))):
    scope(user,management_client_id,3);req,opt=p.SCHEMAS[module]
    return sukses(data=dict(required=list(req),optional=list(opt),limits=dict(bytes=p.MAX_BYTES,rows=p.MAX_ROWS,documents=p.MAX_DOCS),tax_codes=sorted(p.TAX_CODES)))

@router.post("/inspect")
def inspect(management_client_id:UUID=Form(...),module:Module=Form(...),sheet:str|None=Form(None),delimiter:str=Form(","),file:UploadFile=File(...),user=Depends(_require_level_v1(3))):
    scope(user,management_client_id,3);filename=safe_filename(file.filename);raw=upload_bytes(file)
    a=parse(raw,filename,sheet,delimiter)
    return sukses(data=dict(filename=filename,headers=a["headers"],sheets=a["sheets"],sheet=a["sheet"],row_count=len(a["rows"]),sample=a["rows"][:8],suggested_mapping=p.suggestions(module,a["headers"]),file_sha256=sha256(raw).hexdigest()))

@router.get("/template")
def template(management_client_id:UUID,module:Module,format:Literal["xlsx","csv"]="xlsx",user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3);req,opt=p.SCHEMAS[module];headers=list(req+opt)
    if format=="csv":
        f=StringIO();csv.writer(f).writerow(headers)
        return Response("\ufeff"+f.getvalue(),media_type="text/csv; charset=utf-8",headers={"Content-Disposition":f'attachment; filename="v8-{module}-template.csv"'})
    w=Workbook();w.active.title="Data";w.active.append(headers)
    f=w.create_sheet("Instructions");f.append(["Field","Required","Notes"])
    for k in headers:
        f.append([k,"Yes" if k in req else "No",{
          "reference":"Native document number (bank: external reference). Repeat for each line of a grouped document.",
          "date":"YYYY-MM-DD. No future/locked periods.","amount":"Positive line amount. IDR, plain decimal, no separators. Quantity = 1.",
          "tax_code":"Explicit non_ppn / ppn_11 / ppn_12; one tax code per invoice/bill.","tax_inclusive":"yes or no, repeat on each line.",
          "debit":"One positive side, other blank/zero.","credit":"One positive side, other blank/zero.",
          "customer_code":"Existing customer master code. Use text format for leading zeroes.",
          "type_key":"Exact native Other type key (see Other Types).","subtype":"Exact native subtype (see Other Types).",
        }.get(k,"Repeat document header fields on every grouped row. Account codes must resolve uniquely.")])
    with db.SessionLocal() as s:
        ac=w.create_sheet("Accounts");ac.append(["account_code","source_code","name","classification","standard_code"])
        for a in s.query(db.ManagementClientCoa).filter_by(client_id=cid,deleted_at=None,is_active=True).order_by(db.ManagementClientCoa.acc_no).limit(10000).all():
            ac.append([a.acc_no,getattr(a,"source_acc_no",None),a.account_name,a.account_classification,a.standard_account_code])
        if module=="sales":
            cu=w.create_sheet("Customers");cu.append(["customer_code","name","payment_terms"])
            for c in s.query(db.ArCustomer).filter_by(client_id=cid,deleted_at=None).order_by(db.ArCustomer.code).limit(10000).all():cu.append([c.code,c.name,c.payment_terms])
        if module=="other":
            ot=w.create_sheet("Other Types");ot.append(["type_key","subtype","name","required_roles","extra_amount"])
            for k,j in other.JENIS.items():
                for sk,sub in j.sub.items():ot.append([k,sk,sub.label,", ".join(sorted({role+"_account" for _,role,_ in sub.baris})),sub.extra_label or "Not used"])
    for ws in w:
        ws.freeze_panes="A2"
        for c in ws[1]:c.font=Font(color="FFFFFF",bold=True);c.fill=PatternFill("solid",fgColor="18334B")
        for i in range(1,ws.max_column+1):ws.column_dimensions[get_column_letter(i)].width=24 if ws.title=="Data" else (80 if ws.title=="Instructions" and i==3 else 32)
        # Store source codes and user-entered names as literals, not formulas.
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value,str):c.data_type="s"
        if ws.title!="Data":ws.auto_filter.ref=ws.dimensions
    out=BytesIO();w.save(out)
    return Response(out.getvalue(),media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",headers={"Content-Disposition":f'attachment; filename="v8-{module}-template.xlsx"'})

@router.post("/stage")
def stage(management_client_id:UUID=Form(...),module:Module=Form(...),mapping:str=Form(...),expected_file_sha256:str=Form(...),sheet:str|None=Form(None),delimiter:str=Form(","),file:UploadFile=File(...),user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3);filename=safe_filename(file.filename);raw=upload_bytes(file)
    if sha256(raw).hexdigest()!=expected_file_sha256:err("Uploaded file has changed since column inspection. Read columns again.",409)
    parsed=parse(raw,filename,sheet,delimiter)
    try:
        m=json.loads(mapping);groups=p.mapped_groups(module,parsed,m)
    except (ValueError,TypeError) as e:err(str(e))
    canonical=p.canonical_digest(module,groups)
    with db.SessionLocal() as s:
        # Read-only validation plus batch record; not a native transaction creation.
        s.connection(execution_options={"isolation_level":"REPEATABLE READ"})
        _,result,_=native.validate(s,cid,module,groups,user)
        preview=p.preview_digest(canonical,result)
        b=B(client_id=cid,module=module,filename=filename,sheet=parsed["sheet"],delimiter=delimiter,file_sha256=sha256(raw).hexdigest(),source_file=raw,mapping=m,groups=groups,canonical_digest=canonical,preview=result,preview_digest=preview,status="staged",created_by=user["id"],created_by_name=native.user_name(user),revision=1)
        s.add(b);s.flush();ans=details(b);s.commit();return sukses(data=ans)

@router.get("/batches")
def batches(management_client_id:UUID,module:Module|None=None,page:int=Query(1,ge=1,le=100000),user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:
        q=s.query(B).options(defer(B.source_file),defer(B.groups)).filter_by(client_id=cid)
        if module:q=q.filter_by(module=module)
        total=q.count()
        return sukses(data=dict(total=total,rows=[summary(b) for b in q.order_by(B.created_at.desc(),B.id).offset((page-1)*20).limit(20).all()]))

@router.get("/batches/{ident}")
def get_batch(ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:return sukses(data=details(batch(s,cid,ident)))

@router.get("/batches/{ident}/source")
def source(ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:
        b=batch(s,cid,ident)
        raw=b.source_file or (s.query(Package.source_file).filter_by(id=b.package_id,client_id=cid).scalar() if b.package_id else b"")
        return Response(raw,media_type="application/octet-stream",headers={"Content-Disposition":"attachment; filename*=UTF-8''"+quote(b.filename),"X-Content-Type-Options":"nosniff"})

class RevisionIn(BaseModel):
    management_client_id:UUID
    expected_revision:int=Field(ge=1)
class CommitIn(RevisionIn):
    preview_digest:str=Field(pattern=r"^[a-f0-9]{64}$")
    confirm_drafts:bool=False
    acknowledge_warnings:bool=False
class CancelIn(RevisionIn):
    reason:str=Field(min_length=5,max_length=1000)
def require_staged(b,payload,user):
    if b.package_id:err("This batch belongs to a file with several modules. Open the file in Import Center to continue.",409)
    edit_access(b,user)
    if b.status!="staged":err("Only staged batches can be changed.",409)
    if b.revision!=payload.expected_revision:err("Batch was updated. Refresh before continuing.",409)

@router.post("/batches/{ident}/revalidate")
def revalidate(ident:UUID,q:RevisionIn,user=Depends(_require_level_v1(3))):
    cid=scope(user,q.management_client_id,3)
    with db.SessionLocal() as s:
        # Same lock order as commit to serialize batch updates.
        bc._kunci_klien(s,cid);db.je_company_lock(s,cid)
        b=batch(s,cid,ident,True);require_staged(b,q,user)
        _,rows,_=native.validate(s,cid,b.module,b.groups,user)
        b.preview=rows;b.preview_digest=p.preview_digest(b.canonical_digest,rows);b.revision+=1;b.updated_at=utcnow()
        s.flush();ans=details(b);s.commit();return sukses(data=ans)

@router.post("/batches/{ident}/cancel")
def cancel(ident:UUID,q:CancelIn,user=Depends(_require_level_v1(3))):
    cid=scope(user,q.management_client_id,3)
    if len(q.reason.strip())<5:err("Provide cancellation reason.")
    with db.SessionLocal() as s:
        bc._kunci_klien(s,cid);db.je_company_lock(s,cid)
        b=batch(s,cid,ident,True);require_staged(b,q,user)
        b.status="cancelled";b.cancel_reason=q.reason.strip();b.cancelled_by=user["id"];b.revision+=1;b.updated_at=utcnow()
        s.flush();ans=details(b);s.commit();return sukses(data=ans)

@router.post("/batches/{ident}/commit")
def commit(ident:UUID,q:CommitIn,user=Depends(_require_level_v1(3))):
    cid=scope(user,q.management_client_id,3)
    try:
        with db.SessionLocal() as s:
            # Native bank/AR numbering lock, followed by period-lock company lock.
            initial=batch(s,cid,ident)
            bc._kunci_klien(s,cid)
            if initial.module=="other":other._kunci(s,cid)
            db.je_company_lock(s,cid)
            s.expire(initial)
            b=batch(s,cid,ident,True);edit_access(b,user)
            if b.status=="committed":return sukses(data=details(b)) # safe retry: no new drafts
            require_staged(b,q,user)
            if not q.confirm_drafts:err("Explicitly confirm creation of native drafts.")
            if q.preview_digest!=b.preview_digest:err("Preview changed. Reopen the latest batch.",409)
            if s.query(B.id).filter_by(client_id=cid,module=b.module,canonical_digest=b.canonical_digest,status="committed").first():
                err("Identical normalized batch already committed; view its draft receipt.",409)
            ctx,rows,plans=native.validate(s,cid,b.module,b.groups,user)
            if p.preview_digest(b.canonical_digest,rows)!=b.preview_digest:err("Native accounts, source records or period changed. Revalidate the batch.",409)
            if not p.all_ready(rows):err("Resolve every blocking error before creating drafts.",409)
            if any(x["warnings"] for x in rows) and not q.acknowledge_warnings:err("Review and explicitly acknowledge the warnings before draft creation.")
            manifest=create_drafts(s,cid,b,ctx,rows,plans,user)
            if len(manifest)!=len(rows):err("Import plan count mismatch. No drafts saved.",409)
            b.manifest=manifest;b.status="committed";b.committed_by=user["id"];b.committed_at=utcnow();b.updated_at=utcnow();b.revision+=1
            s.flush();ans=details(b);s.commit();return sukses(data=ans)
    except HTTPException:raise
    except (IntegrityError,native.ValidationError,bc._Gagal,SQLAlchemyError,ValueError):
        logger.exception("V8 atomic draft creation rolled back")
        err("Draft creation failed; batch transaction was rolled back. Revalidate and check native numbering or account/period controls.",409)

@router.get("/batches/{ident}/validation.csv")
def validation_csv(ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:
        b=batch(s,cid,ident);out=StringIO();w=csv.writer(out)
        w.writerow(["Reference","Source rows","Status","Errors","Warnings","Debit","Credit"])
        def safe(v):
            a=str(v if v is not None else "")
            return "'"+a if a.lstrip().startswith(("=","+","-","@")) or a.startswith(("\t","\r","\n")) else a
        for r in b.preview:w.writerow([safe(v) for v in [r["reference"],", ".join(map(str,r["row_numbers"])),"blocked" if r["errors"] else "warning" if r["warnings"] else "ready","; ".join(r["errors"]),"; ".join(r["warnings"]),r["debit"],r["credit"]]])
        return Response("\ufeff"+out.getvalue(),media_type="text/csv; charset=utf-8",headers={"Content-Disposition":f'attachment; filename="v8-validation-{ident}.csv"'})
