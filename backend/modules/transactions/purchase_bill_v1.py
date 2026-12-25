"""
modules/transactions/purchase_bill_v1.py
=========================================
Fitur "Create Bill" (input manual 1 tagihan vendor) di Transactions > Purchase.
Router: /api/v1/transactions/purchase/bills/...

Posisinya di alur Purchase yang SUDAH ada (tidak membuat alur baru):

    Create Bill (modul ini)  -> financial_transaction_purchase_transactions + _lines
         status 'draft' (Save Draft) atau 'pending_review' (Submit for Approval)
    -> tab Purchase Transaction : bill tampil di daftar (sama seperti hasil import)
    -> tab Purchase Preview     : Approve (Supervisor+) -> Post (Manager+)
                                   lewat /transactions/approve & /transactions/post
                                   (dbc.ubah_status_purchase_transactions -- TIDAK diubah)
    -> tab Posted / Financial Statements / Accounts Payable membaca transaksi
       berstatus 'posted' -- otomatis, tanpa kode tambahan di sini.

Yang DIKERJAKAN modul ini (tidak ada di endpoint CRUD lama):
  1. GET  /bills/form-options  -> nomor Purchase berikutnya, daftar vendor yang pernah dipakai,
                                  COA aktif klien, akun default dari Settings > Account Mapping.
  2. GET  /bills/check-invoice -> cek duplikat (vendor + nomor invoice vendor) untuk 1 klien.
  3. POST /bills               -> buat bill. Angka (DPP, PPN, total, AP) DIHITUNG ULANG di server
                                  dari qty/harga/diskon/kode pajak -- angka kiriman browser tidak dipercaya.
  4. GET  /bills/{id}          -> header + baris (untuk mode edit).
  5. PUT  /bills/{id}          -> edit bill selama masih draft/pending_review/rejected/exception;
                                  baris lama diganti baris baru dalam 1 transaksi DB.

Konvensi angka baris (HARUS sama dengan import & _validasi_posting_purchase):
    subtotal = nilai sebelum diskon (DPP + diskon), discount = nominal diskon (Rp),
    tax_amount = PPN baris, total = subtotal - discount + tax_amount.
    Debit jurnal = SUM(subtotal - discount) + tax_amount  ==  accounts_payable = SUM(total).
Kalau harga "tax inclusive", harga/diskon dikonversi ke DPP dulu (dibagi 1+tarif) sebelum disimpan,
jadi seluruh baris di DB selalu dalam bentuk exclusive.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, or_, text
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException
from . import duplicate_guard as ganda
from .final_access import require_company

import db_client as dbc
from ..auth.v1 import get_current_user_v1
from ..management.clients_v1 import _require_level_v1  # satu definisi bersama (sebelumnya disalin di file ini)
from ..api_response import gagal, sukses
from ..financial_statements import dimensi
from ..logging_config import get_module_logger

logger = get_module_logger("transactions_purchase_bill_v1")

router = APIRouter(prefix="/api/v1/transactions/purchase/bills", tags=["transactions-purchase-bill-v1"])

TARIF_PAJAK = {"ppn_11": Decimal("0.11"), "ppn_12": Decimal("0.12"), "non_ppn": Decimal("0")}
STATUS_BISA_DIEDIT = ("draft", "pending_review", "rejected", "exception")
_BULAN_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_DUA = Decimal("0.01")


# ============================================================
# Skema request
# ============================================================

class BillLineIn(BaseModel):
    item_code: Optional[str] = Field(None, max_length=50)
    description: str = Field("", max_length=2000)
    account_code: Optional[str] = Field(None, max_length=50)
    quantity: float = Field(0, ge=0, allow_inf_nan=False)
    unit: Optional[str] = Field(None, max_length=20)
    unit_price: float = Field(0, ge=0, allow_inf_nan=False)
    discount_type: str = Field("percent", pattern="^(percent|amount)$")
    discount_value: float = Field(0, ge=0, allow_inf_nan=False)
    tax_code: str = Field("ppn_11", pattern="^(ppn_11|ppn_12|non_ppn)$")

    @model_validator(mode="before")
    @classmethod
    def resolve_tax_alias(cls, data):
        # Older forms sent tax_type instead of tax_code. Never silently replace it with 11%.
        if isinstance(data, dict) and "tax_type" in data:
            data = dict(data)
            alias = data.pop("tax_type")
            if "tax_code" in data and data["tax_code"] != alias:
                raise ValueError("Conflicting tax_code and tax_type")
            data["tax_code"] = alias
        return data


class BillIn(dimensi.DimensiIn):
    management_client_id: str
    purchase_no: str = Field(..., min_length=1, max_length=100)
    purchase_date: date
    invoice_date: Optional[date] = None
    invoice_number: Optional[str] = Field(None, max_length=100)
    po_number: Optional[str] = Field(None, max_length=100)
    vendor_name: str = Field(..., min_length=1, max_length=255)
    vendor_code: Optional[str] = Field(None, max_length=50)
    source_doc_type: str = Field("Manual", max_length=30)
    source_ref: Optional[str] = Field(None, max_length=100)
    category: Optional[str] = Field(None, max_length=50)
    description: Optional[str] = None
    currency: str = Field("IDR", max_length=10)
    # Bill valas: harga item diisi dalam mata uang bill; exchange_rate = IDR per 1 unit pada tanggal bill
    # (kosong -> kurs master 'middle' terakhir, maks 10 hari). Baris & header disimpan dalam IDR (GL membaca baris).
    exchange_rate: Optional[float] = Field(None, gt=0)
    payment_terms: Optional[str] = Field(None, max_length=50)
    due_date: Optional[date] = None
    tax_type: Optional[str] = Field(None, pattern="^(ppn_11|ppn_12|non_ppn)$")
    tax_inclusive: bool = False
    ap_account_code: Optional[str] = Field(None, max_length=50)
    tax_account_code: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = Field(None, max_length=500)
    submit: bool = Field(False, description="False = Save Draft ('draft'); True = Submit for Approval ('pending_review').")
    lines: List[BillLineIn] = Field(..., min_length=1)

    @model_validator(mode="before")
    @classmethod
    def inherit_header_tax(cls, data):
        if isinstance(data, dict) and data.get("tax_type") and isinstance(data.get("lines"), list):
            data = dict(data)
            data["lines"] = [
                {**line, "tax_code": data["tax_type"]}
                if isinstance(line, dict) and "tax_code" not in line and "tax_type" not in line else line
                for line in data["lines"]
            ]
        return data


# ============================================================
# Helper
# ============================================================

def _d(v: Any) -> Decimal:
    return Decimal(str(v if v is not None else 0))


def _q(v: Decimal) -> Decimal:
    return v.quantize(_DUA, rounding=ROUND_HALF_UP)


def _period_label(d: date) -> str:
    return f"{_BULAN_EN[d.month - 1]} {d.year}"


def _nama_user(u: Dict[str, Any]) -> Optional[str]:
    return u.get("nama") or u.get("username")


def hitung_baris(line: BillLineIn, inklusif: bool) -> Dict[str, Any]:
    """Angka 1 baris -> dict siap simpan (bentuk exclusive)."""
    qty, harga = _d(line.quantity), _d(line.unit_price)
    kotor = _q(qty * harga)
    if line.discount_type == "percent":
        diskon = kotor * min(_d(line.discount_value), Decimal(100)) / Decimal(100)
    else:
        diskon = min(_d(line.discount_value), kotor)
    diskon = _q(diskon)
    bersih = kotor - diskon
    tarif = TARIF_PAJAK[line.tax_code]
    if inklusif and tarif > 0:
        dpp = bersih / (1 + tarif)
        diskon_dpp = diskon / (1 + tarif)
    else:
        dpp, diskon_dpp = bersih, diskon
    dpp, diskon_dpp = _q(dpp), _q(diskon_dpp)
    pajak = _q(bersih - dpp) if inklusif and tarif > 0 else _q(dpp * tarif)
    subtotal = dpp + diskon_dpp
    return {
        "item_code": (line.item_code or "").strip() or None,
        "description": line.description.strip(),
        "quantity": qty,
        "unit": (line.unit or "").strip() or None,
        "unit_price": _q(subtotal / qty) if qty > 0 else _q(harga),
        "discount": diskon_dpp,
        "discount_type": line.discount_type,
        "discount_value": _d(line.discount_value),
        "input_unit_price": harga,
        "tax_rate": _q(tarif * 100),
        "tax_amount": pajak,
        "subtotal": subtotal,
        "total": dpp + pajak,
        "account_code": (line.account_code or "").strip(),
    }


def _coa_aktif(session, management_client_id: str) -> Dict[str, Dict[str, Any]]:
    rows = session.query(dbc.ManagementClientCoa).filter(
        dbc.ManagementClientCoa.client_id == management_client_id,
        dbc.ManagementClientCoa.deleted_at.is_(None),
    ).order_by(dbc.ManagementClientCoa.acc_no).all()
    return {
        r.acc_no: {
            "acc_no": r.acc_no,
            "account_name": r.account_name,
            "account_classification": getattr(r, "account_classification", None),
            "is_active": bool(getattr(r, "is_active", True)),
        }
        for r in rows
    }


def _duplikat_invoice(session, management_client_id: str, vendor: str, invoice_no: str, exclude_id: Optional[str]) -> Optional[Any]:
    PT = dbc.PurchaseTransaction
    q = session.query(PT).filter(
        PT.management_client_id == management_client_id,
        PT.deleted_at.is_(None),
        PT.status.notin_(("cancelled", "rejected")),
        func.lower(func.trim(PT.vendor_name)) == vendor.strip().lower(),
        func.lower(func.trim(PT.invoice_number)) == invoice_no.strip().lower(),
    )
    if exclude_id:
        q = q.filter(PT.id != exclude_id)
    return q.first()


def _lock_bill_company(session, management_client_id: str):
    # Serialize manual creates/edits per company; DB unique index covers legacy owner collisions.
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                    {"key": "gouf-purchase-bill:" + management_client_id})


def _nomor_berikut(session, management_client_id: str, tanggal: date, owner_id: Optional[str] = None) -> str:
    """PUR-YYYY-MM-#### -- urutan berikutnya per klien & bulan."""
    prefix = f"PUR-{tanggal.year}-{tanggal.month:02d}-"
    PT = dbc.PurchaseTransaction
    scope = PT.management_client_id == management_client_id
    # Legacy DB also reserves purchase numbers per user, across companies.
    if owner_id:
        scope = or_(scope, PT.client_id == owner_id)
    nomor = [
        r[0] for r in session.query(PT.purchase_no).filter(
            scope, PT.purchase_no.like(f"{prefix}%"),  # auto number tetap monoton (termasuk histori)
        ).all()
    ]
    terbesar = 0
    for n in nomor:
        akhir = n[len(prefix):]
        if akhir.isdigit():
            terbesar = max(terbesar, int(akhir))
    return f"{prefix}{terbesar + 1:04d}"


