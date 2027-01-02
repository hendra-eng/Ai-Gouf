"""
modules/transactions/sales_v1.py
==================================
Fitur "Transactions > Sales" versi REST API standar:
/api/v1/transactions/sales/...

Mengikuti standar YANG SAMA dengan modules/auth/v1.py & modules/management/
clients_v1.py (lihat file-file itu untuk alasan detailnya):

    - Routing versi: /api/[version]/[group]/[fitur].
    - Response SELALU pakai amplop standar {status, message, data, errors}
      -- modules/api_response.py.
    - Autentikasi (WAJIB header "Authorization: Bearer <token>" yang
      valid, ATAU cookie httpOnly "gouf_session") ditegakkan di MIDDLEWARE
      `jwt_v1_middleware` (modules/auth/v1.py), yang sudah menjaga SELURUH
      grup /api/v1/** -- paket ini tidak perlu middleware sendiri.
    - Endpoint yang mengubah data (create/update/delete) dibatasi
      `Depends(_require_level_v1(3))` -- Supervisor ke atas -- SAMA
      seperti mayoritas endpoint mutasi data akuntansi lain di main.py
      (Depends(auth.require_level(3))). Endpoint baca (list/detail) cukup
      token valid (any authenticated user).

Data disimpan di 6 tabel `financial_transaction_sales_*` (DDL: root/
ddl-table bagian "FITUR TRANSACTIONS > SALES", ORM: db_client.py::
SalesSourceFile/SalesSourceRow/SalesInvoice/SalesAccountMapping/
SalesException/SalesActivityLog). client_id di SELURUH tabel reference
ke management_users(id_user) (akun client_lv_1..9, lihat RBAC.md),
BUKAN management_clients ataupun clients(id) lama. Soft-delete lewat
kolom deleted_at/deleted_by (pola sama seperti management_clients),
kecuali financial_transaction_sales_activity_log yang append-only (tidak
ada update/soft-delete -- jejak aktivitas tidak boleh diubah).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, HTTPException
from pydantic import BaseModel, Field

import db_client as dbc
from .final_access import require_company, source_access, sales_row_access
from ..auth.v1 import get_current_user_v1
from ..auth.core import role_level
from .je_controls import company_access, allow_self
from ..management.clients_v1 import _require_level_v1  # satu definisi bersama (sebelumnya disalin di file ini)
from ..api_response import gagal, sukses
from ..logging_config import get_module_logger

logger = get_module_logger("transactions_sales_v1")

router = APIRouter(prefix="/api/v1/transactions/sales", tags=["transactions-sales-v1"])


FINAL_SALES = {"posted", "partial", "paid"}

def _sales_access(row, user):
    if not row:
        raise HTTPException(404, "Invoice not found.")
    company_access(user, row.get("management_client_id"))

def _mapping_invoice(invoice_id, user, write=False):
    row=dbc.get_sales_invoice_by_id(invoice_id)
    _sales_access(row,user)
    if write and str(row.get("posting_status")).lower() in FINAL_SALES|{"approved"}:
        raise HTTPException(409,"Return an approved invoice to draft before changing mapping. Posted mapping is protected.")
    return row

def _mapping_access(mapping,user,write=False):
    if not mapping:raise HTTPException(404,"Account mapping not found.")
    return _mapping_invoice(mapping["invoice_id"],user,write)

def _sales_transition(row, new_status, user):
    _sales_access(row, user)
    old = str(row.get("posting_status") or "").lower()
    new = str(new_status or "").lower()
    if new == "posted":
        if role_level(user.get("role")) < 4:
            raise HTTPException(403, "Manager or higher is required to post.")
        if old != "approved":
            raise HTTPException(409, "Approve the invoice before posting.")
    elif new == "approved":
        # Draft hasil Create Invoice boleh langsung disetujui di Journal Preview (sama dengan Purchase & Journal Entry).
        if old not in {"draft", "review"}:
            raise HTTPException(409, "Only draft or submitted invoices can be approved.")
        with dbc.SessionLocal() as session:
            obj = session.get(dbc.SalesInvoice,row["id"])
            if obj and str(obj.created_by or "") == str(user.get("id")) and not allow_self(session,row["management_client_id"]):
                raise HTTPException(409, "A different user must approve this invoice. To approve your own work, turn on Settings > Company > Manual transaction approval.")
    elif new in {"draft","review"}:
        if old in FINAL_SALES:
            raise HTTPException(409, "Posted invoices cannot be reopened.")
    else:
        raise HTTPException(422, "Use the invoice workflow for status changes.")

# ============================================================
# SKEMA REQUEST -- 1) Source Files
# ============================================================

class SalesSourceFileCreateRequest(BaseModel):
    client_id: Optional[str] = None
    # [BARU] Klien (management_clients) yang laporannya sedang diupload --
    # WAJIB dipilih user lewat dropdown saat upload (lihat root/
    # SALES_IMPORT_TEMPLATES.md). Dipakai sebagai key pencocokan/pembuatan
    # template pola kolom, terpisah dari client_id di atas (management_users,
    # akun yang login/upload).
    management_client_id: str
    file_name: str = Field(..., min_length=1, max_length=255)
    file_type: Optional[str] = Field(None, max_length=20)
    storage_path: Optional[str] = None
    period_label: Optional[str] = Field(None, max_length=50)
    customer_hint: Optional[str] = Field(None, max_length=255)
    rows_detected: int = 0
    rows_valid: int = 0
    rows_invalid: int = 0
    duplicate_count: int = 0
    status_ekstraksi: str = Field("Diproses", max_length=20)
    status_mapping: str = Field("Diproses", max_length=20)
    confidence_score: Optional[float] = None
    dpp_total: float = 0
    ppn_total: float = 0
    grand_total: float = 0
    extraction_duration_ms: Optional[int] = None
    ai_model_version: Optional[str] = Field(None, max_length=50)
    mapping_rules: Optional[Dict[str, Any]] = None
    template_id: Optional[str] = None
    processed_by: Optional[str] = Field(None, max_length=255)
    uploaded_at: Optional[datetime] = None
    uploaded_by: Optional[str] = None


class SalesSourceFileUpdateRequest(BaseModel):
    """Semua field opsional -- update bersifat partial."""
    client_id: Optional[str] = None
    management_client_id: Optional[str] = None
    file_name: Optional[str] = Field(None, min_length=1, max_length=255)
    file_type: Optional[str] = Field(None, max_length=20)
    storage_path: Optional[str] = None
    period_label: Optional[str] = Field(None, max_length=50)
    customer_hint: Optional[str] = Field(None, max_length=255)
    rows_detected: Optional[int] = None
    rows_valid: Optional[int] = None
    rows_invalid: Optional[int] = None
    duplicate_count: Optional[int] = None
    status_ekstraksi: Optional[str] = Field(None, max_length=20)
    status_mapping: Optional[str] = Field(None, max_length=20)
    confidence_score: Optional[float] = None
    dpp_total: Optional[float] = None
    ppn_total: Optional[float] = None
    grand_total: Optional[float] = None
    extraction_duration_ms: Optional[int] = None
    ai_model_version: Optional[str] = Field(None, max_length=50)
    mapping_rules: Optional[Dict[str, Any]] = None
    template_id: Optional[str] = None
    processed_by: Optional[str] = Field(None, max_length=255)
    uploaded_at: Optional[datetime] = None
    uploaded_by: Optional[str] = None


# ============================================================
# SKEMA REQUEST -- 2) Source Rows
# ============================================================

class SalesSourceRowCreateRequest(BaseModel):
    source_file_id: str
    client_id: Optional[str] = None
    row_no: int
    tanggal: Optional[date] = None
    no_invoice: Optional[str] = Field(None, max_length=100)
    nama_customer: Optional[str] = Field(None, max_length=255)
    cabang: Optional[str] = Field(None, max_length=100)
    dpp: float = 0
    ppn: float = 0
    total: float = 0
    is_valid: bool = True
    validation_notes: Optional[str] = None
    is_duplicate_candidate: bool = False


class SalesSourceRowUpdateRequest(BaseModel):
    client_id: Optional[str] = None
    row_no: Optional[int] = None
    tanggal: Optional[date] = None
    no_invoice: Optional[str] = Field(None, max_length=100)
    nama_customer: Optional[str] = Field(None, max_length=255)
    cabang: Optional[str] = Field(None, max_length=100)
    dpp: Optional[float] = None
    ppn: Optional[float] = None
    total: Optional[float] = None
    is_valid: Optional[bool] = None
    validation_notes: Optional[str] = None
    is_duplicate_candidate: Optional[bool] = None


# ============================================================
# SKEMA REQUEST -- 3) Invoices
# ============================================================

class SalesInvoiceCreateRequest(BaseModel):
    client_id: Optional[str] = None
    management_client_id: Optional[str] = None  # [BARU] id management_clients pemilik transaksi (filter Financial Statements)
    invoice_no: str = Field(..., min_length=1, max_length=100)
    invoice_date: date
    due_date: Optional[date] = None
    customer_name: str = Field(..., min_length=1, max_length=255)
    customer_npwp: Optional[str] = Field(None, max_length=30)
    description: Optional[str] = None
    transaction_type: Optional[str] = Field(None, max_length=50)
    project_name: Optional[str] = Field(None, max_length=255)
    sales_person: Optional[str] = Field(None, max_length=255)
    term_of_payment: Optional[str] = Field(None, max_length=50)
    cabang: Optional[str] = Field(None, max_length=100)
    dpp: float = 0
    ppn: float = 0
    pph: float = 0
    gross_amount: float = 0
    paid_amount: float = 0
    tax_invoice_status: str = Field("Belum Terbit Faktur", max_length=30)
    posting_status: str = Field("Draft", max_length=20)
    reconcile_status: str = Field("Unreconciled", max_length=20)
    journal_sync_status: str = Field("Pending", max_length=20)
    journal_entry_id: Optional[str] = None
    source_row_id: Optional[str] = None
    posted_at: Optional[datetime] = None
    posted_by: Optional[str] = None


class SalesInvoiceUpdateRequest(BaseModel):
    client_id: Optional[str] = None
    management_client_id: Optional[str] = None  # [BARU] id management_clients pemilik transaksi (filter Financial Statements)
    invoice_no: Optional[str] = Field(None, min_length=1, max_length=100)
    invoice_date: Optional[date] = None
    due_date: Optional[date] = None
    customer_name: Optional[str] = Field(None, min_length=1, max_length=255)
    customer_npwp: Optional[str] = Field(None, max_length=30)
    description: Optional[str] = None
    transaction_type: Optional[str] = Field(None, max_length=50)
    project_name: Optional[str] = Field(None, max_length=255)
    sales_person: Optional[str] = Field(None, max_length=255)
    term_of_payment: Optional[str] = Field(None, max_length=50)
    cabang: Optional[str] = Field(None, max_length=100)
    dpp: Optional[float] = None
    ppn: Optional[float] = None
    pph: Optional[float] = None
    gross_amount: Optional[float] = None
    paid_amount: Optional[float] = None
    tax_invoice_status: Optional[str] = Field(None, max_length=30)
    posting_status: Optional[str] = Field(None, max_length=20)
    reconcile_status: Optional[str] = Field(None, max_length=20)
    journal_sync_status: Optional[str] = Field(None, max_length=20)
    journal_entry_id: Optional[str] = None
    source_row_id: Optional[str] = None
    posted_at: Optional[datetime] = None
    posted_by: Optional[str] = None


# ============================================================
# SKEMA REQUEST -- 4) Account Mappings
# ============================================================

class SalesAccountMappingCreateRequest(BaseModel):
    client_id: Optional[str] = None
    invoice_id: str
    piutang_account_code: str = Field(..., max_length=50)
    piutang_account_name: Optional[str] = Field(None, max_length=200)
    pendapatan_account_code: str = Field(..., max_length=50)
    pendapatan_account_name: Optional[str] = Field(None, max_length=200)
    ppn_account_code: Optional[str] = Field(None, max_length=50)
    ppn_account_name: Optional[str] = Field(None, max_length=200)
    pph_account_code: Optional[str] = Field(None, max_length=50)
    pph_account_name: Optional[str] = Field(None, max_length=200)
    is_ai_suggested: bool = True
    ai_confidence: Optional[float] = None
    mapped_by: Optional[str] = None
    mapped_at: Optional[datetime] = None


class SalesAccountMappingUpdateRequest(BaseModel):
    piutang_account_code: Optional[str] = Field(None, max_length=50)
    piutang_account_name: Optional[str] = Field(None, max_length=200)
    pendapatan_account_code: Optional[str] = Field(None, max_length=50)
    pendapatan_account_name: Optional[str] = Field(None, max_length=200)
    ppn_account_code: Optional[str] = Field(None, max_length=50)
    ppn_account_name: Optional[str] = Field(None, max_length=200)
    pph_account_code: Optional[str] = Field(None, max_length=50)
    pph_account_name: Optional[str] = Field(None, max_length=200)
    is_ai_suggested: Optional[bool] = None
    ai_confidence: Optional[float] = None
    mapped_by: Optional[str] = None
    mapped_at: Optional[datetime] = None


# ============================================================
# SKEMA REQUEST -- 5) Exceptions
# ============================================================

class SalesExceptionCreateRequest(BaseModel):
    client_id: Optional[str] = None
    invoice_id: Optional[str] = None
    source_row_id: Optional[str] = None
    exception_type: str = Field(..., max_length=100)
    priority: str = Field("Medium", max_length=10)
    status: str = Field("Open", max_length=20)
    ai_confidence: Optional[float] = None
    ai_suggestion: Optional[str] = None
    source_snippet: Optional[Dict[str, Any]] = None
    assigned_to: Optional[str] = None
    resolved_at: Optional[datetime] = None
    resolved_by: Optional[str] = None


class SalesExceptionUpdateRequest(BaseModel):
    invoice_id: Optional[str] = None
    source_row_id: Optional[str] = None
    exception_type: Optional[str] = Field(None, max_length=100)
    priority: Optional[str] = Field(None, max_length=10)
    status: Optional[str] = Field(None, max_length=20)
    ai_confidence: Optional[float] = None
    ai_suggestion: Optional[str] = None
    source_snippet: Optional[Dict[str, Any]] = None
    assigned_to: Optional[str] = None
    resolved_at: Optional[datetime] = None
    resolved_by: Optional[str] = None


# ============================================================
# SKEMA REQUEST -- 6) Activity Log (append-only)
# ============================================================

class SalesActivityLogCreateRequest(BaseModel):
    client_id: Optional[str] = None
    invoice_id: Optional[str] = None
    event_type: str = Field(..., max_length=50)
    description: str
    reference_no: Optional[str] = Field(None, max_length=100)
    performed_by: str = Field(..., max_length=255)


# ============================================================
# ENDPOINTS -- 1) Source Files
# ============================================================

@router.post(
    "/source-files",
    summary="Registrasi file upload tab Source Data (khusus Supervisor ke atas)",
    responses={
        201: {"description": "Source file berhasil dibuat."},
        401: {"description": "Token tidak dikirim / tidak valid."},
        403: {"description": "Akun tidak memenuhi level minimal (Tahap 3 / Supervisor)."},
        422: {"description": "Payload tidak valid."},
    },
)
def buat_source_file(
    payload: SalesSourceFileCreateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    require_company(current_user,payload.management_client_id,3)
    payload.client_id=payload.management_client_id
    dibuat = dbc.create_sales_source_file(payload.model_dump(), created_by=current_user.get("id"))
    if dibuat is None:
        return gagal(message="Gagal membuat source file (kesalahan database).", status_code=500)
    return sukses(data=dibuat, message="Source file berhasil dibuat.", status_code=201)


def _isi_period_dari_nama_file(row: Dict[str, Any]) -> Dict[str, Any]:
    """File lama yang period_label-nya masih kosong: isi dari NAMA FILE saat dibaca (tanpa ubah DB)."""
    if row and not row.get("period_label"):
        from .sales_import_v1 import _period_label_dari_nama_file
        label = _period_label_dari_nama_file(row.get("file_name"))
        if label:
            return {**row, "period_label": label}
    return row


@router.get(
    "/source-files",
    summary="Daftar source file (tab Source Data)",
    responses={200: {"description": "OK."}, 401: {"description": "Token tidak dikirim / tidak valid."}},
)
def daftar_source_file(
    client_id: Optional[str] = Query(None, description="Filter berdasarkan client_id (management_users.id_user)."),
    termasuk_nonaktif: bool = Query(False, description="Sertakan yang sudah di-soft-delete."),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    require_company(_current_user,client_id,1)
    data = dbc.list_sales_source_files(management_client_id=client_id, termasuk_nonaktif=termasuk_nonaktif)
    # rows_pending = baris yang masih bisa dijadikan invoice; frontend menyembunyikan Buat Semua Invoice kalau semuanya 0.
    pending = dbc.hitung_sales_baris_siap_invoice([str(r["id"]) for r in data])
    for r in data:
        r["rows_pending"] = pending.get(str(r["id"]), 0)
    return sukses(data=[_isi_period_dari_nama_file(r) for r in data], message="OK")


@router.get(
    "/source-files/{source_file_id}",
    summary="Detail 1 source file",
    responses={200: {"description": "OK."}, 401: {"description": "Token tidak dikirim / tidak valid."}, 404: {"description": "Tidak ditemukan."}},
)
def detail_source_file(
    source_file_id: str,
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    source_access(_current_user,dbc.SalesSourceFile,source_file_id,1,include_deleted=termasuk_nonaktif)
    data = dbc.get_sales_source_file_by_id(source_file_id, termasuk_nonaktif=termasuk_nonaktif)
    if data is None:
        return gagal(message="Source file tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=_isi_period_dari_nama_file(data), message="OK")


@router.put(
    "/source-files/{source_file_id}",
    summary="Update source file (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Token tidak dikirim / tidak valid."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def update_source_file(
    source_file_id: str,
    payload: SalesSourceFileUpdateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    source_access(current_user,dbc.SalesSourceFile,source_file_id,3)
    if {"client_id","management_client_id"}.intersection(payload.model_fields_set): raise HTTPException(422,"Cannot change source company.")
    diupdate = dbc.update_sales_source_file(source_file_id, payload.model_dump(exclude_unset=True), updated_by=current_user.get("id"))
    if diupdate is None:
        return gagal(message="Source file tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=diupdate, message="Source file berhasil diupdate.")


@router.delete(
    "/source-files/{source_file_id}",
    summary="Nonaktifkan (soft-delete) source file (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Token tidak dikirim / tidak valid."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def hapus_source_file(
    source_file_id: str,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    # [DIUBAH] Hapus TOTAL: source file + baris + semua invoice turunannya (juga yang sudah Posted) di semua tab Sales.
    source_access(current_user,dbc.SalesSourceFile,source_file_id,4)
    hasil = dbc.hapus_total_source_file(source_file_id)
    if not hasil.get("ok"):
        if hasil.get("kode") == "SOURCE_ALREADY_PROMOTED":
            return gagal(message="This file has generated transactions. Keep the source and use the native correction/reversal workflow; no records were deleted.", errors={"code":"SOURCE_ALREADY_PROMOTED"}, status_code=409)
        if hasil.get("kode") == "SOURCE_ASSET_LINKED":
            return gagal(message="Resolve existing asset links in Match Assets before deleting the unpromoted file.", errors={"code":"SOURCE_ASSET_LINKED"}, status_code=409)
        if hasil.get("kode") == "NOT_FOUND":
            return gagal(message="Source file tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
        if hasil.get("kode") == "ADA_PELUNASAN":
            return gagal(
                message=(f"{hasil['jumlah']} invoice dari file ini sudah punya pelunasan di Cash & Bank. "
                         "Batalkan pelunasannya di Cash & Bank dulu, lalu hapus file ini lagi."),
                errors={"code": "ADA_PELUNASAN"}, status_code=409)
        return gagal(message="Gagal menghapus source file (kesalahan database).", errors={"code": "DB_ERROR"}, status_code=500)
    return sukses(
        data=hasil,
        message=f"Source file dihapus permanen beserta {hasil['invoice_dihapus']} invoice dan {hasil['baris_dihapus']} baris datanya.",
    )


# ============================================================
# ENDPOINTS -- 2) Source Rows
# ============================================================

@router.post(
    "/source-rows",
    summary="Buat baris preview hasil parsing file (khusus Supervisor ke atas)",
    responses={201: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 422: {"description": "Payload tidak valid."}},
)
def buat_source_row(
    payload: SalesSourceRowCreateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    payload.client_id=source_access(current_user,dbc.SalesSourceFile,payload.source_file_id,3)
    dibuat = dbc.create_sales_source_row(payload.model_dump(), created_by=current_user.get("id"))
    if dibuat is None:
        return gagal(message="Gagal membuat source row (kesalahan database).", status_code=500)
    return sukses(data=dibuat, message="Source row berhasil dibuat.", status_code=201)


@router.get(
    "/source-rows",
    summary="Daftar baris preview (filter per source_file)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}},
)
def daftar_source_row(
    source_file_id: Optional[str] = Query(None),
    client_id: Optional[str] = Query(None),
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    source_access(_current_user,dbc.SalesSourceFile,source_file_id,1,include_deleted=termasuk_nonaktif)
    data = dbc.list_sales_source_rows(source_file_id=source_file_id, client_id=client_id, termasuk_nonaktif=termasuk_nonaktif)
    if source_file_id:  # tandai baris yang sudah jadi invoice (UI: panel "Invoice sudah dibuat")
        sudah = dbc.sales_source_row_id_sudah_jadi_invoice(source_file_id)
        for r in data:
            r["invoice_dibuat"] = str(r.get("id")) in sudah
    return sukses(data=data, message="OK")


@router.get(
    "/source-rows/{source_row_id}",
    summary="Detail 1 baris preview",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Tidak ditemukan."}},
)
def detail_source_row(
    source_row_id: str,
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    sales_row_access(_current_user,source_row_id,1,include_deleted=termasuk_nonaktif)
    data = dbc.get_sales_source_row_by_id(source_row_id, termasuk_nonaktif=termasuk_nonaktif)
    if data is None:
        return gagal(message="Source row tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=data, message="OK")


@router.put(
    "/source-rows/{source_row_id}",
    summary="Update baris preview (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def update_source_row(
    source_row_id: str,
    payload: SalesSourceRowUpdateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    sales_row_access(current_user,source_row_id,3)
    if "client_id" in payload.model_fields_set: raise HTTPException(422,"Cannot change source company.")
    diupdate = dbc.update_sales_source_row(source_row_id, payload.model_dump(exclude_unset=True), updated_by=current_user.get("id"))
    if diupdate is None:
        return gagal(message="Source row tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=diupdate, message="Source row berhasil diupdate.")


@router.delete(
    "/source-rows/{source_row_id}",
    summary="Nonaktifkan (soft-delete) baris preview (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def hapus_source_row(
    source_row_id: str,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    sales_row_access(current_user,source_row_id,3)
    berhasil = dbc.soft_delete_sales_source_row(source_row_id, deleted_by=current_user.get("id"))
    if not berhasil:
        return gagal(message="Source row tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(message="Source row berhasil dinonaktifkan.")


# ============================================================
# ENDPOINTS -- 3) Invoices (entitas inti: Sales Transaction / Journal
# Preview / Posted)
# ============================================================

@router.post(
    "/invoices",
    summary="Buat invoice penjualan baru (khusus Supervisor ke atas)",
    responses={
        201: {"description": "Invoice berhasil dibuat."},
        401: {"description": "Unauthorized."},
        403: {"description": "Forbidden."},
        409: {"description": "invoice_no sudah dipakai untuk client_id ini."},
        422: {"description": "Payload tidak valid."},
    },
)
def buat_invoice(
    payload: SalesInvoiceCreateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    company_access(current_user, payload.management_client_id)
    if payload.posting_status.lower() not in {"draft","review"}:
        raise HTTPException(422, "New invoices must start in draft or review.")
    payload.posting_status = payload.posting_status.capitalize()
    payload.client_id = current_user.get("id")
    payload.posted_at = None
    payload.posted_by = None
    payload.journal_entry_id = None
    payload.journal_sync_status = "Pending"
    if dbc.get_sales_invoice_by_management_client_and_no(payload.management_client_id, payload.invoice_no):
        return gagal(
            message="invoice_no ini sudah dipakai untuk client_id ini.",
            errors={"code": "DUPLICATE_INVOICE_NO", "field": "invoice_no"},
            status_code=409,
        )
    from . import duplicate_guard as ganda
    with ganda.kunci(payload.management_client_id):
        # refs dikosongkan: nomor invoice bawaan form selalu baru, jadi tidak membuktikan transaksinya berbeda.
        ganda.tolak_bila_ganda(payload.management_client_id, ganda.dok_penjualan(
            payload.invoice_no, payload.invoice_date, payload.customer_name, payload.dpp, payload.ppn, payload.description, refs=frozenset()))
        dibuat = dbc.create_sales_invoice(payload.model_dump(), created_by=current_user.get("id"))
    if dibuat is None:
        return gagal(message="Gagal membuat invoice (kesalahan database).", status_code=500)
    return sukses(data=dibuat, message="Invoice berhasil dibuat.", status_code=201)


@router.get(
    "/invoices",
    summary="Daftar invoice penjualan (tab Sales Transaction/Journal Preview/Posted)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}},
)
def daftar_invoice(
    client_id: Optional[str] = Query(None),
    posting_status: Optional[str] = Query(None, description="Draft/Review/Approved/Posted/Partial/Paid"),
    termasuk_nonaktif: bool = Query(False),
    management_client_id: Optional[str] = Query(None, description="Company (management_clients.id) -- filter utama semua tab Sales."),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    if management_client_id: company_access(_current_user, management_client_id)
    data = dbc.list_sales_invoices(client_id=client_id, posting_status=posting_status, termasuk_nonaktif=termasuk_nonaktif,
                                   management_client_id=management_client_id)
    return sukses(data=[r for r in data if r.get("management_client_id") and dbc.user_has_client_access(_current_user.get("id"),r["management_client_id"],_current_user.get("role"))], message="OK")


@router.get(
    "/invoices/{invoice_id}",
    summary="Detail 1 invoice penjualan",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Tidak ditemukan."}},
)
def detail_invoice(
    invoice_id: str,
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    data = dbc.get_sales_invoice_by_id(invoice_id, termasuk_nonaktif=termasuk_nonaktif)
    if data is None:
        return gagal(message="Invoice tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    _sales_access(data, _current_user)
    return sukses(data=data, message="OK")


@router.put(
    "/invoices/{invoice_id}",
    summary="Update invoice penjualan (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def update_invoice(
    invoice_id: str,
    payload: SalesInvoiceUpdateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    data = payload.model_dump(exclude_unset=True)
    lama = dbc.get_sales_invoice_by_id(invoice_id)
    _sales_access(lama,current_user)
    if any(k in data and data[k] != lama.get(k) for k in ("client_id","management_client_id")):
        raise HTTPException(422,"Invoice company cannot be changed.")
    for k in ("client_id","management_client_id","posted_by","posted_at","journal_entry_id","journal_sync_status","paid_amount","reconcile_status"):
        data.pop(k,None)
    old_status = str(lama.get("posting_status") or "").lower()
    if old_status in FINAL_SALES:
        if any(k in data and (float(data[k]) != float(lama.get(k) or 0) if k in {"dpp","ppn","pph","gross_amount"} and data[k] is not None else data[k] != lama.get(k)) for k in ("invoice_no","invoice_date","dpp","ppn","pph","gross_amount","posting_status","customer_name")):
            raise HTTPException(409,"Posted invoice accounting fields are immutable; use a correction.")
    if data.get("posting_status"):
        data["posting_status"] = str(data["posting_status"]).capitalize()
        if data["posting_status"] in ("Approved","Posted") and any(k in data for k in ("invoice_no","invoice_date","customer_name","dpp","ppn","pph","gross_amount")):
            raise HTTPException(422,"Save invoice changes before approving or posting.")
        _sales_transition(lama,data["posting_status"],current_user)
        if data["posting_status"] == "Posted":
            data.update(posted_at=datetime.now(timezone.utc),posted_by=current_user.get("id"),journal_sync_status="Synced")
    elif old_status == "approved" and any(k in data and data[k] != lama.get(k) for k in ("invoice_no","invoice_date","dpp","ppn","pph","gross_amount","customer_name")):
        data["posting_status"] = "Draft"
    status_baru = data.get("posting_status")
    baru_diposting = False
    if status_baru in ("Approved", "Posted"):
        lama = dbc.get_sales_invoice_by_id(invoice_id)
        if lama is None:
            return gagal(message="Invoice tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
        # Akun jurnal mengikuti COA klien: invoice tanpa mapping otomatis
        # dibuatkan dari akun default klien (template Sales), lalu saat
        # posting semua akunnya wajib ada di master COA klien.
        dbc.pastikan_mapping_sales(invoice_id, dibuat_oleh=current_user.get("id"))
        if status_baru == "Posted" and lama.get("posting_status") not in ("Posted", "Partial", "Paid"):
            alasan = dbc.validasi_posting_sales(invoice_id)
            if alasan:
                return gagal(
                    message=f"Invoice {lama.get('invoice_no')} cannot be posted: {' '.join(alasan)}",
                    errors={"code": "INVALID_ACCOUNTS", "reasons": alasan},
                    status_code=422,
                )
            baru_diposting = True
    diupdate = dbc.update_sales_invoice(invoice_id, data, updated_by=current_user.get("id"), expected_status=lama.get("posting_status"))
    if diupdate is None:
        return gagal(message="Invoice tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    pesan = "Invoice berhasil diupdate."
    if baru_diposting:
        # Invoice baru diposting -> coba cocokkan ke mutasi bank yang sudah di-upload (toggle Auto-match; tidak pernah menggagalkan posting).
        from . import bank_cash_willi as bc
        pesan += bc.pesan_auto_match_ringkas(
            bc.auto_match_setelah_invoice_posted(diupdate.get("management_client_id") or lama.get("management_client_id"), current_user))
    return sukses(data=diupdate, message=pesan)


class SalesBulkPostRequest(BaseModel):
    invoice_ids: List[str] = Field(..., min_length=1, max_length=1000)


@router.post(
    "/invoices/bulk-post",
    summary="Post banyak invoice sekaligus (checkbox di tab Sales Transaction; khusus Supervisor ke atas)",
    responses={200: {"description": "OK -- ringkasan posted / skipped / failed per invoice."}},
)
def bulk_post_invoices(
    payload: SalesBulkPostRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(4)),
):
    """Aturan sama persis dengan PUT /invoices/{id} posting_status=Posted (mapping otomatis dari
    akun default klien + validasi_posting_sales). Diproses per invoice: yang gagal validasi
    dilaporkan, sisanya tetap diposting. Auto-match bank dijalankan SEKALI per klien di akhir."""
    uid = current_user.get("id")
    nama = current_user.get("nama") or current_user.get("username") or "System"
    posted: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    klien_diposting: set = set()
    for invoice_id in dict.fromkeys(payload.invoice_ids):  # buang id dobel, urutan tetap
        lama = dbc.get_sales_invoice_by_id(invoice_id)
        if lama is None:
            failed.append({"id": invoice_id, "invoice_no": None, "reason": "Invoice not found."})
            continue
        try:
            _sales_access(lama,current_user)
        except HTTPException:
            failed.append({"id":invoice_id,"reason":"Invoice not found or inaccessible."})
            continue
        no = lama.get("invoice_no")
        if lama.get("posting_status") in ("Posted", "Partial", "Paid"):
            skipped.append({"id": invoice_id, "invoice_no": no, "reason": "Already posted."})
            continue
        try:
            _sales_transition(lama,"Posted",current_user)
            dbc.pastikan_mapping_sales(invoice_id, dibuat_oleh=uid)
            alasan = dbc.validasi_posting_sales(invoice_id)
            if alasan:
                failed.append({"id": invoice_id, "invoice_no": no, "reason": " ".join(alasan)})
                continue
            diupdate = dbc.update_sales_invoice(invoice_id, {
                "posting_status": "Posted", "journal_sync_status": "Synced",
                "posted_at": datetime.now(timezone.utc), "posted_by": uid,
            }, updated_by=uid, expected_status=lama.get("posting_status"))
            if diupdate is None:
                failed.append({"id": invoice_id, "invoice_no": no, "reason": "Failed to update the invoice."})
                continue
        except HTTPException as e:
            failed.append({"id":invoice_id,"invoice_no":no,"reason":str(e.detail)})
            continue
        except Exception as e:  # 1 invoice bermasalah tidak menghentikan sisanya
            logger.exception("Bulk post sales gagal untuk invoice %s", invoice_id)
            failed.append({"id": invoice_id, "invoice_no": no, "reason": str(e)[:300] or "Unexpected error."})
            continue
        dbc.create_sales_activity_log({
            "client_id": uid, "invoice_id": invoice_id, "event_type": "POSTING",
            "description": "Sales invoice posted (bulk post)", "reference_no": no, "performed_by": nama,
        }, created_by=uid)
        posted.append({"id": invoice_id, "invoice_no": no})
        klien_diposting.add(diupdate.get("management_client_id") or lama.get("management_client_id"))

    pesan = f"{len(posted)} invoice(s) posted"
    if skipped:
        pesan += f", {len(skipped)} skipped (already posted)"
    if failed:
        pesan += f", {len(failed)} failed"
    pesan += "."
    if posted:
        from . import bank_cash_willi as bc
        for kid in filter(None, klien_diposting):
            try:
                pesan += bc.pesan_auto_match_ringkas(bc.auto_match_setelah_invoice_posted(kid, current_user))
            except Exception:  # auto-match tidak pernah menggagalkan posting
                logger.exception("Auto-match setelah bulk post gagal (klien %s)", kid)
    return sukses(data={"posted": posted, "skipped": skipped, "failed": failed}, message=pesan)


class SalesBulkApproveRequest(BaseModel):
    invoice_ids: List[str] = Field(..., min_length=1, max_length=1000)


@router.post(
    "/invoices/bulk-approve",
    summary="Approve banyak invoice sekaligus (tombol Approve All di tab Journal Preview; khusus Supervisor ke atas)",
    responses={200: {"description": "OK -- ringkasan approved / skipped / failed per invoice."}},
)
def bulk_approve_invoices(
    payload: SalesBulkApproveRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    """Aturan sama dengan PUT /invoices/{id} posting_status=Approved: mapping akun otomatis dari akun
    default klien (pastikan_mapping_sales), lalu status jadi Approved (= \"Siap Posting\" di Journal Preview).
    Yang sudah Approved/Posted/Partial/Paid dilewati; 1 invoice bermasalah tidak menghentikan sisanya.
    Akun dan nilainya diperiksa di sini juga (validasi_posting_sales): invoice yang sudah Approved tidak bisa diubah
    akunnya, jadi yang belum lengkap jangan sampai lolos lalu gagal saat diposting."""
    uid = current_user.get("id")
    approved: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    for invoice_id in dict.fromkeys(payload.invoice_ids):  # buang id dobel, urutan tetap
        lama = dbc.get_sales_invoice_by_id(invoice_id)
        if lama is None:
            failed.append({"id": invoice_id, "invoice_no": None, "reason": "Invoice not found."})
            continue
        try:
            _sales_access(lama,current_user)
        except HTTPException:
            failed.append({"id":invoice_id,"reason":"Invoice not found or inaccessible."})
            continue
        no = lama.get("invoice_no")
        if lama.get("posting_status") in ("Approved", "Posted", "Partial", "Paid"):
            skipped.append({"id": invoice_id, "invoice_no": no, "reason": "Already approved or posted."})
            continue
        try:
            _sales_transition(lama,"Approved",current_user)
            dbc.pastikan_mapping_sales(invoice_id, dibuat_oleh=uid)
            alasan = dbc.validasi_posting_sales(invoice_id)
            if alasan:
                failed.append({"id": invoice_id, "invoice_no": no, "reason": " ".join(alasan)})
                continue
            diupdate = dbc.update_sales_invoice(invoice_id, {"posting_status": "Approved"}, updated_by=uid, expected_status=lama.get("posting_status"))
            if diupdate is None:
                failed.append({"id": invoice_id, "invoice_no": no, "reason": "Failed to update the invoice."})
                continue
        except HTTPException as e:
            failed.append({"id":invoice_id,"invoice_no":no,"reason":str(e.detail)})
            continue
        except Exception as e:  # 1 invoice bermasalah tidak menghentikan sisanya
            logger.exception("Bulk approve sales gagal untuk invoice %s", invoice_id)
            failed.append({"id": invoice_id, "invoice_no": no, "reason": str(e)[:300] or "Unexpected error."})
            continue
        approved.append({"id": invoice_id, "invoice_no": no})

    pesan = f"{len(approved)} invoice(s) approved"
    if skipped:
        pesan += f", {len(skipped)} skipped (already approved/posted)"
    if failed:
        pesan += f", {len(failed)} failed"
    pesan += "."
    return sukses(data={"approved": approved, "skipped": skipped, "failed": failed}, message=pesan)


@router.delete(
    "/invoices/{invoice_id}",
    summary="Nonaktifkan (soft-delete) invoice (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def hapus_invoice(
    invoice_id: str,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    row = dbc.get_sales_invoice_by_id(invoice_id)
    _sales_access(row,current_user)
    if str(row.get("posting_status")).lower() in FINAL_SALES|{"approved"}:
        raise HTTPException(409,"Return an approved invoice to draft before deleting. Posted invoices require a correction.")
    berhasil = dbc.soft_delete_sales_invoice(invoice_id, deleted_by=current_user.get("id"))
    if not berhasil:
        return gagal(message="Invoice tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(message="Invoice berhasil dinonaktifkan.")


# ============================================================
# ENDPOINTS -- 4) Account Mappings (Accounting Classification)
# ============================================================

@router.post(
    "/account-mappings",
    summary="Simpan pemetaan akun 1 invoice (khusus Supervisor ke atas)",
    responses={
        201: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."},
        409: {"description": "Invoice ini sudah punya mapping (relasi 1:1)."}, 422: {"description": "Payload tidak valid."},
    },
)
def buat_account_mapping(
    payload: SalesAccountMappingCreateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    row=_mapping_invoice(payload.invoice_id,current_user,True)
    if payload.client_id and payload.client_id not in (row.get("management_client_id"),row.get("client_id"),current_user.get("id")):raise HTTPException(422,"Mapping company must match invoice.")
    if dbc.get_sales_account_mapping_by_invoice(payload.invoice_id):
        return gagal(
            message="Invoice ini sudah punya account mapping (relasinya 1:1).",
            errors={"code": "DUPLICATE_MAPPING", "field": "invoice_id"},
            status_code=409,
        )
    dibuat = dbc.create_sales_account_mapping({**payload.model_dump(),"client_id":row["management_client_id"]}, created_by=current_user.get("id"))
    if dibuat is None:
        return gagal(message="Gagal membuat account mapping (kesalahan database).", status_code=500)
    return sukses(data=dibuat, message="Account mapping berhasil dibuat.", status_code=201)


@router.get(
    "/account-mappings",
    summary="Daftar pemetaan akun",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}},
)
def daftar_account_mapping(
    client_id: Optional[str] = Query(None),
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    if client_id and client_id!=_current_user.get("id"):company_access(_current_user,client_id)
    data = dbc.list_sales_account_mappings(client_id=client_id, termasuk_nonaktif=termasuk_nonaktif)
    return sukses(data=[m for m in data if (r:=dbc.get_sales_invoice_by_id(m["invoice_id"])) and dbc.user_has_client_access(_current_user.get("id"),r.get("management_client_id"),_current_user.get("role"))], message="OK")


@router.post(
    "/invoices/{invoice_id}/account-mapping/default",
    summary="Buat mapping akun invoice dari akun default klien (COA klien) kalau belum ada (khusus Supervisor ke atas)",
    responses={
        200: {"description": "Mapping yang ada / baru dibuat."},
        401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."},
        404: {"description": "Invoice tidak ada, atau klien belum punya akun default Sales."},
    },
)
def buat_mapping_default(
    invoice_id: str,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    _mapping_invoice(invoice_id,current_user)
    existing=dbc.get_sales_account_mapping_by_invoice(invoice_id)
    if existing:return sukses(data=existing,message="OK")
    _mapping_invoice(invoice_id,current_user,True)
    data = dbc.pastikan_mapping_sales(invoice_id, dibuat_oleh=current_user.get("id"))
    if data is None:
        return gagal(
            message="No default sales accounts are configured for this client.",
            errors={"code": "NO_DEFAULT_ACCOUNTS"},
            status_code=404,
        )
    return sukses(data=data, message="OK")


@router.get(
    "/account-mappings/{mapping_id}",
    summary="Detail 1 pemetaan akun",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Tidak ditemukan."}},
)
def detail_account_mapping(
    mapping_id: str,
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    data = dbc.get_sales_account_mapping_by_id(mapping_id, termasuk_nonaktif=termasuk_nonaktif)
    _mapping_access(data,_current_user)
    if data is None:
        return gagal(message="Account mapping tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=data, message="OK")


@router.get(
    "/invoices/{invoice_id}/account-mapping",
    summary="Pemetaan akun milik 1 invoice (relasi 1:1)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Invoice ini belum punya mapping."}},
)
def account_mapping_by_invoice(
    invoice_id: str,
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    _mapping_invoice(invoice_id,_current_user)
    data = dbc.get_sales_account_mapping_by_invoice(invoice_id, termasuk_nonaktif=termasuk_nonaktif)
    if data is None:
        return gagal(message="Invoice ini belum punya account mapping.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=data, message="OK")


@router.put(
    "/account-mappings/{mapping_id}",
    summary="Update pemetaan akun (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def update_account_mapping(
    mapping_id: str,
    payload: SalesAccountMappingUpdateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    m=dbc.get_sales_account_mapping_by_id(mapping_id)
    _mapping_access(m,current_user,True)
    data=payload.model_dump(exclude_unset=True)
    for key in ("invoice_id","client_id"):
        if key in data and data[key]!=m.get(key):raise HTTPException(422,"Mapping ownership cannot be changed.")
        data.pop(key,None)
    diupdate = dbc.update_sales_account_mapping(mapping_id, data, updated_by=current_user.get("id"))
    if diupdate is None:
        return gagal(message="Account mapping tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=diupdate, message="Account mapping berhasil diupdate.")


@router.delete(
    "/account-mappings/{mapping_id}",
    summary="Nonaktifkan (soft-delete) pemetaan akun (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def hapus_account_mapping(
    mapping_id: str,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    _mapping_access(dbc.get_sales_account_mapping_by_id(mapping_id),current_user,True)
    berhasil = dbc.soft_delete_sales_account_mapping(mapping_id, deleted_by=current_user.get("id"))
    if not berhasil:
        return gagal(message="Account mapping tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(message="Account mapping berhasil dinonaktifkan.")


# ============================================================
# ENDPOINTS -- 5) Exceptions
# ============================================================

@router.post(
    "/exceptions",
    summary="Buat antrean review Exceptions (khusus Supervisor ke atas)",
    responses={201: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 422: {"description": "Payload tidak valid."}},
)
def buat_exception(
    payload: SalesExceptionCreateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    dibuat = dbc.create_sales_exception(payload.model_dump(), created_by=current_user.get("id"))
    if dibuat is None:
        return gagal(message="Gagal membuat exception (kesalahan database).", status_code=500)
    return sukses(data=dibuat, message="Exception berhasil dibuat.", status_code=201)


@router.get(
    "/exceptions",
    summary="Daftar antrean review (tab Exceptions)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}},
)
def daftar_exception(
    client_id: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status", description="Open/In Review/Resolved"),
    termasuk_nonaktif: bool = Query(False),
    management_client_id: Optional[str] = Query(None, description="Company (management_clients.id)."),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    data = dbc.list_sales_exceptions(client_id=client_id, status=status_filter, termasuk_nonaktif=termasuk_nonaktif,
                                     management_client_id=management_client_id)
    return sukses(data=data, message="OK")


@router.get(
    "/exceptions/{exception_id}",
    summary="Detail 1 exception",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Tidak ditemukan."}},
)
def detail_exception(
    exception_id: str,
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    data = dbc.get_sales_exception_by_id(exception_id, termasuk_nonaktif=termasuk_nonaktif)
    if data is None:
        return gagal(message="Exception tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=data, message="OK")


@router.put(
    "/exceptions/{exception_id}",
    summary="Update / resolve exception (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def update_exception(
    exception_id: str,
    payload: SalesExceptionUpdateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    diupdate = dbc.update_sales_exception(exception_id, payload.model_dump(exclude_unset=True), updated_by=current_user.get("id"))
    if diupdate is None:
        return gagal(message="Exception tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=diupdate, message="Exception berhasil diupdate.")


@router.delete(
    "/exceptions/{exception_id}",
    summary="Nonaktifkan (soft-delete) exception (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def hapus_exception(
    exception_id: str,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    berhasil = dbc.soft_delete_sales_exception(exception_id, deleted_by=current_user.get("id"))
    if not berhasil:
        return gagal(message="Exception tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(message="Exception berhasil dinonaktifkan.")


# ============================================================
# ENDPOINTS -- 6) Activity Log (append-only, tab Posted)
# ============================================================

@router.post(
    "/activity-log",
    summary="Catat jejak aktivitas Sales (khusus Supervisor ke atas)",
    responses={201: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 422: {"description": "Payload tidak valid."}},
)
def buat_activity_log(
    payload: SalesActivityLogCreateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    """Append-only -- TIDAK ada endpoint update/delete untuk activity log
    (jejak aktivitas tidak boleh diubah/dihapus setelah tercatat)."""
    dibuat = dbc.create_sales_activity_log(payload.model_dump(), created_by=current_user.get("id"))
    if dibuat is None:
        return gagal(message="Gagal mencatat activity log (kesalahan database).", status_code=500)
    return sukses(data=dibuat, message="Activity log berhasil dicatat.", status_code=201)


@router.get(
    "/activity-log",
    summary="Daftar jejak aktivitas Sales",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}},
)
def daftar_activity_log(
    client_id: Optional[str] = Query(None),
    invoice_id: Optional[str] = Query(None),
    management_client_id: Optional[str] = Query(None, description="Company (management_clients.id)."),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    data = dbc.list_sales_activity_logs(client_id=client_id, invoice_id=invoice_id, management_client_id=management_client_id)
    return sukses(data=data, message="OK")


@router.get(
    "/activity-log/{log_id}",
    summary="Detail 1 jejak aktivitas",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Tidak ditemukan."}},
)
def detail_activity_log(
    log_id: str,
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    data = dbc.get_sales_activity_log_by_id(log_id)
    if data is None:
        return gagal(message="Activity log tidak ditemukan.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=data, message="OK")