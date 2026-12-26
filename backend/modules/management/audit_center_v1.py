"""
modules/management/audit_center_v1.py
======================================
Audit Center (tabel migration 88): temuan, bukti, tahapan, dan aktivitas.

    GET    /api/v1/intelligence/getAudit              semua data halaman Audit
    POST   /api/v1/intelligence/addAuditFinding       temuan baru (Supervisor+)
    PATCH  /api/v1/intelligence/updateAuditFinding    status, risiko, tanggapan, dst. (Supervisor+)
    POST   /api/v1/intelligence/addAuditEvidence      lampirkan bukti, maks 10 MB (Supervisor+)
    GET    /api/v1/intelligence/getAuditEvidenceFile  unduh bukti
    DELETE /api/v1/intelligence/deleteAuditEvidence   hapus bukti (Supervisor+)
    PATCH  /api/v1/intelligence/updateAuditStage      tandai / batalkan tahapan (Supervisor+)
    GET    /api/v1/intelligence/getAuditTrail         siapa melakukan apa pada Journal Entry
"""

from __future__ import annotations

from datetime import date
from pathlib import PurePath
from typing import Any, Dict, Literal, Optional
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import text

import db_client as dbc
from ..auth.v1 import get_current_user_v1
from ..transactions import bank_cash_helpers as bc
from ..transactions.je_controls import company_access
from .clients_v1 import _require_level_v1