def _validasi_dan_susun(session, payload: BillIn, exclude_id: Optional[str], owner_id: Optional[str]) -> Dict[str, Any]:
    """Validasi bisnis + hitung ulang. Return {"errors": [...]} atau {"header":..., "lines":[...]}."""
    errors: List[Dict[str, str]] = []

    def err(field: str, msg: str) -> None:
        errors.append({"field": field, "message": msg})

    mcid = payload.management_client_id
    vendor = payload.vendor_name.strip()
    invoice_no = (payload.invoice_number or "").strip()
    if not invoice_no:
        err("invoice_number", "Vendor invoice number is required.")
    elif _duplikat_invoice(session, mcid, vendor, invoice_no, exclude_id):
        err("invoice_number", f"{ganda.PESAN} Invoice {invoice_no} from {vendor} already exists for this company.")

    PT = dbc.PurchaseTransaction
    # Nomor draft yang dihapus secara aman boleh dipakai ulang; histori tetap disimpan.
    scope = PT.management_client_id == mcid
    if owner_id:
        scope = or_(scope, PT.client_id == owner_id)
    q = session.query(PT.id).filter(scope, PT.purchase_no == payload.purchase_no.strip(), dbc.purchase_number_reserved())
    if exclude_id:
        q = q.filter(PT.id != exclude_id)
    if q.first():
        err("purchase_no", f"Purchase number {payload.purchase_no} is already used.")

    if payload.invoice_date and payload.due_date and payload.due_date < payload.invoice_date:
        err("due_date", "Due date cannot be earlier than the invoice date.")
    if payload.source_doc_type == "Purchase Order" and not (payload.po_number or "").strip():
        err("po_number", "PO number is required when the source document is a Purchase Order.")

    isi = [l for l in payload.lines if (l.description or "").strip() or l.unit_price]
    if not isi:
        err("lines", "Add at least one bill item.")
    for i, l in enumerate(isi, start=1):
        if not (l.description or "").strip():
            err(f"lines.{i}", f"Item {i}: description is required.")
        if not (l.quantity > 0):
            err(f"lines.{i}", f"Item {i}: quantity must be greater than zero.")
        if not (l.unit_price > 0):
            err(f"lines.{i}", f"Item {i}: unit price must be greater than zero.")
        if l.discount_type == "percent" and l.discount_value > 100:
            err(f"lines.{i}", f"Item {i}: discount cannot exceed 100%.")

    baris = [hitung_baris(l, payload.tax_inclusive) for l in isi]

    mu = (payload.currency or "IDR").strip().upper() or "IDR"
    kurs = Decimal(1)
    if mu != "IDR":
        tgl_kurs = payload.invoice_date or payload.purchase_date
        kurs = _d(payload.exchange_rate) if payload.exchange_rate is not None else None
        if kurs is None:
            from .bank_cash_willi import _kurs_master  # kurs master 'middle' terakhir (maks 10 hari)
            kurs = _kurs_master(session, mu, tgl_kurs)
        if kurs is None or kurs <= 0:
            err("exchange_rate", f"Enter the exchange rate for {mu}: no recent rate is on file for {tgl_kurs:%d %b %Y}.")
            kurs = None
        else:
            kurs = kurs.quantize(Decimal("0.000001"))

    # Akun: yang kosong diisi dari Settings > Account Mapping (aturan yang sama dgn import).
    setting = dbc.akun_purchase_setting(mcid, session=session)
    header_akun: Dict[str, Any] = {
        "ap_account_code": (payload.ap_account_code or "").strip() or None,
        "tax_account_code": (payload.tax_account_code or "").strip() or None,
    }
    dbc.lengkapi_akun_purchase(header_akun, baris, setting)
    total_pajak = sum((b["tax_amount"] for b in baris), Decimal(0))

    coa = _coa_aktif(session, mcid)
    if not header_akun.get("ap_account_code"):
        err("ap_account_code", "Choose the Accounts Payable account (or set it in Settings > Account Mapping).")
    if total_pajak > 0 and not header_akun.get("tax_account_code"):
        err("tax_account_code", "Choose the Input VAT account (or set it in Settings > Account Mapping).")
    for i, b in enumerate(baris, start=1):
        if not b["account_code"]:
            err(f"lines.{i}", f"Item {i}: choose a GL account.")
    if coa:
        dipakai = {b["account_code"] for b in baris if b["account_code"]}
        if header_akun.get("ap_account_code"):
            dipakai.add(header_akun["ap_account_code"])
        if total_pajak > 0 and header_akun.get("tax_account_code"):
            dipakai.add(header_akun["tax_account_code"])
        hilang = sorted(k for k in dipakai if k not in coa)
        if hilang:
            err("accounts", f"Account(s) not found in this company's chart of accounts: {', '.join(hilang)}.")
        nonaktif = sorted(k for k in dipakai if k in coa and not coa[k]["is_active"])
        if nonaktif:
            err("accounts", f"Inactive account(s): {', '.join(nonaktif)}.")

    if errors:
        return {"errors": errors}

    for b in baris:
        b["account_name"] = (coa.get(b["account_code"]) or {}).get("account_name")
    for kunci in ("ap", "tax"):
        kode = header_akun.get(f"{kunci}_account_code")
        if kode:
            header_akun[f"{kunci}_account_name"] = (coa.get(kode) or {}).get("account_name") or (setting.get(kunci) or {}).get("account_name")

    asing_total = None
    if mu != "IDR":
        asing_total = sum((b["total"] for b in baris), Decimal(0))
        for b in baris:      # angka baris dalam valas -> IDR (DPP + PPN = total per baris, jadi jurnal tetap seimbang)
            dpp_i = _q((b["total"] - b["tax_amount"]) * kurs)
            sub_i = _q(b["subtotal"] * kurs)
            pajak_i = _q(b["tax_amount"] * kurs)
            b.update({"unit_price": _q(sub_i / b["quantity"]) if b["quantity"] > 0 else _q(b["unit_price"] * kurs),
                      "discount": sub_i - dpp_i, "tax_amount": pajak_i, "subtotal": sub_i, "total": dpp_i + pajak_i})

    subtotal = sum((b["subtotal"] for b in baris), Decimal(0))
    diskon = sum((b["discount"] for b in baris), Decimal(0))
    total = sum((b["total"] for b in baris), Decimal(0))
    total_pajak = sum((b["tax_amount"] for b in baris), Decimal(0))
    header = {
        "client_id": owner_id,  # legacy FK management_users.id_user; company is management_client_id
        "management_client_id": mcid,
        "purchase_no": payload.purchase_no.strip(),
        "purchase_date": payload.purchase_date,
        "invoice_date": payload.invoice_date,
        "invoice_number": invoice_no,
        "po_number": (payload.po_number or "").strip() or None,
        "vendor_name": vendor,
        "vendor_code": (payload.vendor_code or "").strip() or None,
        "source_doc_type": payload.source_doc_type,
        "source_ref": (payload.source_ref or "").strip() or None,
        "category": payload.category,
        "description": (payload.description or "").strip() or None,
        "subtotal": subtotal,
        "discount": diskon,
        "tax_amount": total_pajak,
        "total": total,
        "accounts_payable": total,
        "currency": mu,
        "exchange_rate": kurs,
        "foreign_amount": asing_total,
        "payment_terms": payload.payment_terms,
        "due_date": payload.due_date,
        "period_label": _period_label(payload.purchase_date),
        "notes": (payload.notes or "").strip() or None,
        "tax_type": payload.tax_type or next((l.tax_code for l in isi if l.tax_code != "non_ppn"), "non_ppn"),
        "tax_inclusive": payload.tax_inclusive,
        "ap_account_code": header_akun.get("ap_account_code"),
        "ap_account_name": header_akun.get("ap_account_name"),
        "tax_account_code": header_akun.get("tax_account_code"),
        "tax_account_name": header_akun.get("tax_account_name"),
        **dimensi.dari_payload(payload),
    }
    return {"header": header, "lines": baris}


