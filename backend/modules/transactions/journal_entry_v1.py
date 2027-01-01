"""
modules/transactions/journal_entry_v1.py
==========================================
Fitur "Transactions > Journal Entry" versi REST API standar:
/api/v1/transactions/journal-entries/...

Mengikuti standar YANG SAMA dengan modules/transactions/sales_v1.py (yang
sendirinya mengikuti modules/auth/v1.py & modules/management/clients_v1.py
-- lihat file-file itu untuk alasan detailnya):

    - Routing versi: /api/[version]/[group]/[fitur].
    - Response SELALU pakai amplop standar {status, message, data, errors}
      -- modules/api_response.py.
    - Autentikasi (WAJIB header "Authorization: Bearer <token>" yang
      valid, ATAU cookie httpOnly "gouf_session") ditegakkan di MIDDLEWARE
      `jwt_v1_middleware` (modules/auth/v1.py), yang sudah menjaga SELURUH
      grup /api/v1/** -- paket ini tidak perlu middleware sendiri.
    - Endpoint yang mengubah data (create/update/delete) dibatasi
      `Depends(_require_level_v1(3))` -- Supervisor ke atas -- SAMA
      seperti mayoritas endpoint mutasi data akuntansi lain di main.py.
      Endpoint baca (list/detail) cukup token valid (any authenticated
      user).

Data disimpan di 4 tabel `financial_transaction_journal_entry_*` (DDL:
root/ddl-table bagian "FITUR TRANSACTIONS > JOURNAL ENTRY", ORM:
db_client.py::JournalEntrySourceRecord/JournalEntryDraft/
JournalEntryDraftLine/JournalEntryActivityLog). client_id di SELURUH
tabel reference ke management_users(id_user) (akun client_lv_1..9, lihat
RBAC.md), BUKAN management_clients ataupun clients(id) lama. Soft-delete
lewat kolom deleted_at/deleted_by, kecuali
financial_transaction_journal_entry_activity_log yang append-only (tidak
ada update/soft-delete -- jejak aktivitas tidak boleh diubah).

Draft (financial_transaction_journal_entry_drafts) adalah tahap SEBELUM
diposting -- begitu benar-benar diposting ke jurnal resmi (Accounting
Core V2), `journal_entry_id` diisi sebagai pointer ke journal_entries(id)
(pola sama seperti financial_transaction_sales_invoices.journal_entry_id).
Modul ini TIDAK menyediakan endpoint "post ke Accounting Core" -- itu
tetap lewat POST /api/client/{id}/journal-entries (modules/
accounting_core.py) yang sudah ada; endpoint di sini murni CRUD tabel
staging/draft, sama persis cakupannya dengan sales_v1.py untuk tabel
Sales.

Tab "Exceptions" SENGAJA TIDAK punya endpoint/tabel tersendiri -- lihat
catatan di root/ddl-table & src/app/transactions/journal-entry/
exceptions/page.tsx ("Real, derivable exception detection -- no
fabricated severity/assignee fields"). Exception di-derive lewat query
GET /drafts?status=exception (atau status=rejected) di frontend, bukan
resource API terpisah.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, HTTPException
from pydantic import BaseModel, Field

import db_client as dbc
from .final_access import require_company, source_access, sales_row_access, source_operation, legacy_record_access
from ..auth.v1 import get_current_user_v1
from ..management.clients_v1 import _require_level_v1  # satu definisi bersama (sebelumnya disalin di file ini)
from ..api_response import gagal, sukses, sukses_daftar
from ..logging_config import get_module_logger

from . import je_controls as ctl

logger = get_module_logger("transactions_journal_entry_v1")

router = APIRouter(prefix="/api/v1/transactions/journal-entries", tags=["transactions-journal-entry-v1"])


# ============================================================
# SKEMA REQUEST -- 1) Source Records
# ============================================================

class JeSourceRecordCreateRequest(BaseModel):
    client_id: Optional[str] = None
    source_code: str = Field(..., min_length=1, max_length=100)
    source_type: str = Field(..., max_length=20)
    source_date: Optional[date] = None
    description: Optional[str] = None
    amount: float = 0
    currency: str = Field("USD", max_length=10)
    related_account_code: Optional[str] = Field(None, max_length=50)
    related_account_name: Optional[str] = Field(None, max_length=200)
    party_name: Optional[str] = Field(None, max_length=255)
    mapping_status: str = Field("Imported", max_length=20)
    sync_status: str = Field("Manual", max_length=20)


class JeSourceRecordUpdateRequest(BaseModel):
    """Semua field opsional -- update bersifat partial."""
    client_id: Optional[str] = None
    source_code: Optional[str] = Field(None, min_length=1, max_length=100)
    source_type: Optional[str] = Field(None, max_length=20)
    source_date: Optional[date] = None
    description: Optional[str] = None
    amount: Optional[float] = None
    currency: Optional[str] = Field(None, max_length=10)
    related_account_code: Optional[str] = Field(None, max_length=50)
    related_account_name: Optional[str] = Field(None, max_length=200)
    party_name: Optional[str] = Field(None, max_length=255)
    mapping_status: Optional[str] = Field(None, max_length=20)
    sync_status: Optional[str] = Field(None, max_length=20)


# ============================================================
# SKEMA REQUEST -- 2) Drafts (header Journal Entry)
# ============================================================

class JeDraftCreateRequest(BaseModel):
    client_id: Optional[str] = None
    management_client_id: Optional[str] = None  # [BARU] id management_clients pemilik transaksi (filter Financial Statements)
    je_number: str = Field(..., min_length=1, max_length=100)
    entry_date: date
    posting_date: Optional[date] = None
    period_label: str = Field(..., max_length=50)
    description: Optional[str] = None
    source_type: str = Field("Manual", max_length=20)
    is_adjustment: bool = Field(False, description="Jurnal penyesuaian (adjusting entry) -- tampil di Reports > Adjustment.")
    auto_reverse: bool = False
    adjustment_category: Optional[str] = Field(None, max_length=30, description="Kategori adjustment (Accrual / Depreciation / Prepaid / Deferred / Reclass / Tax / Other).")
    reversal_of: Optional[str] = Field(None, max_length=100, description="Nomor JE asal kalau ini jurnal pembalik (reversal).")
    source_reference: Optional[str] = Field(None, max_length=100)
    source_record_id: Optional[str] = None
    total_debit: float = 0
    total_credit: float = 0
    currency: str = Field("USD", max_length=10)
    status: str = Field("draft", max_length=20, description="draft/pending/approved/posted/rejected/exception")
    created_by_name: Optional[str] = Field(None, max_length=255)
    reviewed_by_name: Optional[str] = Field(None, max_length=255)
    approved_by_name: Optional[str] = Field(None, max_length=255)
    notes: Optional[str] = None
    journal_entry_id: Optional[UUID] = None
    posted_at: Optional[datetime] = None
    posted_by: Optional[str] = None


class JeDraftUpdateRequest(BaseModel):
    client_id: Optional[str] = None
    management_client_id: Optional[str] = None  # [BARU] id management_clients pemilik transaksi (filter Financial Statements)
    je_number: Optional[str] = Field(None, min_length=1, max_length=100)
    entry_date: Optional[date] = None
    posting_date: Optional[date] = None
    period_label: Optional[str] = Field(None, max_length=50)
    description: Optional[str] = None
    source_type: Optional[str] = Field(None, max_length=20)
    source_reference: Optional[str] = Field(None, max_length=100)
    source_record_id: Optional[str] = None
    total_debit: Optional[float] = None
    total_credit: Optional[float] = None
    currency: Optional[str] = Field(None, max_length=10)
    status: Optional[str] = Field(None, max_length=20)
    created_by_name: Optional[str] = Field(None, max_length=255)
    reviewed_by_name: Optional[str] = Field(None, max_length=255)
    approved_by_name: Optional[str] = Field(None, max_length=255)
    notes: Optional[str] = None
    journal_entry_id: Optional[UUID] = None
    posted_at: Optional[datetime] = None
    posted_by: Optional[str] = None
    is_adjustment: Optional[bool] = Field(None, description="Tandai / lepas tanda jurnal penyesuaian (adjusting entry). Hanya klasifikasi: tidak mengubah angka jurnal.")
    adjustment_category: Optional[str] = Field(None, max_length=30, description="Kategori adjustment (Accrual / Depreciation / Prepaid / Deferred / Reclass / Tax / Other). Kosong = tanpa kategori.")


# ============================================================
# SKEMA REQUEST -- 2b) Draft + Lines sekaligus (atomik, "New Journal Entry")
# ============================================================

class JeDraftLineInput(BaseModel):
    """Baris debit/kredit di dalam payload buat-draft-sekaligus -- TANPA
    draft_id/client_id (otomatis diisi dari header oleh backend, bukan
    dikirim client)."""
    line_no: Optional[int] = None  # NULL -> diisi otomatis sesuai urutan array (1-based)
    account_code: str = Field(..., max_length=50)
    account_name: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = None
    debit: float = 0
    credit: float = 0
    party: Optional[str] = Field(None, max_length=200)  # vendor / customer, untuk rincian AR / AP
    cost_center: Optional[str] = Field(None, max_length=100)
    branch: Optional[str] = Field(None, max_length=150)
    department: Optional[str] = Field(None, max_length=150)
    project: Optional[str] = Field(None, max_length=150)


class JeDraftWithLinesCreateRequest(BaseModel):
    client_id: Optional[str] = None
    management_client_id: Optional[str] = None  # [BARU] id management_clients pemilik transaksi (filter Financial Statements)
    je_number: str = Field(..., min_length=1, max_length=100)
    entry_date: date
    posting_date: Optional[date] = None
    period_label: str = Field(..., max_length=50)
    description: Optional[str] = None
    source_type: str = Field("Manual", max_length=20)
    is_adjustment: bool = Field(False, description="Jurnal penyesuaian (adjusting entry) -- tampil di Reports > Adjustment.")
    auto_reverse: bool = False
    adjustment_category: Optional[str] = Field(None, max_length=30, description="Kategori adjustment (Accrual / Depreciation / Prepaid / Deferred / Reclass / Tax / Other).")
    reversal_of: Optional[str] = Field(None, max_length=100, description="Nomor JE asal kalau ini jurnal pembalik (reversal).")
    source_reference: Optional[str] = Field(None, max_length=100)
    source_record_id: Optional[str] = None
    currency: str = Field("USD", max_length=10)
    status: str = Field("draft", max_length=20, description="draft/pending/approved/posted/rejected/exception")
    created_by_name: Optional[str] = Field(None, max_length=255)
    notes: Optional[str] = None
    lines: List[JeDraftLineInput] = Field(..., min_length=2, description="Minimal 2 baris (debit & kredit).")


# ============================================================
# SKEMA REQUEST -- 2c) Aksi status massal + edit penuh (halaman Other)
# ============================================================

class JeDraftStatusActionRequest(BaseModel):
    """Approve / Post / Reject / Reopen / Hapus banyak draft sekaligus."""
    draft_ids: List[UUID] = Field(..., min_length=1, max_length=5000)
    warnings_acknowledged: bool = False
    batch_ids: List[UUID] = Field(default_factory=list, max_length=200000, description="Khusus /post -- semua jurnal yang diposting bersama saat dikirim bertahap.")
    posting_date: Optional[date] = Field(None, description="Khusus /post -- default = entry_date tiap jurnal.")
    reason: Optional[str] = Field(None, max_length=1000, description="Khusus /reject -- disimpan ke notes.")


class JeDraftFullUpdateRequest(BaseModel):
    """Edit header + (opsional) ganti seluruh baris, hanya untuk draft yang belum diposting."""
    je_number: Optional[str] = Field(None, min_length=1, max_length=100)
    entry_date: Optional[date] = None
    posting_date: Optional[date] = None
    period_label: Optional[str] = Field(None, max_length=50)
    description: Optional[str] = None
    source_reference: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = None
    is_adjustment: bool = Field(False, description="Tandai/lepas tanda jurnal penyesuaian (hanya terkirim kalau diisi).")
    auto_reverse: Optional[bool] = None
    adjustment_category: Optional[str] = Field(None, max_length=30, description="Kategori adjustment (Accrual / Depreciation / Prepaid / Deferred / Reclass / Tax / Other).")
    lines: Optional[List[JeDraftLineInput]] = Field(None, min_length=2)


# ============================================================
# SKEMA REQUEST -- 3) Draft Lines
# ============================================================

class JeDraftLineCreateRequest(BaseModel):
    draft_id: str
    client_id: Optional[str] = None
    line_no: int
    account_code: str = Field(..., max_length=50)
    account_name: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = None
    debit: float = 0
    credit: float = 0
    party: Optional[str] = Field(None, max_length=200)  # vendor / customer, untuk rincian AR / AP
    cost_center: Optional[str] = Field(None, max_length=100)
    branch: Optional[str] = Field(None, max_length=150)
    department: Optional[str] = Field(None, max_length=150)
    project: Optional[str] = Field(None, max_length=150)


class JeDraftLineUpdateRequest(BaseModel):
    client_id: Optional[str] = None
    line_no: Optional[int] = None
    account_code: Optional[str] = Field(None, max_length=50)
    account_name: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = None
    debit: Optional[float] = None
    credit: Optional[float] = None
    party: Optional[str] = Field(None, max_length=200)  # vendor / customer, untuk rincian AR / AP
    cost_center: Optional[str] = Field(None, max_length=100)
    branch: Optional[str] = Field(None, max_length=150)
    department: Optional[str] = Field(None, max_length=150)
    project: Optional[str] = Field(None, max_length=150)


# ============================================================
# SKEMA REQUEST -- 4) Activity Log (append-only)
# ============================================================

class JeActivityLogCreateRequest(BaseModel):
    client_id: Optional[str] = None
    draft_id: Optional[str] = None
    je_number: Optional[str] = Field(None, max_length=100)
    event_type: str = Field(..., max_length=50)
    description: str
    status_snapshot: Optional[str] = Field(None, max_length=20)
    performed_by: str = Field(..., max_length=255)


# ============================================================
# ENDPOINTS -- 1) Source Records (tab Source Data)
# ============================================================

@router.post(
    "/source-records",
    summary="Registrasi transaksi sumber tab Source Data (khusus Supervisor ke atas)",
    responses={
        201: {"description": "Source record created successfully."},
        401: {"description": "Token tidak dikirim / tidak valid."},
        403: {"description": "Akun tidak memenuhi level minimal (Tahap 3 / Supervisor)."},
        409: {"description": "source_code sudah dipakai untuk client_id ini."},
        422: {"description": "Payload tidak valid."},
    },
)
def buat_source_record(
    payload: JeSourceRecordCreateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    legacy_record_access(current_user,payload.client_id,3)
    if dbc.get_je_source_record_by_client_and_code(payload.client_id, payload.source_code):
        return gagal(
            message="This source_code is already used for this client_id.",
            errors={"code": "DUPLICATE_SOURCE_CODE", "field": "source_code"},
            status_code=409,
        )
    dibuat = dbc.create_je_source_record(payload.model_dump(), created_by=current_user.get("id"))
    if dibuat is None:
        return gagal(message="Failed to create source record (database error).", status_code=500)
    return sukses(data=dibuat, message="Source record created successfully.", status_code=201)


@router.get(
    "/source-records",
    summary="Daftar transaksi sumber (tab Source Data)",
    responses={200: {"description": "OK."}, 401: {"description": "Token tidak dikirim / tidak valid."}},
)
def daftar_source_record(
    client_id: Optional[str] = Query(None, description="Filter berdasarkan client_id (management_users.id)."),
    source_type: Optional[str] = Query(None, description="Sales/Purchase/Payroll/Bank/Cash/Expense/Inventory/Fixed Assets/Tax/Manual"),
    mapping_status: Optional[str] = Query(None, description="Mapped/Pending Mapping/Validation Error/Imported"),
    termasuk_nonaktif: bool = Query(False, description="Sertakan yang sudah di-soft-delete."),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    legacy_record_access(_current_user,client_id,1)
    data = dbc.list_je_source_records(
        client_id=client_id, source_type=source_type, mapping_status=mapping_status, termasuk_nonaktif=termasuk_nonaktif,
    )
    return sukses(data=data, message="OK")


@router.get(
    "/source-records/{source_record_id}",
    summary="Detail 1 transaksi sumber",
    responses={200: {"description": "OK."}, 401: {"description": "Token tidak dikirim / tidak valid."}, 404: {"description": "Tidak ditemukan."}},
)
def detail_source_record(
    source_record_id: str,
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    source_access(_current_user,dbc.JournalEntrySourceRecord,source_record_id,1,owner="client_id",include_deleted=termasuk_nonaktif)
    data = dbc.get_je_source_record_by_id(source_record_id, termasuk_nonaktif=termasuk_nonaktif)
    if data is None:
        return gagal(message="Source record not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=data, message="OK")


@router.put(
    "/source-records/{source_record_id}",
    summary="Update transaksi sumber (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Token tidak dikirim / tidak valid."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def update_source_record(
    source_record_id: str,
    payload: JeSourceRecordUpdateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    source_access(current_user,dbc.JournalEntrySourceRecord,source_record_id,3,owner="client_id")
    if "client_id" in payload.model_fields_set: raise HTTPException(422,"Cannot change source company.")
    diupdate = dbc.update_je_source_record(source_record_id, payload.model_dump(exclude_unset=True), updated_by=current_user.get("id"))
    if diupdate is None:
        return gagal(message="Source record not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=diupdate, message="Source record updated successfully.")


@router.delete(
    "/source-records/{source_record_id}",
    summary="Nonaktifkan (soft-delete) transaksi sumber (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Token tidak dikirim / tidak valid."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def hapus_source_record(
    source_record_id: str,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    source_access(current_user,dbc.JournalEntrySourceRecord,source_record_id,3,owner="client_id")
    berhasil = dbc.soft_delete_je_source_record(source_record_id, deleted_by=current_user.get("id"))
    if not berhasil:
        return gagal(message="Source record not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(message="Source record deactivated successfully.")


# ============================================================
# ENDPOINTS -- 1b) Source Files & Source Rows (file hasil upload di tab Source Data)
# Diisi oleh POST /import/upload (journal_entry_import_v1.py); journal entry baru
# dibuat HANYA lewat promote-to-journals ("Create Journal").
# ============================================================

class JeSourceFileUpdateRequest(BaseModel):
    file_name: Optional[str] = Field(None, max_length=255)
    period_label: Optional[str] = Field(None, max_length=50)
    status_ekstraksi: Optional[str] = Field(None, max_length=20)
    status_mapping: Optional[str] = Field(None, max_length=20)
    confidence_score: Optional[float] = None
    mapping_rules: Optional[Dict[str, Any]] = None


@router.get(
    "/source-files",
    summary="Daftar file hasil upload (tab Source Data)",
    responses={200: {"description": "OK."}, 401: {"description": "Token tidak dikirim / tidak valid."}},
)
def daftar_source_file(
    management_client_id: Optional[str] = Query(None, description="Filter company (management_clients.id)."),
    termasuk_nonaktif: bool = Query(False, description="Sertakan yang sudah di-soft-delete."),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    require_company(_current_user,management_client_id,1)
    data = dbc.list_je_source_files(management_client_id=management_client_id, termasuk_nonaktif=termasuk_nonaktif)
    # rows_pending = baris yang masih bisa dijadikan draft JE; frontend menyembunyikan Create All Journals kalau semuanya 0.
    pending = dbc.hitung_je_baris_siap_jurnal([str(r["id"]) for r in data])
    for r in data:
        r["rows_pending"] = pending.get(str(r["id"]), 0)
        if (r.get("mapping_rules") or {}).get("companion"):   # besar dan punya endpoint sendiri (je_companion_v1)
            r["mapping_rules"] = {k: v for k, v in r["mapping_rules"].items() if k != "companion"}
    return sukses(data=data, message="OK")


@router.get(
    "/source-files/{source_file_id}",
    summary="Detail 1 file hasil upload",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Tidak ditemukan."}},
)
def detail_source_file(
    source_file_id: str,
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    source_access(_current_user,dbc.JournalEntrySourceFile,source_file_id,1,include_deleted=termasuk_nonaktif)
    data = dbc.get_je_source_file_by_id(source_file_id, termasuk_nonaktif=termasuk_nonaktif)
    if data is None:
        return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=data, message="OK")


@router.put(
    "/source-files/{source_file_id}",
    summary="Update file hasil upload (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def update_source_file(
    source_file_id: str,
    payload: JeSourceFileUpdateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    with source_operation(source_file_id):
        source_access(current_user,dbc.JournalEntrySourceFile,source_file_id,3)
        diupdate = dbc.update_je_source_file(source_file_id, payload.model_dump(exclude_unset=True), updated_by=current_user.get("id"))
        if diupdate is None:
            return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        return sukses(data=diupdate, message="Source file updated successfully.")


@router.delete(
    "/source-files/{source_file_id}",
    summary="Hapus TOTAL file hasil upload beserta baris, draft jurnal (semua status, termasuk Posted), dan datanya di database (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}, 409: {"description": "Jurnal dipakai modul lain."}},
)
def hapus_source_file(
    source_file_id: str,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    # [DIUBAH] Hapus TOTAL: source file + baris + semua draft jurnal turunannya (juga yang sudah Posted) di semua tab Journal Entry.
    source_access(current_user,dbc.JournalEntrySourceFile,source_file_id,4)
    hasil = dbc.hapus_total_je_source_file(source_file_id, deleted_by=current_user.get("id"))
    if not hasil.get("ok"):
        if hasil.get("kode") == "SOURCE_ALREADY_PROMOTED":
            return gagal(message="This file has generated transactions. Keep the source and use the native correction/reversal workflow; no records were deleted.", errors={"code":"SOURCE_ALREADY_PROMOTED"}, status_code=409)
        if hasil.get("kode") == "SOURCE_ASSET_LINKED":
            return gagal(message="Resolve existing asset links in Match Assets before deleting the unpromoted file.", errors={"code":"SOURCE_ASSET_LINKED"}, status_code=409)
        if hasil.get("kode") == "NOT_FOUND":
            return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        if hasil.get("kode") == "DIPAKAI_MODUL_LAIN":
            return gagal(
                message=(f"{hasil['jumlah']} referensi jurnal dari file ini dipakai modul lain "
                         "(opening balance, fiscal closing, atau valas). Batalkan dulu di modul tersebut, lalu hapus file ini lagi."),
                errors={"code": "DIPAKAI_MODUL_LAIN"}, status_code=409)
        return gagal(message="Failed to delete source file (database error).", errors={"code": "DB_ERROR"}, status_code=500)
    return sukses(
        data=hasil,
        message=f"Source file permanently deleted along with {hasil['draft_dihapus']} journal entries and {hasil['baris_dihapus']} data rows.",
    )


@router.get(
    "/source-rows",
    summary="Daftar baris staging (1 baris = 1 journal entry/voucher) milik 1 file",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}},
)
def daftar_source_row(
    source_file_id: str = Query(..., description="ID file sumber (wajib)."),
    dengan_payload: bool = Query(False, description="Sertakan JSON baris debit/kredit (berat)."),
    termasuk_nonaktif: bool = Query(False),
    compact: bool = Query(False, description="Kolom kosong tidak dikirim (file besar)."),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    source_access(_current_user,dbc.JournalEntrySourceFile,source_file_id,1,include_deleted=termasuk_nonaktif)
    data = dbc.list_je_source_rows(source_file_id=source_file_id, termasuk_nonaktif=termasuk_nonaktif, dengan_payload=dengan_payload)
    if compact:
        return sukses_daftar(data)
    return sukses(data=data, message="OK")


@router.post(
    "/source-files/{source_file_id}/promote-to-journals",
    summary='"Create Journal": naikkan baris valid file jadi draft Journal Entry (khusus Supervisor ke atas)',
    responses={
        200: {"description": "Selesai diproses -- lihat ringkasan created/skipped."},
        401: {"description": "Unauthorized."},
        403: {"description": "Forbidden."},
        404: {"description": "Source file tidak ditemukan."},
    },
)
def promote_source_file_to_journals(
    source_file_id: str,
    limit: Optional[int] = Query(None, ge=1, le=5000, description="Maksimal jurnal baru per panggilan; ulangi selama `remaining` > 0. Kosong = semuanya."),
    lanjutan: bool = Query(False, description="True pada panggilan kedua dan seterusnya: akun seluruh file sudah dicek di panggilan pertama."),
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    with source_operation(source_file_id):
        source_access(current_user,dbc.JournalEntrySourceFile,source_file_id,3)
        if dbc.get_je_source_file_by_id(source_file_id) is None:
            return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        try:
            hasil = dbc.promote_je_rows_to_drafts(
                source_file_id,
                client_id=current_user.get("id"),
                created_by_name=current_user.get("nama") or current_user.get("username"),
                limit=limit,
                cek_ulang=not lanjutan,
            )
        except Exception as e:
            print(f"Error promote_source_file_to_journals: {e}")
            return gagal(
                message="Create Journal was stopped because the account or fixed asset check failed (database error). Please try again.",
                errors={"code": "DB_ERROR"}, status_code=500)
        return sukses(
            data=hasil,
            message=(
                f"{hasil['journals_created']} journal entries created from {hasil['total_rows']} rows "
                f"({hasil['skipped_invalid']} invalid, {hasil['skipped_already_promoted']} already created, "
                f"{hasil['skipped_number_conflict']} number conflicts)."
                + (f" {hasil['skipped_asset_unmatched']} journal entries were not created because they still have fixed asset lines to match (Source Data > Match Assets)." if hasil.get("skipped_asset_unmatched") else "")
            ),
        )


class JeRowReviewRequest(BaseModel):
    row_ids: List[str] = Field(..., min_length=1, max_length=5000)
    action: Literal["include", "leave_out", "undo", "replace"]
    reason: Optional[str] = Field(None, max_length=200)


@router.get("/source-files/{source_file_id}/rows/{row_id}", summary="Satu baris staging beserta baris debit/kreditnya")
def detail_source_row(source_file_id: str, row_id: str, _current_user: Dict[str, Any] = Depends(get_current_user_v1)):
    source_access(_current_user,dbc.JournalEntrySourceFile,source_file_id,1)
    with dbc.SessionLocal() as s:
        R = dbc.JournalEntrySourceRow
        r = s.query(R).filter(R.source_file_id == source_file_id, R.id == row_id, R.deleted_at.is_(None)).first()
        if r is None:
            return gagal(message="Journal not found in this file.", errors={"code": "NOT_FOUND"}, status_code=404)
        p = r.payload or {}
        v = p.get("version_of")
        if v:   # jurnal yang sudah ada, untuk dibandingkan berdampingan
            D, L = dbc.JournalEntryDraft, dbc.JournalEntryDraftLine
            lama = s.query(R).filter(R.id == v["row_id"]).first() if v.get("row_id") else None
            did = (lama.draft_id if lama is not None else None) or v.get("draft_id")
            d = s.query(D).filter(D.id == did).first() if did else None
            isi = [{"account_code": l.account_code, "account_name": l.account_name, "description": l.description, "debit": float(l.debit or 0), "credit": float(l.credit or 0)}
                   for l in s.query(L).filter(L.draft_id == did, L.deleted_at.is_(None)).order_by(L.line_no).all()] if d is not None else ((lama.payload or {}).get("lines") if lama is not None else None) or []
            v = {"number": v.get("number"), "changes": v.get("changes"), "status": (d.status if d is not None else v.get("status")) or "",
                 "date": str((d.entry_date if d is not None else lama.tanggal if lama is not None else None) or "") or None,
                 "description": (d.description if d is not None else lama.description if lama is not None else None), "lines": isi}
        return sukses(data={"version_of": v, "id": str(r.id), "tanggal": r.tanggal, "description": r.description, "reference": p.get("reference"), "notes": p.get("notes"),
                            "is_adjustment": bool(p.get("is_adjustment")), "adjustment_category": p.get("adjustment_category"), "lines": p.get("lines") or []}, message="OK")


@router.post("/source-files/{source_file_id}/rows/review", summary="Putuskan jurnal yang perlu diperiksa: tetap dibuat atau dikeluarkan (Supervisor ke atas)")
def putuskan_source_rows(source_file_id: str, payload: JeRowReviewRequest, current_user: Dict[str, Any] = Depends(_require_level_v1(3))):
    with source_operation(source_file_id):
        source_access(current_user,dbc.JournalEntrySourceFile,source_file_id,3)
        hasil = dbc.je_putuskan_baris(source_file_id, payload.row_ids, payload.action, current_user.get("nama") or current_user.get("username") or "user",
                                      updated_by=current_user.get("id"), alasan=payload.reason)
        if hasil is None:
            return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        if hasil.get("refused"):
            return gagal(message=f"{', '.join(hasil['refused'][:5])} is already approved or posted, so it was not replaced. Correct it in the app, or leave this one out.", errors={"code": "ALREADY_POSTED"}, status_code=409)
        return sukses(data=hasil, message=f"{hasil['rows_changed']} journal entries updated.")


class JeCoaMappingItem(BaseModel):
    from_code: str = Field(..., min_length=1, max_length=100, description="Kode akun di file yang tidak dikenal.")
    to_acc_no: str = Field(..., min_length=1, max_length=50, description="acc_no akun COA tujuan (harus aktif).")


class JeCoaMapRequest(BaseModel):
    mappings: List[JeCoaMappingItem] = Field(default_factory=list, description="Kosong = hanya cek ulang ke COA terbaru.")
    remember: bool = Field(True, description="True = pemetaan yang diterima disimpan permanen (company) dan dipakai otomatis di file berikutnya.")


@router.get(
    "/source-files/{source_file_id}/coa-check",
    summary="Akun di file upload yang belum cocok dengan Chart of Accounts company (dihitung live terhadap COA sekarang)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Source file tidak ditemukan."}},
)
def cek_coa_source_file(
    source_file_id: str,
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    source_access(_current_user,dbc.JournalEntrySourceFile,source_file_id,1)
    data = dbc.je_coa_cek_file(source_file_id)
    if data is None:
        return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=data, message="OK")


@router.post(
    "/source-files/{source_file_id}/coa-map",
    summary="Petakan kode akun file ke akun COA lalu validasi ulang baris file (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Source file tidak ditemukan."}},
)
def petakan_coa_source_file(
    source_file_id: str,
    payload: JeCoaMapRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    with source_operation(source_file_id):
        source_access(current_user,dbc.JournalEntrySourceFile,source_file_id,3)
        hasil = dbc.je_coa_terapkan_pemetaan(
            source_file_id,
            [m.model_dump() for m in payload.mappings],
            updated_by=current_user.get("id"),
            remember=payload.remember,
        )
        if hasil is None:
            return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        sisa = len(hasil["remaining_unmatched"])
        return sukses(
            data=hasil,
            message=(
                f"{hasil['rows_remapped']} journal entries updated; {hasil['rows_valid']} of {hasil['rows_total']} are now valid."
                + (f" {hasil['saved_aliases']} mapping(s) saved for future files." if hasil.get("saved_aliases") else "")
                + (f" {sisa} account code(s) still need matching." if sisa else "")
            ),
        )


@router.get(
    "/source-files/{source_file_id}/coa-aliases",
    summary="Pemetaan kode akun -> COA yang tersimpan permanen untuk company file ini",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Source file tidak ditemukan."}},
)
def daftar_alias_coa_source_file(
    source_file_id: str,
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    source_access(_current_user,dbc.JournalEntrySourceFile,source_file_id,1)
    f = dbc.get_je_source_file_by_id(source_file_id)
    if f is None:
        return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=dbc.daftar_alias_coa(f.get("management_client_id")), message="OK")


@router.delete(
    "/source-files/{source_file_id}/coa-aliases/{alias_id}",
    summary="Hapus 1 pemetaan permanen (khusus Supervisor ke atas). File yang sudah dipetakan tidak berubah.",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def hapus_alias_coa_source_file(
    source_file_id: str,
    alias_id: str,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    with source_operation(source_file_id):
        source_access(current_user,dbc.JournalEntrySourceFile,source_file_id,3)
        f = dbc.get_je_source_file_by_id(source_file_id)
        if f is None:
            return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        if not dbc.hapus_alias_coa(f.get("management_client_id"), alias_id, deleted_by=current_user.get("id")):
            return gagal(message="Saved mapping not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        return sukses(data={"id": alias_id}, message="Saved mapping removed.")


class JeCoaRevertRequest(BaseModel):
    codes: List[str] = Field(..., min_length=1, max_length=500, description="Kode asli di file yang pemetaannya di-reset.")


@router.post(
    "/source-files/{source_file_id}/coa-revert",
    summary="Reset pemetaan akun pada file ini dan hapus pemetaan tersimpannya (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Source file tidak ditemukan."}},
)
def reset_coa_source_file(
    source_file_id: str,
    payload: JeCoaRevertRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    with source_operation(source_file_id):
        source_access(current_user,dbc.JournalEntrySourceFile,source_file_id,3)
        try:
            hasil = dbc.je_coa_batalkan_pemetaan(source_file_id, payload.codes, updated_by=current_user.get("id"))
        except Exception:
            return gagal(message="Failed to reset the mapping (database error).", errors={"code": "DB_ERROR"}, status_code=500)
        if hasil is None:
            return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        return sukses(data=hasil, message=f"{hasil['lines_restored']} line(s) restored to the code in the file.")


class JeAssetDecisionItem(BaseModel):
    row_id: str = Field(..., min_length=1, max_length=64, description="ID baris staging (journal_entry_source_rows).")
    line_index: int = Field(..., ge=0, description="Urutan baris debit/kredit di dalam jurnal (mulai 0).")
    action: Literal["link", "create", "skip"] = Field(..., description="link = hubungkan ke aset; create = buat aset draft baru; skip = bukan aset tetap.")
    asset_id: Optional[str] = Field(None, max_length=64, description="Wajib untuk action=link.")


class JeAssetLinkRequest(BaseModel):
    decisions: List[JeAssetDecisionItem] = Field(default_factory=list, min_length=1, max_length=500)


@router.get(
    "/source-files/{source_file_id}/asset-check",
    summary="Baris file upload yang menyentuh akun aset tetap dan belum dicocokkan ke kartu aset (dihitung live)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Source file tidak ditemukan."}},
)
def cek_aset_source_file(
    source_file_id: str,
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    source_access(_current_user,dbc.JournalEntrySourceFile,source_file_id,1)
    data = dbc.je_aset_cek_file(source_file_id)
    if data is None:
        return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=data, message="OK")


@router.post(
    "/source-files/{source_file_id}/asset-link",
    summary="Hubungkan baris file ke kartu aset tetap / buat aset draft baru / tandai bukan aset (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Source file tidak ditemukan."}},
)
def hubungkan_aset_source_file(
    source_file_id: str,
    payload: JeAssetLinkRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    with source_operation(source_file_id):
        source_access(current_user,dbc.JournalEntrySourceFile,source_file_id,3)
        for d in payload.decisions:
            if d.action == "link" and not d.asset_id:
                return gagal(message="asset_id is required when action is link.", errors={"code": "VALIDATION_ERROR"}, status_code=422)
        try:
            hasil = dbc.je_aset_terapkan(
                source_file_id,
                [d.model_dump() for d in payload.decisions],
                updated_by=current_user.get("id"),
                updated_by_name=current_user.get("nama") or current_user.get("username"),
            )
        except Exception:
            return gagal(message="Failed to save the asset matching (database error).", errors={"code": "DB_ERROR"}, status_code=500)
        if hasil is None:
            return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        return sukses(
            data=hasil,
            message=(
                f"{hasil['linked']} linked, {hasil['created']} new draft asset(s), {hasil['skipped']} marked as not a fixed asset."
                + (f" {hasil['disposed']} asset(s) marked as disposed." if hasil.get("disposed") else "")
                + (f" {hasil['depreciation_checked']} asset-month depreciation total(s) overlap with Fixed Assets depreciation -- see the notes." if hasil.get("depreciation_checked") else "")
                + (f" {hasil['remaining']} line(s) still need matching." if hasil["remaining"] else "")
            ),
        )


class JeAssetUndoItem(BaseModel):
    row_id: str = Field(..., min_length=1, max_length=64)
    line_index: int = Field(..., ge=0)


class JeAssetUndoRequest(BaseModel):
    items: List[JeAssetUndoItem] = Field(..., min_length=1, max_length=500)


@router.post(
    "/source-files/{source_file_id}/asset-unlink",
    summary="Batalkan keputusan pencocokan aset pada baris file (disposal: status aset dikembalikan) -- khusus Supervisor ke atas",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Source file tidak ditemukan."}},
)
def batalkan_aset_source_file(
    source_file_id: str,
    payload: JeAssetUndoRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    with source_operation(source_file_id):
        source_access(current_user,dbc.JournalEntrySourceFile,source_file_id,3)
        try:
            hasil = dbc.je_aset_batalkan(
                source_file_id,
                [i.model_dump() for i in payload.items],
                updated_by=current_user.get("id"),
            )
        except Exception:
            return gagal(message="Failed to undo the asset matching (database error).", errors={"code": "DB_ERROR"}, status_code=500)
        if hasil is None:
            return gagal(message="Source file not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        return sukses(
            data=hasil,
            message=(
                f"{hasil['undone']} line(s) reopened for matching."
                + (f" {len(hasil['assets_restored'])} asset(s) restored from disposed." if hasil["assets_restored"] else "")
                + (f" {len(hasil['rejected'])} line(s) could not be undone." if hasil["rejected"] else "")
            ),
        )


# ============================================================
# ENDPOINTS -- 2) Drafts (entitas inti: JE Transaction / Journal Preview /
# Exceptions (via query status) / Posted)
# ============================================================

@router.post(
    "/drafts",
    summary="Buat draft Journal Entry baru (khusus Supervisor ke atas)",
    responses={
        201: {"description": "Draft berhasil dibuat."},
        401: {"description": "Unauthorized."},
        403: {"description": "Forbidden."},
        409: {"description": "je_number sudah dipakai untuk client_id ini."},
        422: {"description": "Payload tidak valid."},
    },
)
def buat_draft(
    payload: JeDraftCreateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    require_company(current_user, payload.management_client_id,3)
    if payload.source_record_id and source_access(current_user,dbc.JournalEntrySourceRecord,payload.source_record_id,3,owner="client_id") != str(payload.management_client_id):
        raise HTTPException(422,"Source record company does not match the journal.")
    if payload.source_type.strip().lower() in ("opening balance","year-end closing","settlement"):
        raise HTTPException(422,"Use the dedicated opening balance or closing workflow.")
    if payload.status.lower() not in ("draft", "pending", "exception"):
        raise HTTPException(422, "Use the approval/posting workflow.")
    if payload.auto_reverse and (not payload.is_adjustment or payload.adjustment_category != "Accrual" or payload.reversal_of):
        raise HTTPException(422, "Auto-reversal is only available for accrual adjustments.")
    payload.client_id = current_user.get("id")
    payload.created_by_name = current_user.get("nama") or current_user.get("username")
    if dbc.get_je_draft_by_client_and_number(payload.client_id, payload.je_number, payload.management_client_id):
        return gagal(
            message="This JE number is already used for this client.",
            errors={"code": "DUPLICATE_JE_NUMBER", "field": "je_number"},
            status_code=409,
        )
    payload.approved_by_name = None
    payload.reviewed_by_name = None
    payload.posted_by = None
    payload.posted_at = None
    payload.journal_entry_id = None
    dibuat = dbc.create_je_draft(payload.model_dump(), created_by=current_user.get("id"))
    if dibuat is None:
        return gagal(message="Failed to create Journal Entry draft (database error).", status_code=500)
    return sukses(data=dibuat, message="Journal Entry draft created successfully.", status_code=201)


@router.post(
    "/drafts/full",
    summary="Buat draft Journal Entry + seluruh baris debit/kreditnya sekaligus, atomik (khusus Supervisor ke atas)",
    responses={
        201: {"description": "Draft + baris berhasil dibuat."},
        401: {"description": "Unauthorized."},
        403: {"description": "Forbidden."},
        409: {"description": "je_number sudah dipakai untuk client_id ini."},
        422: {"description": "Payload tidak valid, atau total debit != total credit (harus balance)."},
    },
)
def buat_draft_dengan_baris(
    payload: JeDraftWithLinesCreateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    """Dipakai tombol "New Journal Entry" (input manual multi-baris) di tab
    JE Transaction -- BEDA dari POST /drafts biasa (cuma bikin header
    kosong) karena endpoint ini membuat header + SEMUA baris + activity log
    "Created" dalam SATU transaksi database (lihat
    dbc.create_je_draft_with_lines), supaya tidak ada draft "yatim" tanpa
    baris kalau salah satu insert baris gagal di tengah jalan."""
    require_company(current_user, payload.management_client_id,3)
    if payload.source_record_id and source_access(current_user,dbc.JournalEntrySourceRecord,payload.source_record_id,3,owner="client_id") != str(payload.management_client_id):
        raise HTTPException(422,"Source record company does not match the journal.")
    if payload.source_type.strip().lower() in ("opening balance","year-end closing","settlement"):
        raise HTTPException(422,"Use the dedicated opening balance or closing workflow.")
    if payload.status.lower() not in ("draft", "pending", "exception"):
        raise HTTPException(422, "Use the approval/posting workflow.")
    if payload.auto_reverse and (not payload.is_adjustment or payload.adjustment_category != "Accrual" or payload.reversal_of):
        raise HTTPException(422, "Auto-reversal is only available for accrual adjustments.")
    payload.client_id = current_user.get("id")
    payload.created_by_name = current_user.get("nama") or current_user.get("username")
    if payload.je_number != "AUTO" and dbc.get_je_draft_by_client_and_number(payload.client_id, payload.je_number, payload.management_client_id):
        return gagal(
            message="This JE number is already used for this client.",
            errors={"code": "DUPLICATE_JE_NUMBER", "field": "je_number"},
            status_code=409,
        )

    from .workflow_policy import validate_je_lines
    error = validate_je_lines([l.model_dump() for l in payload.lines])
    if error:
        raise HTTPException(422,error)

    draft_data = payload.model_dump(exclude={"lines"})
    lines_data = [l.model_dump() for l in payload.lines]
    from . import duplicate_guard as ganda
    with ganda.kunci(payload.management_client_id):
        if not payload.reversal_of:  # jurnal pembalik memang menyalin jurnal asalnya
            with dbc.SessionLocal() as s:
                kelas = ganda.kelas_akun(s, str(payload.management_client_id))
            ganda.tolak_bila_ganda(payload.management_client_id, ganda.dok_jurnal(
                payload.je_number, payload.entry_date, payload.description, lines_data, kelas, payload.source_reference))
        dibuat = dbc.create_je_draft_with_lines(draft_data, lines_data, created_by=current_user.get("id"))
    if dibuat is None:
        return gagal(message="Failed to create Journal Entry draft (database error).", status_code=500)
    return sukses(data=dibuat, message="Journal Entry created successfully.", status_code=201)


@router.get(
    "/drafts",
    summary="Daftar draft Journal Entry (tab JE Transaction/Journal Preview/Exceptions/Posted)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}},
)
def daftar_draft(
    client_id: Optional[str] = Query(None),
    management_client_id: Optional[UUID] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status", description="draft/pending/approved/posted/rejected/exception"),
    termasuk_nonaktif: bool = Query(False),
    compact: bool = Query(False, description="Kolom kosong tidak dikirim (puluhan ribu jurnal)."),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    if management_client_id:
        ctl.company_access(_current_user, management_client_id)
        with dbc.SessionLocal() as session:
            q=session.query(dbc.JournalEntryDraft).filter_by(management_client_id=str(management_client_id))
            if not termasuk_nonaktif: q=q.filter(dbc.JournalEntryDraft.deleted_at.is_(None))
            if status_filter: q=q.filter(dbc.func.lower(dbc.JournalEntryDraft.status)==status_filter.lower())
            data=dbc._je_daftar_ringan(q.order_by(dbc.JournalEntryDraft.entry_date.desc()),dbc.JournalEntryDraft,dbc.CRUD_FIELDS_JE_DRAFT)
    else:
        data = dbc.list_je_drafts(client_id=_current_user.get("id"), status=status_filter, termasuk_nonaktif=termasuk_nonaktif)
        data = [d for d in data if d.get("management_client_id") and dbc.user_has_client_access(_current_user.get("id"),d["management_client_id"],_current_user.get("role"))]
    if compact:
        return sukses_daftar(data)
    return sukses(data=data, message="OK")


LEVEL_APPROVE_JE = 3
LEVEL_POST_JE = 4


def _jalankan_aksi_je(aksi: str, payload: JeDraftStatusActionRequest, current_user: Dict[str, Any]):
    with dbc.SessionLocal() as session:
        ctl.drafts_access(session, payload.draft_ids, current_user, minimum=LEVEL_POST_JE if aksi=="post" else LEVEL_APPROVE_JE)
    nama = current_user.get("nama") or current_user.get("username")
    try:
        hasil = dbc.ubah_status_je_drafts(
            [str(i) for i in payload.draft_ids], aksi, nama,
            oleh_id=current_user.get("id"), posting_date=payload.posting_date, alasan=payload.reason, warnings_acknowledged=payload.warnings_acknowledged,
            batch_ids=[str(i) for i in payload.batch_ids],
        )
    except Exception:  # noqa: BLE001 -- sudah di-log di db_client
        logger.exception("Gagal %s journal entry drafts", aksi)
        return gagal(message=f"Failed to {aksi} journals (database error).", status_code=500)
    kata = {"approve": "approved", "post": "posted", "reject": "rejected", "reopen": "reopened"}[aksi]
    pesan = f"{len(hasil['done'])} journal(s) {kata}."
    if hasil["skipped"]:
        pesan += f" {len(hasil['skipped'])} skipped."
    if len(payload.draft_ids) > 300:   # ribuan jurnal: layar hanya memerlukan id-nya
        hasil["done"] = [{k: d.get(k) for k in ("id", "je_number", "status")} for d in hasil["done"]]
    return sukses(data=hasil, message=pesan)


@router.get(
    "/drafts-with-lines",
    summary="Daftar draft Journal Entry lengkap dengan baris debit/kreditnya (halaman Other)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}},
)
def daftar_draft_dengan_baris(
    client_id: Optional[str] = Query(None),
    management_client_id: Optional[UUID] = Query(None),
    source_type: Optional[str] = Query(None, description="mis. 'Other'"),
    status_filter: Optional[str] = Query(None, alias="status"),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    if management_client_id:
        ctl.company_access(_current_user, management_client_id)
    rows = dbc.list_je_drafts_with_lines(client_id=None if management_client_id else _current_user.get("id"), source_type=source_type, status=status_filter, management_client_id=str(management_client_id) if management_client_id else None)
    boleh = {c for c in {r.get("management_client_id") for r in rows} if c and dbc.user_has_client_access(_current_user.get("id"), c, _current_user.get("role"))}
    return sukses(data=[r for r in rows if r.get("management_client_id") in boleh], message="OK")


@router.post(
    "/drafts/approve",
    summary="Approve banyak draft (draft/pending/exception -> approved, Supervisor ke atas)",
    responses={200: {"description": "OK -- lihat done/skipped."}, 403: {"description": "Forbidden."}},
)
def approve_drafts(payload: JeDraftStatusActionRequest, current_user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_APPROVE_JE))):
    return _jalankan_aksi_je("approve", payload, current_user)


@router.post(
    "/drafts/post",
    summary="Posting banyak draft (approved -> posted, Manager ke atas)",
    responses={200: {"description": "OK -- lihat done/skipped."}, 403: {"description": "Forbidden."}},
)
def post_drafts(payload: JeDraftStatusActionRequest, current_user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_POST_JE))):
    """Hanya jurnal 'approved' yang bisa diposting, dan hanya kalau >= 2 baris,
    akun lengkap, debit = kredit, serta semua akun ada di COA klien."""
    return _jalankan_aksi_je("post", payload, current_user)


@router.post(
    "/drafts/reject",
    summary="Tolak banyak draft (-> rejected, Supervisor ke atas)",
    responses={200: {"description": "OK -- lihat done/skipped."}, 403: {"description": "Forbidden."}},
)
def reject_drafts(payload: JeDraftStatusActionRequest, current_user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_APPROVE_JE))):
    return _jalankan_aksi_je("reject", payload, current_user)


@router.post(
    "/drafts/reopen",
    summary="Buka kembali draft yang ditolak (rejected -> draft, Supervisor ke atas)",
    responses={200: {"description": "OK -- lihat done/skipped."}, 403: {"description": "Forbidden."}},
)
def reopen_drafts(payload: JeDraftStatusActionRequest, current_user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_APPROVE_JE))):
    return _jalankan_aksi_je("reopen", payload, current_user)


@router.post(
    "/drafts/bulk-delete",
    summary="Hapus (soft-delete) banyak draft yang belum diposting (Supervisor ke atas)",
    responses={200: {"description": "OK -- lihat done/skipped."}, 403: {"description": "Forbidden."}},
)
def hapus_drafts(payload: JeDraftStatusActionRequest, current_user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_APPROVE_JE))):
    with dbc.SessionLocal() as session:
        for ident in payload.draft_ids: ctl.draft_access(session, ident, current_user,minimum=3)
    nama = current_user.get("nama") or current_user.get("username")
    try:
        hasil = dbc.hapus_je_drafts([str(i) for i in payload.draft_ids], nama, current_user.get("id"))
    except Exception:  # noqa: BLE001
        logger.exception("Gagal hapus journal entry drafts")
        return gagal(message="Failed to delete journals (database error).", status_code=500)
    pesan = f"{len(hasil['done'])} journal(s) deleted."
    if hasil["skipped"]:
        pesan += f" {len(hasil['skipped'])} skipped."
    return sukses(data=hasil, message=pesan)


@router.put(
    "/drafts/{draft_id}/full",
    summary="Edit header + baris draft yang belum diposting (Supervisor ke atas)",
    responses={
        200: {"description": "OK."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."},
        409: {"description": "Status tidak boleh diedit / je_number dobel."}, 422: {"description": "Baris tidak valid / tidak balance."},
    },
)
def update_draft_full(
    draft_id: str,
    payload: JeDraftFullUpdateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_APPROVE_JE)),
):
    with dbc.SessionLocal() as session:
        d=ctl.draft_access(session,draft_id,current_user,minimum=3)
        if payload.auto_reverse and (not payload.is_adjustment or payload.adjustment_category != "Accrual" or d.reversal_of):
            raise HTTPException(422,"Auto-reversal is only available for accrual adjustments.")
    lines_data = None
    if payload.lines is not None:
        from .workflow_policy import validate_je_lines
        lines_data = [l.model_dump() for l in payload.lines]
        error = validate_je_lines(lines_data)
        if error:
            raise HTTPException(422,error)
    draft_data = payload.model_dump(exclude={"lines"}, exclude_unset=True)
    nama = current_user.get("nama") or current_user.get("username")
    hasil = dbc.update_je_draft_with_lines(draft_id, draft_data, lines_data, oleh_nama=nama, updated_by=current_user.get("id"))
    if not hasil["ok"]:
        alasan = hasil["reason"]
        if alasan == "NOT_FOUND":
            return gagal(message="Journal Entry draft not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        if alasan == "DUPLICATE_JE_NUMBER":
            return gagal(message="This je_number is already used.", errors={"code": "DUPLICATE_JE_NUMBER", "field": "je_number"}, status_code=409)
        if alasan == "DB_ERROR":
            return gagal(message="Failed to update journal (database error).", status_code=500)
        return gagal(message=alasan, errors={"code": "INVALID_STATUS"}, status_code=409)
    return sukses(data=hasil["data"], message="Journal Entry updated successfully.")


@router.get(
    "/drafts/{draft_id}",
    summary="Detail 1 draft Journal Entry",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Tidak ditemukan."}},
)
def detail_draft(
    draft_id: str,
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    with dbc.SessionLocal() as session: ctl.draft_access(session,draft_id,_current_user)
    data = dbc.get_je_draft_by_id(draft_id, termasuk_nonaktif=termasuk_nonaktif)
    if data is None:
        return gagal(message="Journal Entry draft not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=data, message="OK")


@router.put(
    "/drafts/{draft_id}",
    summary="Update draft Journal Entry (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def update_draft(
    draft_id: str,
    payload: JeDraftUpdateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    fields=payload.model_dump(exclude_unset=True)
    if str(fields.get("source_type") or "").strip().lower() in ("opening balance","year-end closing","settlement"):
        raise HTTPException(422,"Use the dedicated opening balance or closing workflow.")
    with dbc.SessionLocal() as session:
        d=ctl.draft_access(session,draft_id,current_user,minimum=3)
        forbidden={"client_id","management_client_id","source_record_id","status","created_by_name","approved_by_name","reviewed_by_name","posted_at","posted_by","journal_entry_id"}
        if forbidden.intersection(fields):
            raise HTTPException(422,"Use the approval/posting workflow.")
        if d.status not in dbc.JE_STATUS_BISA_EDIT and fields:
            raise HTTPException(409,"Approved/posted journals cannot be edited.")
    diupdate = dbc.update_je_draft(draft_id, fields, updated_by=current_user.get("id"))
    if diupdate is None:
        return gagal(message="Journal Entry draft not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=diupdate, message="Journal Entry draft updated successfully.")


@router.delete(
    "/drafts/{draft_id}",
    summary="Nonaktifkan (soft-delete) draft Journal Entry (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def hapus_draft(
    draft_id: str,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    with dbc.SessionLocal() as session:
        d=ctl.draft_access(session,draft_id,current_user,minimum=3)
        if d.status not in dbc.JE_STATUS_BISA_HAPUS: raise HTTPException(409,"Journal cannot be deleted.")
    berhasil = dbc.soft_delete_je_draft(draft_id, deleted_by=current_user.get("id"))
    if not berhasil:
        return gagal(message="Journal Entry draft not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(message="Journal Entry draft deactivated successfully.")


# ============================================================
# ENDPOINTS -- 3) Draft Lines (baris debit/kredit, tab Journal Preview &
# detail panel)
# ============================================================

@router.post(
    "/draft-lines",
    summary="Tambah baris debit/kredit ke draft (khusus Supervisor ke atas)",
    responses={201: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 422: {"description": "Payload tidak valid."}},
)
def buat_draft_line(
    payload: JeDraftLineCreateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    with dbc.SessionLocal() as session:
        d=ctl.draft_access(session,payload.draft_id,current_user,minimum=3)
        if d.status not in dbc.JE_STATUS_BISA_EDIT: raise HTTPException(409,"Journal cannot be edited.")
        payload.client_id=d.client_id
    dibuat = dbc.create_je_draft_line(payload.model_dump(), created_by=current_user.get("id"))
    if dibuat is None:
        return gagal(message="Failed to create draft line (database error).", status_code=500)
    return sukses(data=dibuat, message="Draft line created successfully.", status_code=201)


@router.get(
    "/draft-lines",
    summary="Daftar baris debit/kredit (filter per draft)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}},
)
def daftar_draft_line(
    draft_id: Optional[str] = Query(None),
    client_id: Optional[str] = Query(None),
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    if not draft_id: raise HTTPException(422,"draft_id is required.")
    with dbc.SessionLocal() as session: ctl.draft_access(session,draft_id,_current_user)
    data = dbc.list_je_draft_lines(draft_id=draft_id, client_id=client_id, termasuk_nonaktif=termasuk_nonaktif)
    return sukses(data=data, message="OK")


@router.get(
    "/draft-lines/{line_id}",
    summary="Detail 1 baris debit/kredit",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 404: {"description": "Tidak ditemukan."}},
)
def detail_draft_line(
    line_id: str,
    termasuk_nonaktif: bool = Query(False),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    with dbc.SessionLocal() as session:
        line=session.get(dbc.JournalEntryDraftLine,line_id)
        if not line: raise HTTPException(404,"Line not found.")
        d=ctl.draft_access(session,line.draft_id,_current_user)
    data = dbc.get_je_draft_line_by_id(line_id, termasuk_nonaktif=termasuk_nonaktif)
    if data is None:
        return gagal(message="Draft line not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=data, message="OK")


@router.put(
    "/draft-lines/{line_id}",
    summary="Update baris debit/kredit (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def update_draft_line(
    line_id: str,
    payload: JeDraftLineUpdateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    with dbc.SessionLocal() as session:
        line=session.get(dbc.JournalEntryDraftLine,line_id)
        if not line: raise HTTPException(404,"Line not found.")
        d=ctl.draft_access(session,line.draft_id,current_user,minimum=3)
        if d.status not in dbc.JE_STATUS_BISA_EDIT: raise HTTPException(409,"Journal cannot be edited.")
    if {"draft_id","client_id"}.intersection(payload.model_dump(exclude_unset=True)): raise HTTPException(422,"Cannot move journal lines.")
    diupdate = dbc.update_je_draft_line(line_id, payload.model_dump(exclude_unset=True), updated_by=current_user.get("id"))
    if diupdate is None:
        return gagal(message="Draft line not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(data=diupdate, message="Draft line updated successfully.")


@router.delete(
    "/draft-lines/{line_id}",
    summary="Nonaktifkan (soft-delete) baris debit/kredit (khusus Supervisor ke atas)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 404: {"description": "Tidak ditemukan."}},
)
def hapus_draft_line(
    line_id: str,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    with dbc.SessionLocal() as session:
        line=session.get(dbc.JournalEntryDraftLine,line_id)
        if not line: raise HTTPException(404,"Line not found.")
        d=ctl.draft_access(session,line.draft_id,current_user,minimum=3)
        if d.status not in dbc.JE_STATUS_BISA_EDIT: raise HTTPException(409,"Journal cannot be edited.")
    berhasil = dbc.soft_delete_je_draft_line(line_id, deleted_by=current_user.get("id"))
    if not berhasil:
        return gagal(message="Draft line not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    return sukses(message="Draft line deactivated successfully.")


# ============================================================
# ENDPOINTS -- 4) Activity Log (append-only, tab Overview -> "Recent
# Activity")
# ============================================================

@router.post(
    "/activity-log",
    summary="Catat jejak aktivitas Journal Entry (khusus Supervisor ke atas)",
    responses={201: {"description": "OK."}, 401: {"description": "Unauthorized."}, 403: {"description": "Forbidden."}, 422: {"description": "Payload tidak valid."}},
)
def buat_activity_log(
    payload: JeActivityLogCreateRequest,
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
):
    """Append-only -- TIDAK ada endpoint update/delete untuk activity log
    (jejak aktivitas tidak boleh diubah/dihapus setelah tercatat)."""
    if not payload.draft_id:
        raise HTTPException(422,"Journal ID is required for an activity log.")
    with dbc.SessionLocal() as session:
        d=ctl.draft_access(session,payload.draft_id,current_user,minimum=3)
        payload.client_id=d.client_id
        payload.je_number=d.je_number
        payload.performed_by=current_user.get("nama") or current_user.get("username") or "System"
    dibuat = dbc.create_je_activity_log(payload.model_dump(), created_by=current_user.get("id"))
    if dibuat is None:
        return gagal(message="Failed to record activity log (database error).", status_code=500)
    return sukses(data=dibuat, message="Activity log recorded successfully.", status_code=201)


@router.get(
    "/activity-log",
    summary="Daftar jejak aktivitas Journal Entry",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}},
)
def daftar_activity_log(
    client_id: Optional[str] = Query(None),
    draft_id: Optional[str] = Query(None),
    management_client_id: Optional[UUID] = Query(None),
    limit: Optional[int] = Query(None, ge=1, le=20000, description="Hanya sekian aktivitas terbaru."),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    if management_client_id:
        ctl.company_access(_current_user,management_client_id)
    with dbc.SessionLocal() as session:
        D,L = dbc.JournalEntryDraft,dbc.JournalEntryActivityLog
        q=session.query(L,D.management_client_id).join(D,D.id==L.draft_id)
        if management_client_id: q=q.filter(D.management_client_id==str(management_client_id))
        if draft_id: q=q.filter(D.id==draft_id)
        if not management_client_id and not draft_id: q=q.filter(L.client_id==_current_user.get("id"))
        data=[dbc._je_row_ke_dict(l,dbc.CRUD_FIELDS_JE_ACTIVITY_LOG) for l,cid in q.order_by(L.created_at.desc()).limit(limit).all() if cid and dbc.user_has_client_access(_current_user.get("id"),cid,_current_user.get("role"))]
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
    data = dbc.get_je_activity_log_by_id(log_id)
    if data is None:
        return gagal(message="Activity log not found.", errors={"code": "NOT_FOUND"}, status_code=404)
    with dbc.SessionLocal() as session:
        d=session.get(dbc.JournalEntryDraft,data.get("draft_id")) if data.get("draft_id") else None
        ctl.company_access(_current_user,d.management_client_id if d else None)
    return sukses(data=data, message="OK")