router = APIRouter(prefix="/api/v1/intelligence", tags=["audit-center-v1"])
_SUPERVISOR = _require_level_v1(bc.LEVEL_INPUT)
MAKS_BUKTI = 10 * 1024 * 1024
JENIS_BUKTI = {
    ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".csv": "text/csv", ".txt": "text/plain",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xls": "application/vnd.ms-excel",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
TAHAPAN = (("planning", "Planning"), ("risk", "Risk assessment"), ("fieldwork", "Fieldwork"), ("review", "Review"), ("report", "Report"))
_KOLOM = {"area": "area", "description": "description", "account": "account", "amount": "amount", "risk": "risk", "status": "status", "assignedTo": "assigned_to",
          "dueDate": "due_date", "rootCause": "root_cause", "recommendation": "recommendation", "managementResponse": "management_response",
          "likelihood": "likelihood", "impact": "impact"}
Risiko = Literal["Low", "Medium", "High", "Critical"]
Status = Literal["Open", "Under Review", "Management Response", "Resolved", "Accepted"]


class FindingPatch(BaseModel):
    area: Optional[str] = Field(None, max_length=120)
    description: Optional[str] = Field(None, min_length=1, max_length=4000)
    account: Optional[str] = Field(None, max_length=200)
    amount: Optional[float] = Field(None, ge=-1e17, le=1e17, allow_inf_nan=False)
    risk: Optional[Risiko] = None
    status: Optional[Status] = None
    assignedTo: Optional[str] = Field(None, max_length=200)
    dueDate: Optional[date] = None
    rootCause: Optional[str] = Field(None, max_length=8000)
    recommendation: Optional[str] = Field(None, max_length=8000)
    managementResponse: Optional[str] = Field(None, max_length=8000)
    likelihood: Optional[int] = Field(None, ge=1, le=5)
    impact: Optional[int] = Field(None, ge=1, le=5)


class FindingIn(FindingPatch):
    description: str = Field(..., min_length=1, max_length=4000)


class StageIn(BaseModel):
    done: bool = True


def _iso(v: Any) -> Optional[str]:
    return v.isoformat() if v else None


def _catat(s, kid: str, u: Dict[str, Any], aksi: str, jenis: str, finding: Any = None) -> None:
    s.execute(text("insert into audit_center_activities (client_id, finding_id, user_name, action, type) values (:c, :f, :n, :a, :t)"),
              {"c": kid, "f": str(finding) if finding else None, "n": bc._nama(u) or "User", "a": aksi, "t": jenis})


def _temuan(s, kid: str, fid: Any) -> Any:
    r = s.execute(text("select * from audit_center_findings where id=:i and client_id=:c"), {"i": str(fid), "c": kid}).mappings().first()
    if r is None:
        raise HTTPException(404, "Finding not found.")
    return r


@router.get("/getAudit", summary="Temuan, tahapan, aktivitas, dan bukti")
def ambil(client_id: UUID = Query(...), tahun: Optional[int] = Query(None, ge=1900, le=9998), u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    company_access(u, kid)
    t = tahun or date.today().year
    with dbc.SessionLocal() as s:
        q = lambda sql: s.execute(text(sql), {"c": kid, "t": t}).mappings().all()  # noqa: E731
        temuan = q("select * from audit_center_findings where client_id=:c order by finding_no desc")
        selesai = {r["stage_key"]: r["done_at"] for r in q("select stage_key, done_at from audit_center_stages where client_id=:c and fiscal_year=:t")}
        aktivitas = q("select * from audit_center_activities where client_id=:c order by id desc limit 50")
        bukti = q("select id, finding_id, file_name, mime_type, file_size, uploaded_at, uploaded_by_name from audit_center_evidence where client_id=:c order by uploaded_at")
    berjalan = next((k for k, _ in TAHAPAN if k not in selesai), None)
    return {
        "year": t,
        "findings": [{"id": str(r["id"]), "findingNo": r["finding_no"], **{k: r[v] for k, v in _KOLOM.items() if k not in ("amount", "dueDate")},
                      "amount": float(r["amount"]), "dueDate": _iso(r["due_date"])} for r in temuan],
        "stages": [{"id": k, "label": n, "date": _iso(selesai.get(k)), "done": k in selesai, "current": k == berjalan, "sortOrder": i} for i, (k, n) in enumerate(TAHAPAN)],
        "activities": [{"id": str(r["id"]), "findingId": str(r["finding_id"]) if r["finding_id"] else None, "user": r["user_name"], "action": r["action"],
                        "type": r["type"], "date": _iso(r["created_at"])} for r in aktivitas],
        "evidence": [{"id": str(r["id"]), "findingId": str(r["finding_id"]), "fileName": r["file_name"], "fileSize": r["file_size"], "mimeType": r["mime_type"],
                      "uploadedBy": r["uploaded_by_name"], "uploadedAt": _iso(r["uploaded_at"])} for r in bukti],
    }


@router.post("/addAuditFinding", summary="Temuan baru (Supervisor+)")
def tambah(p: FindingIn, client_id: UUID = Query(...), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(client_id)
    company_access(u, kid)
    if not p.description.strip():
        raise HTTPException(422, "Describe the finding first.")
    isi = {v: getattr(p, k) for k, v in _KOLOM.items() if getattr(p, k) is not None}
    with dbc.SessionLocal() as s:
        s.execute(text("select pg_advisory_xact_lock(hashtext(:k))"), {"k": f"audit-center:{kid}"})
        no = s.execute(text("select coalesce(max(finding_no),0)+1 from audit_center_findings where client_id=:c"), {"c": kid}).scalar()
        baru = s.execute(text(f"insert into audit_center_findings (client_id, finding_no, created_by, {', '.join(isi)}) values (:c, :no, :u, {', '.join(':' + k for k in isi)}) returning id"),
                         {"c": kid, "no": no, "u": u.get("id"), **isi}).scalar()
        _catat(s, kid, u, f"added finding AUD-{no:03d}", "finding", baru)
        s.commit()
    return {"id": str(baru), "findingNo": no}


@router.patch("/updateAuditFinding", summary="Ubah temuan (Supervisor+)")
def ubah(p: FindingPatch, finding_id: UUID = Query(...), client_id: UUID = Query(...), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(client_id)
    company_access(u, kid)
    kirim = p.model_dump(exclude_unset=True)
    isi = {_KOLOM[k]: v for k, v in kirim.items() if v is not None or k not in ("description", "amount", "risk", "status", "likelihood", "impact")}
    if not isi:
        raise HTTPException(422, "Nothing to change.")
    with dbc.SessionLocal() as s:
        r = _temuan(s, kid, finding_id)
        s.execute(text(f"update audit_center_findings set {', '.join(f'{k}=:{k}' for k in isi)}, updated_at=now() where id=:i and client_id=:c"), {**isi, "i": str(finding_id), "c": kid})
        kode, status = f"AUD-{r['finding_no']:03d}", isi.get("status")
        naik = isi.get("risk") if isi.get("risk") not in (None, r["risk"]) else None
        aksi = f"set {kode} to {naik} risk" if naik else f"marked {kode} as {status}" if status and status != r["status"] else f"updated {kode}"
        _catat(s, kid, u, aksi, "resolved" if status == "Resolved" else "response" if isi.get("management_response") else "finding", finding_id)
        s.commit()
    return {"id": str(finding_id)}


@router.post("/addAuditEvidence", summary="Lampirkan bukti (Supervisor+)")
async def tambah_bukti(file: UploadFile = File(...), finding_id: UUID = Query(...), client_id: UUID = Query(...), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(client_id)
    company_access(u, kid)
    nama = PurePath((file.filename or "").replace("\\", "/")).name.replace("\x00", "")[:255]
    jenis = JENIS_BUKTI.get(PurePath(nama).suffix.lower())
    if not jenis:
        raise HTTPException(422, "Use a PDF, image, Excel, Word, CSV, or text file.")
    isi = await file.read(MAKS_BUKTI + 1)
    if not isi or len(isi) > MAKS_BUKTI:
        raise HTTPException(422, "The file is empty." if not isi else "The file is larger than 10 MB.")
    with dbc.SessionLocal() as s:
        r = _temuan(s, kid, finding_id)
        baru = s.execute(text("""insert into audit_center_evidence (client_id, finding_id, file_name, mime_type, file_size, content, uploaded_by, uploaded_by_name)
            values (:c, :f, :nama, :m, :z, :isi, :u, :n) returning id"""),
                         {"c": kid, "f": str(finding_id), "nama": nama, "m": jenis, "z": len(isi), "isi": isi, "u": u.get("id"), "n": bc._nama(u)}).scalar()
        _catat(s, kid, u, f"attached {nama} to AUD-{r['finding_no']:03d}", "evidence", finding_id)
        s.commit()
    return {"id": str(baru)}


@router.get("/getAuditEvidenceFile", summary="Unduh bukti")
def unduh_bukti(evidence_id: UUID = Query(...), client_id: UUID = Query(...), u: Dict[str, Any] = Depends(get_current_user_v1)):
    company_access(u, str(client_id))
    with dbc.SessionLocal() as s:
        r = s.execute(text("select file_name, mime_type, content from audit_center_evidence where id=:i and client_id=:c"), {"i": str(evidence_id), "c": str(client_id)}).mappings().first()
    if r is None:
        raise HTTPException(404, "File not found.")
    return Response(bytes(r["content"]), media_type=r["mime_type"], headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(r['file_name'])}", "X-Content-Type-Options": "nosniff"})


@router.delete("/deleteAuditEvidence", summary="Hapus bukti (Supervisor+)")
def hapus_bukti(evidence_id: UUID = Query(...), client_id: UUID = Query(...), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(client_id)
    company_access(u, kid)
    with dbc.SessionLocal() as s:
        r = s.execute(text("delete from audit_center_evidence where id=:i and client_id=:c returning finding_id, file_name"), {"i": str(evidence_id), "c": kid}).mappings().first()
        if r is None:
            raise HTTPException(404, "File not found.")
        _catat(s, kid, u, f"removed {r['file_name']}", "evidence", r["finding_id"])
        s.commit()
    return {"deleted": True}


@router.patch("/updateAuditStage", summary="Tandai / batalkan tahapan (Supervisor+)")
def ubah_tahapan(p: StageIn, stage_id: str = Query(..., max_length=30), client_id: UUID = Query(...), tahun: Optional[int] = Query(None, ge=1900, le=9998), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(client_id)
    company_access(u, kid)
    nama = dict(TAHAPAN).get(stage_id)
    if nama is None:
        raise HTTPException(404, "Stage not found.")
    k = {"c": kid, "t": tahun or date.today().year, "s": stage_id, "u": u.get("id")}
    with dbc.SessionLocal() as s:
        if p.done:
            s.execute(text("insert into audit_center_stages (client_id, fiscal_year, stage_key, done_by) values (:c, :t, :s, :u) on conflict do nothing"), k)
        else:
            s.execute(text("delete from audit_center_stages where client_id=:c and fiscal_year=:t and stage_key=:s"), k)
        _catat(s, kid, u, f"{'finished' if p.done else 'reopened'} the {nama} stage", "test")
        s.commit()
    return {"id": stage_id, "done": p.done}


@router.get("/getAuditTrail", summary="Riwayat aktivitas Journal Entry")
def jejak(client_id: UUID = Query(...), limit: int = Query(200, ge=1, le=1000), u: Dict[str, Any] = Depends(get_current_user_v1)):
    company_access(u, str(client_id))
    with dbc.SessionLocal() as s:
        # Dibaca dari jurnalnya sendiri (dibuat / diposting), jadi lengkap walau log aktivitas belum ada waktu jurnal itu dibuat.
        rows = s.execute(text("""
            select d.id, d.je_number, d.source_type, d.status, d.total_debit, d.created_at, d.posted_at,
                   coalesce(p.nama_user, d.posted_by::text) posted_by, coalesce(d.created_by_name, c.nama_user, '') created_by
            from financial_transaction_journal_entry_drafts d
            left join management_users p on p.id_user::text = d.posted_by::text
            left join management_users c on c.id_user::text = d.created_by::text
            where d.management_client_id=:c and d.deleted_at is null
            order by coalesce(d.posted_at, d.created_at) desc nulls last, d.je_number desc limit :n"""), {"c": str(client_id), "n": limit}).mappings().all()
    return {"trail": [{"id": str(r["id"]), "user": r["posted_by"] or r["created_by"] or "System", "action": "Posted" if r["posted_at"] else "Rejected" if (r["status"] or "").lower() in ("rejected", "void") else "Created",
                       "module": r["source_type"] or "Journal Entry", "record": r["je_number"], "amount": float(r["total_debit"] or 0), "at": _iso(r["posted_at"] or r["created_at"])} for r in rows]}