def _ke_dict(obj: Any, fields: List[str]) -> Dict[str, Any]:
    return dbc._purchase_row_ke_dict(obj, fields)


def _detail(session, tx: Any) -> Dict[str, Any]:
    hasil = _ke_dict(tx, dbc.CRUD_FIELDS_PURCHASE_TRANSACTION)
    PL = dbc.PurchaseTransactionLine
    hasil["editable"] = (tx.status or "").lower() in STATUS_BISA_DIEDIT
    hasil["lines"] = [
        _ke_dict(l, dbc.CRUD_FIELDS_PURCHASE_TRANSACTION_LINE)
        for l in session.query(PL).filter(PL.transaction_id == tx.id, PL.deleted_at.is_(None)).order_by(PL.line_no).all()
    ]
    # Bill valas: baris tersimpan dalam IDR; kembalikan juga tampilan valas supaya form edit bisa mengisi ulang.
    kurs = _d(tx.exchange_rate)
    if tx.foreign_amount is not None and (tx.currency or "IDR").upper() != "IDR" and kurs > 0:
        for l in hasil["lines"]:
            l["foreign_unit_price"] = float(_q(_d(l.get("unit_price")) / kurs))
            l["foreign_discount"] = float(_q(_d(l.get("discount")) / kurs))
    for l in hasil["lines"]:
        # New records retain the original entered price, even with inclusive VAT or FX.
        if l.get("input_unit_price") is None:
            price = _d(l.get("foreign_unit_price", l.get("unit_price")))
            discount = _d(l.get("foreign_discount", l.get("discount")))
            factor = 1 + _d(l.get("tax_rate")) / 100 if tx.tax_inclusive else Decimal(1)
            l["input_unit_price"] = float(_q(price * factor))
            if l.get("discount_value") is None:
                l["discount_type"] = "amount"
                l["discount_value"] = float(_q(discount * factor))
    return hasil


