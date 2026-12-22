"""Pure evidence registry policy. Verification is document review, not posting."""
from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
import re,zipfile
MODULES=("sales","purchase","bank-cash","journal-entry","other")
CATEGORIES=("invoice","contract","payment_proof","bank_statement","tax_document","calculation","approval_note","other")
STATUS=("pending","verified","rejected","withdrawn")
MAX_FILE=10*1024*1024
MAX_TOTAL=50*1024*1024
MAX_FILES=25
MAX_RECORDS=3000
MIME={"pdf":"application/pdf","png":"image/png","jpg":"image/jpeg","jpeg":"image/jpeg","xlsx":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}

def safe_filename(name):
    file=PurePosixPath(str(name or "").replace("\\","/")).name
    file=re.sub(r'[\x00-\x1f\x7f<>:"|?*]',"_",file).strip(" .")
    if not file or "." not in file:raise ValueError("File must have a supported extension.")
    stem,ext=file.rsplit(".",1)
    ext=ext.lower()
    if ext not in MIME or not stem:raise ValueError("Supported documents: PDF, PNG, JPEG, XLSX, DOCX.")
    return stem[:230]+"."+ext

def validate_file(name,raw):
    name=safe_filename(name);ext=name.rsplit(".",1)[1]
    if not raw or len(raw)>MAX_FILE:raise ValueError("Document must be nonempty and no larger than 10 MB.")
    if ext=="pdf":valid=raw.startswith(b"%PDF-")
    elif ext=="png":valid=raw.startswith(b"\x89PNG\r\n\x1a\n")
    elif ext in ("jpg","jpeg"):valid=raw.startswith(b"\xff\xd8\xff")
    else:
        valid=False
        try:
            with zipfile.ZipFile(BytesIO(raw)) as z:
                infos=z.infolist();names={x.filename for x in infos}
                required="xl/workbook.xml" if ext=="xlsx" else "word/document.xml"
                if len(infos)>2000 or sum(i.file_size for i in infos)>60*1024*1024:raise ValueError("Office document archive exceeds safety limit.")
                if any(i.flag_bits&1 or i.filename.startswith(("/","\\")) or ".." in PurePosixPath(i.filename.replace("\\","/")).parts or "vbaproject" in i.filename.lower() for i in infos):raise ValueError("Encrypted, unsafe or macro-enabled Office documents are not supported.")
                valid="[Content_Types].xml" in names and required in names
        except (zipfile.BadZipFile,RuntimeError,NotImplementedError):valid=False
    if not valid:raise ValueError("File signature does not match the supported extension.")
    return name,MIME[ext],sha256(raw).hexdigest()

def category_set(items):
    if not isinstance(items,(list,tuple)) or len(items)>len(CATEGORIES) or any(x not in CATEGORIES for x in items):raise ValueError("Invalid document category.")
    if len(set(items))!=len(items):raise ValueError("Duplicate required category.")
    return sorted(items)

def reviewable(status,actor,uploader,native_uploader,level):
    return status=="pending" and level>=4 and str(actor)!=str(uploader) and (not native_uploader or str(actor)!=str(native_uploader))

def transition(status,action,actor,uploader,level,note):
    """Always require an independent reviewer for verify/reject, even at manager level."""
    if not isinstance(note,str) or not 5<=len(note.strip())<=1000:raise ValueError("Provide a review reason of 5–1,000 characters.")
    if status not in STATUS:raise ValueError("Invalid evidence status.")
    if status=="withdrawn":
        if action!="restore":raise ValueError("Withdrawn evidence can only be restored by a manager.")
        if level<4:raise PermissionError("Only a manager can restore evidence.")
        return "pending"
    if action=="reclassify":
        if level<4:raise PermissionError("Only a manager can change evidence classification.")
        return "pending"
    own=str(actor)==str(uploader)
    if action in ("verify","reject"):
        if level<4 or own:raise PermissionError("Independent manager review required; uploader cannot review own evidence.")
        if status!="pending":raise ValueError("Only pending evidence can be reviewed.")
        return "verified" if action=="verify" else "rejected"
    if action=="reopen":
        if level<4:raise PermissionError("Only a manager can reopen review.")
        if status not in ("verified","rejected"):raise ValueError("Only reviewed evidence may be reopened.")
        return "pending"
    if action=="withdraw":
        if level<4 and not (level>=3 and own and status=="pending"):raise PermissionError("Only the uploader of pending evidence or a manager may withdraw.")
        return "withdrawn"
    raise ValueError("Unknown evidence action.")

def coverage(required,docs):
    """Coverage considers verified V9 copies only; native attachments and V8 files are source context."""
    required=category_set(required)
    active=[x for x in docs if x["status"]!="withdrawn"]
    verified={x["category"] for x in active if x["status"]=="verified"}
    pending={x["category"] for x in active if x["status"]=="pending"}
    missing=[x for x in required if x not in verified and x not in pending]
    awaiting=[x for x in required if x not in verified and x in pending]
    state="not_configured" if not required else "missing" if missing else "awaiting_review" if awaiting else "complete"
    return dict(state=state,required=required,missing=missing,awaiting=awaiting,verified_categories=sorted(verified),counts={k:sum(x["status"]==k for x in docs) for k in STATUS})

def date_range(start,end):
    if not isinstance(start,date) or not isinstance(end,date) or end<start or (end-start).days>365:raise ValueError("Select a valid date range of at most 366 days.")

def csv_safe(value):
    s="" if value is None else str(value)
    return "'"+s if s.lstrip().startswith(("=","+","-","@")) or s.startswith(("\t","\r","\n")) else s
