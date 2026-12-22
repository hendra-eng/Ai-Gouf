"""Build a bounded, self-describing audit ZIP without writing files to disk."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO,StringIO
from uuid import UUID
from datetime import date,datetime
import csv,json,zipfile
from .evidence_policy_v9 import MAX_TOTAL,MAX_FILES,MAX_FILE,csv_safe,safe_filename

def build_audit_pack(manifest,load_bytes):
    data=deepcopy(manifest);files=data["files"]
    if len(files)>MAX_FILES or sum(d["size_bytes"] for d in files)>MAX_TOTAL:raise ValueError("Archive exceeds safe download limit.")
    ids=set();checksums=[]
    out=BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        for d in files:
            ident=str(UUID(str(d["id"])))
            if ident in ids:raise ValueError("Duplicate evidence identity in audit pack.")
            ids.add(ident)
            raw=load_bytes(ident)
            if not 0<len(raw)<=MAX_FILE or len(raw)!=d["size_bytes"] or sha256(raw).hexdigest()!=d["sha256"]:raise ValueError("Stored evidence checksum or byte count mismatch. Audit pack not generated.")
            path=f"evidence/{ident}/{safe_filename(d['filename'])}"
            d["archive_path"]=path
            z.writestr(path,raw);checksums.append(f"{d['sha256']}  {path}")
        listing=StringIO();w=csv.writer(listing)
        w.writerow(["Evidence ID","Category","Status","Revision","Filename","SHA-256","Bytes","Origin","Uploaded by","Uploaded at","Archive path"])
        for d in files:w.writerow([csv_safe(v) for v in [d["id"],d["category"],d["status"],d["revision"],d["filename"],d["sha256"],d["size_bytes"],d["origin"],d["uploaded_by"],d["uploaded_at"],d["archive_path"]]])
        # The manifest and index themselves are hashed; this is integrity checking, not a digital signature.
        for path,raw in [("manifest.json",json.dumps(data,ensure_ascii=False,indent=2,default=str).encode()),("evidence-index.csv",("\ufeff"+listing.getvalue()).encode())]:
            z.writestr(path,raw);checksums.append(f"{sha256(raw).hexdigest()}  {path}")
        z.writestr("SHA256SUMS.txt","\n".join(checksums)+"\n")
    return out.getvalue()