def _gagal_validasi(errors: List[Dict[str, str]]):
    return gagal(message=errors[0]["message"], errors={"code": "VALIDATION_FAILED", "details": errors}, status_code=422)


# ============================================================
# Endpoints
# ============================================================

@router.get("/form-options", summary="Opsi form Create Bill: nomor berikutnya, vendor, COA, akun default")
def form_options(
    management_client_id: str = Query(...),
    purchase_date: Optional[date] = Query(None),
    _user: Dict[str, Any] = Depends(get_current_user_v1),
):
    tanggal = purchase_date or date.today()
    session = dbc.SessionLocal()
    try:
        require_company(_user, management_client_id, 1, session)
        PT = dbc.PurchaseTransaction
        baris = session.query(PT.vendor_name, PT.vendor_code, PT.payment_terms, PT.category, PT.purchase_date).filter(
            PT.management_client_id == management_client_id, PT.deleted_at.is_(None),
        ).order_by(PT.purchase_date.desc()).all()
        vendors: Dict[str, Dict[str, Any]] = {}
        for nama, kode, termin, kategori, last_date in baris:  # terbaru menang
            kunci = (nama or "").strip().upper()
            if kunci and kunci not in vendors:
                vendors[kunci] = {"name": nama.strip(), "code": kode, "payment_terms": termin, "category": kategori,
                                  "bills": 0, "last_date": last_date.isoformat() if last_date else None}
            if kunci:
                vendors[kunci]["bills"] += 1
        setting = dbc.akun_purchase_setting(management_client_id, session=session)
        coa = _coa_aktif(session, management_client_id)
        return sukses(data={
            "next_number": _nomor_berikut(session, management_client_id, tanggal, _user.get("id")),
            "vendors": sorted(vendors.values(), key=lambda v: v["name"]),
            "accounts": [
                {"code": a["acc_no"], "name": a["account_name"], "classification": a["account_classification"]}
                for a in coa.values() if a["is_active"]
            ],
            "defaults": {
                k: (setting.get(k) or {}).get("account_code")
                for k in ("ap", "tax", "line", "biaya")
            },
        }, message="OK")
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        logger.exception("Gagal memuat form-options Create Bill")
        return gagal(message="Failed to load form options (database error).", status_code=500)
    finally:
        session.close()


@router.get("/check-duplicate", include_in_schema=False)  # alias: frontend (purchaseStore.checkBillDuplicate) memanggil nama ini
@router.get("/check-invoice", summary="Cek duplikat vendor + nomor invoice vendor")
def check_invoice(
    management_client_id: str = Query(...),
    vendor_name: str = Query(...),
    invoice_number: str = Query(...),
    exclude_id: Optional[str] = Query(None),
    _user: Dict[str, Any] = Depends(get_current_user_v1),
):
    session = dbc.SessionLocal()
    try:
        require_company(_user, management_client_id, 1, session)
        ada = _duplikat_invoice(session, management_client_id, vendor_name, invoice_number, exclude_id)
        return sukses(data={"duplicate": bool(ada), "purchase_no": ada.purchase_no if ada else None}, message="OK")
    finally:
        session.close()


@router.post("", summary="Buat bill (khusus Supervisor ke atas)", status_code=201)
def buat_bill(payload: BillIn, current_user: Dict[str, Any] = Depends(_require_level_v1(3))):
    session = dbc.SessionLocal()
    try:
        require_company(current_user, payload.management_client_id, 3, session)
        _lock_bill_company(session, payload.management_client_id)
        hasil = _validasi_dan_susun(session, payload, exclude_id=None, owner_id=current_user.get("id"))
        if "errors" in hasil:
            return _gagal_validasi(hasil["errors"])
        header, baris = hasil["header"], hasil["lines"]
        tx = dbc.PurchaseTransaction(
            **header,
            status="pending_review" if payload.submit else "draft",
            payment_status="unpaid",
            created_by_name=_nama_user(current_user),
            created_by=current_user.get("id"),
        )
        session.add(tx)
        session.flush()
        for idx, b in enumerate(baris, start=1):
            session.add(dbc.PurchaseTransactionLine(
                **b, transaction_id=tx.id, client_id=tx.client_id, line_no=idx, created_by=current_user.get("id"),
            ))
        ganda.periksa_tersimpan(session, payload.management_client_id, "purchase", tx.id)
        session.commit()
        session.refresh(tx)
        return sukses(
            data=_detail(session, tx),
            message="Bill submitted for approval." if payload.submit else "Bill saved as draft.",
            status_code=201,
        )
    except (HTTPException, ganda.DataGanda):
        session.rollback()
        raise
    except IntegrityError as exc:
        session.rollback()
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", "") in ("uq_purchase_transactions_client_no", "uq_purchase_transactions_company_no"):
            return gagal(message="Purchase number already used. Refresh form options and retry.", status_code=409)
        logger.exception("Gagal membuat bill (integrity)")
        return gagal(message="Failed to create bill (database integrity error).", status_code=500)
    except Exception:  # noqa: BLE001
        session.rollback()
        logger.exception("Gagal membuat bill")
        return gagal(message="Failed to create bill (database error).", status_code=500)
    finally:
        session.close()


@router.get("/{transaction_id}", summary="Detail bill + baris (untuk mode edit)")
def detail_bill(transaction_id: str, _user: Dict[str, Any] = Depends(get_current_user_v1)):
    session = dbc.SessionLocal()
    try:
        tx = session.query(dbc.PurchaseTransaction).filter(
            dbc.PurchaseTransaction.id == transaction_id, dbc.PurchaseTransaction.deleted_at.is_(None),
        ).first()
        if tx is None:
            return gagal(message="Bill not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        level = require_company(_user, tx.management_client_id, 1, session)
        detail = _detail(session, tx)
        detail["editable"] = detail["editable"] and level >= 3
        return sukses(data=detail, message="OK")
    finally:
        session.close()


@router.put("/{transaction_id}", summary="Edit bill yang belum di-approve (khusus Supervisor ke atas)")
def edit_bill(transaction_id: str, payload: BillIn, current_user: Dict[str, Any] = Depends(_require_level_v1(3))):
    session = dbc.SessionLocal()
    try:
        tx = session.query(dbc.PurchaseTransaction).filter(
            dbc.PurchaseTransaction.id == transaction_id, dbc.PurchaseTransaction.deleted_at.is_(None),
        ).with_for_update().first()
        if tx is None:
            return gagal(message="Bill not found.", errors={"code": "NOT_FOUND"}, status_code=404)
        require_company(current_user, tx.management_client_id, 3, session)
        if (tx.status or "").lower() not in STATUS_BISA_DIEDIT:
            return gagal(
                message=f"A bill with status '{tx.status}' can no longer be edited.",
                errors={"code": "NOT_EDITABLE"}, status_code=409,
            )
        if tx.management_client_id and tx.management_client_id != payload.management_client_id:
            return gagal(message="This bill belongs to another company.", errors={"code": "WRONG_COMPANY"}, status_code=409)

        _lock_bill_company(session, payload.management_client_id)
        hasil = _validasi_dan_susun(session, payload, exclude_id=tx.id, owner_id=tx.client_id)
        if "errors" in hasil:
            return _gagal_validasi(hasil["errors"])
        header, baris = hasil["header"], hasil["lines"]

        for kolom, nilai in header.items():
            setattr(tx, kolom, nilai)
        tx.status = "pending_review" if payload.submit else "draft"
        tx.edited_at = datetime.now(timezone.utc)
        tx.edited_by = current_user.get("id")

        # Baris lama diganti seluruhnya. HARD delete (bukan soft-delete): constraint unik
        # (transaction_id, line_no) tidak peduli deleted_at, jadi baris lama yg hanya di-soft-delete
        # akan menabrak baris baru ber-line_no sama. Aman karena bill masih draft/belum diposting.
        PL = dbc.PurchaseTransactionLine
        session.query(PL).filter(PL.transaction_id == tx.id).delete(synchronize_session=False)
        for idx, b in enumerate(baris, start=1):
            session.add(PL(**b, transaction_id=tx.id, client_id=tx.client_id, line_no=idx, created_by=current_user.get("id")))
        session.commit()
        session.refresh(tx)
        return sukses(
            data=_detail(session, tx),
            message="Bill submitted for approval." if payload.submit else "Bill saved as draft.",
        )
    except HTTPException:
        session.rollback()
        raise
    except IntegrityError as exc:
        session.rollback()
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", "") in ("uq_purchase_transactions_client_no", "uq_purchase_transactions_company_no"):
            return gagal(message="Purchase number already used. Refresh form options and retry.", status_code=409)
        logger.exception("Gagal mengedit bill (integrity)")
        return gagal(message="Failed to update bill (database integrity error).", status_code=500)
    except Exception:  # noqa: BLE001
        session.rollback()
        logger.exception("Gagal mengedit bill")
        return gagal(message="Failed to update bill (database error).", status_code=500)
    finally:
        session.close()