"""
modules/finance/opening_items_v1.py
=====================================
AR / AP > Upload opening invoices / bills: rincian piutang dan utang yang belum lunas per saldo awal.

    GET    /api/v1/finance/control/opening/template   contoh file Excel
    POST   /api/v1/finance/control/opening/preview    baca file, bandingkan dengan saldo awal, hitung pembayaran yang akan terpasang (tidak menyimpan)
    POST   /api/v1/finance/control/opening            simpan
    GET    /api/v1/finance/control/opening            riwayat upload
    DELETE /api/v1/finance/control/opening/{id}       batalkan 1 upload

Nilainya sudah ada di jurnal Opening Balance, jadi tidak ada jurnal baru dan saldo awal tidak perlu dibuka lagi. Pembayaran di
jurnal tahun berjalan yang menyebut nomor invoice-nya terpasang sendiri (journal_items).
"""

from __future__ import annotations

import re
import uuid
from collections import Counter
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

import db_client as dbc
from ..assets_and_equity.asset_list import TidakTerbaca
from ..auth.v1 import get_current_user_v1
from ..management.clients_v1 import _require_level_v1
from ..transactions import bank_cash_helpers as bc
from ..transactions.je_controls import company_access
from ..transactions.sales_import_v1 import MAX_UPLOAD_BYTES
from . import control_accounts, journal_items as ji, opening_list as ol, receivables_payables_v1 as rp

router = APIRouter(prefix="/api/v1/finance/control/opening", tags=["finance-control-v1"])
Sisi = Literal["ar", "ap"]
_SUPERVISOR = _require_level_v1(bc.LEVEL_INPUT)
_Gagal, NOL = bc._Gagal, bc.NOL
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def buat_template(nama_sheet: str, kolom: List[tuple], catatan: str) -> bytes:
    """Excel satu sheet: judul kolom, dua baris contoh, dan satu baris petunjuk di sheet kedua."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    w = Workbook()
    s = w.active
    s.title = nama_sheet
    for j, (judul, lebar, *contoh) in enumerate(kolom, 1):
        c = s.cell(1, j, judul)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="262626")
        s.column_dimensions[get_column_letter(j)].width = lebar
        for i, v in enumerate(contoh, 2):
            c = s.cell(i, j, v)
            c.number_format = "dd/mm/yyyy" if isinstance(v, date) else "#,##0.00" if isinstance(v, (int, float)) else "General"
    s.freeze_panes = "A2"
    p = w.create_sheet("Notes")
    p.column_dimensions["A"].width = 110
    for i, b in enumerate(catatan.split("\n"), 1):
        p.cell(i, 1, b)
    f = BytesIO()
    w.save(f)
    return f.getvalue()


def kirim_template(isi: bytes, nama: str) -> Response:
    return Response(isi, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{nama}"'})


async def isi_file(file: UploadFile) -> bytes:
    if not (file.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise _Gagal("Upload an Excel file (.xlsx). An .xls file must be saved as .xlsx first.", kode="INVALID_FILE")
    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise _Gagal(f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.", kode="FILE_TOO_LARGE", status_code=413)
    return raw


@router.get("/template", summary="Contoh file invoice / bill yang belum lunas")
def template(side: Sisi = Query(...), _u: Dict[str, Any] = Depends(get_current_user_v1)):
    ar = side == "ar"
    p, d, t = ("Customer", "Invoice", "INV/WS/") if ar else ("Vendor", "Bill", "AP12/")
    isi = buat_template("Unpaid invoices" if ar else "Unpaid bills", [
        (f"{p} Name", 32, f"Example {p} A", f"Example {p} B"), (f"{d} No", 24, f"{t}101", f"{t}102"), (f"{d} Date", 14, date(2025, 12, 5), date(2025, 12, 18)),
        ("Due Date", 14, date(2026, 1, 4), date(2026, 1, 17)), ("Outstanding", 20, 1500000, 750000), ("Notes", 36, "", "")],
        f"List every {d.lower()} that was not fully paid on the opening balance date.\nOutstanding is the amount still unpaid on that date, not the original total.\n"
        f"Write the {d.lower()} number exactly as it is written in the payment description, so the payments are matched automatically.\nDue Date and Notes may be left empty. Delete the two example rows.")
    return kirim_template(isi, f"opening-{'invoices' if ar else 'bills'}-template.xlsx")


def _cut_off(session, kid: str) -> date:
    OB = dbc.ManagementClientCoaOpeningBalance
    r = session.query(OB.as_of_date).filter(OB.client_id == kid, OB.deleted_at.is_(None), OB.posted_at.isnot(None)).order_by(OB.as_of_date).first()
    if r is None:
        raise _Gagal("Post the opening balance first. This list explains its receivable and payable balance.", kode="NO_OPENING_BALANCE", status_code=409)
    return r[0]


def _tolak_dokumen_awal(session, kid: str, sisi: str) -> List[Any]:
    docs = rp._muat_dokumen(session, kid, rp.AR if sisi == "ar" else rp.AP)
    if n := sum(1 for d in docs if d.is_opening_balance):
        raise _Gagal(f"{n} opening {'invoice' if sisi == 'ar' else 'bill'}{'' if n == 1 else 's'} already came from Chart of Accounts, Opening Balance. Add the rest there, so nothing is counted twice.",
                     kode="CONFLICT", status_code=409)
    return docs


def _akun(session, kid: str, sisi: str, sampai: date) -> tuple:
    """({kode: nama}, {kode: saldo awal}, kode akun bawaan = yang saldo awalnya paling besar)."""
    from ..financial_statements import fs_store
    akun = control_accounts.peta(session, kid)["roles"][sisi]
    if not akun:
        raise _Gagal("Choose the receivable and payable accounts in Settings, Control Accounts first.", kode="NO_ACCOUNT", status_code=409)
    buku, tanda = fs_store.buat_buku(kid, pakai_cache=True), 1 if sisi == "ar" else -1
    saldo = {k: Decimal(str(round(buku.saldo(k, sampai) * tanda, 2))) for k in akun}
    return akun, saldo, max(sorted(akun), key=lambda k: abs(saldo[k]))


def _yang_ada(session, kid: str, sisi: str) -> Dict[Any, Any]:
    return {(r.party.upper(), r.document_no.upper(), r.document_date): r for r in session.execute(text(
        "SELECT id::text AS id, import_id::text AS import_id, party, document_no, document_date, due_date, amount, account_code, notes FROM finance_opening_items "
        "WHERE client_id = :c AND side = :s AND deleted_at IS NULL"), {"c": kid, "s": sisi}).all()}


@router.post("/preview", summary="Baca invoice / bill yang belum lunas tanpa menyimpan (Supervisor+)")
async def pratinjau(client_id: UUID = Form(...), side: Sisi = Form(...), file: UploadFile = File(...), sheet: Optional[str] = Form(None), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(client_id)
    company_access(u, kid)
    try:
        isi = await run_in_threadpool(ol.baca, await isi_file(file), side, sheet)
    except _Gagal as e:
        return bc._respon_gagal(e)
    except TidakTerbaca as e:
        return bc._respon_gagal(_Gagal(str(e), kode="NO_LIST"))

    def aksi(session):
        bc._wajib_klien(kid)
        sampai = _cut_off(session, kid)
        docs = _tolak_dokumen_awal(session, kid, side)
        akun, saldo, bawaan = _akun(session, kid, side, sampai)
        kode = {re.sub(r"\D", "", str(v)): a.acc_no for a in session.query(dbc.ManagementClientCoa).filter(
            dbc.ManagementClientCoa.client_id == kid, dbc.ManagementClientCoa.deleted_at.is_(None), dbc.ManagementClientCoa.acc_no.in_(list(akun))).all() for v in (a.acc_no, a.source_acc_no) if v}
        items, telat = ol.lewat_tanggal(ol.gabung(isi["items"]), sampai)
        ada, jumlah, calon = _yang_ada(session, kid, side), Counter(), []
        for i in items:
            i["account"] = kode.get(re.sub(r"\D", "", i["account"]), bawaan)
            r = ada.pop((i["party"].upper(), i["number"].upper(), i["date"]), None)
            i["action"] = "new" if r is None else "same" if (Decimal(r.amount), r.due_date) == (i["amount"], i["due_date"]) else "update"
            jumlah[i["action"]] += 1
            calon.append({"id": r.id if r is not None else str(uuid.uuid4()), "import_id": "", "party": i["party"], "document_no": i["number"], "document_date": i["date"],
                          "due_date": i["due_date"], "amount": i["amount"], "account_code": i["account"], "notes": i["notes"]})
        id_awal = {c["id"] for c in calon} | {r.id for r in ada.values()}
        terpasang = [(b, sum((n for t, n, _, _ in b.pasangan if t.id in id_awal), NOL)) for b in ji.muat(session, kid, side, {d.pihak for d in docs}, {d.akun_kode for d in docs}, calon) if b.nilai < 0]
        terpasang = [n for _, n in terpasang if n]
        lain = sum((Decimal(r.amount) for r in ada.values()), NOL)
        total, besar, masalah = sum((i["amount"] for i in items), NOL), sum(saldo.values(), NOL), isi["problems"] + telat
        return {
            "file_name": file.filename, "sheet": isi["sheet"], "sheets": isi["sheets"] if not sheet else None, "as_of": sampai, "has_party": isi["has_party"],
            "total": bc._f(total), "already_there": bc._f(lain), "already_there_count": len(ada), "ledger": bc._f(besar), "difference": bc._f(besar - total - lain),
            "accounts": [{"code": k, "name": akun[k], "balance": bc._f(v)} for k, v in sorted(saldo.items()) if v],
            "matched_payments": len(terpasang), "matched_amount": bc._f(sum(terpasang, NOL)), "no_name": sum(1 for i in items if not i["party"]),
            "counts": {k: jumlah[k] for k in ("new", "update", "same")}, "problems": masalah[:200], "problem_count": len(masalah),
            "items": [{**i, "amount": bc._f(i["amount"])} for i in items],
        }
    return await run_in_threadpool(bc._respon, aksi)


class BarisAwal(BaseModel):
    party: str = Field("", max_length=200)
    number: str = Field(..., min_length=1, max_length=100)
    date: date
    due_date: Optional[date] = None
    amount: Decimal = Field(..., max_digits=22, decimal_places=2)
    account: str = Field(..., min_length=1, max_length=50)
    notes: str = Field("", max_length=500)


BarisAwal.model_rebuild()


class SimpanAwal(BaseModel):
    client_id: UUID
    side: Sisi
    file_name: str = Field(..., max_length=255)
    items: List[BarisAwal] = Field(..., min_length=1, max_length=20000)


@router.post("", summary="Simpan rincian saldo awal AR / AP tanpa jurnal (Supervisor+)")
def simpan(p: SimpanAwal, u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(p.client_id)
    company_access(u, kid)

    def aksi(session):
        bc._wajib_klien(kid)
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"opening-items:{kid}"})
        sampai = _cut_off(session, kid)
        _tolak_dokumen_awal(session, kid, p.side)
        akun, _, _ = _akun(session, kid, p.side, sampai)
        ada, impor, baru, ubah, sama = _yang_ada(session, kid, p.side), str(uuid.uuid4()), {}, [], 0
        for i in p.items:
            nama, nomor = " ".join(i.party.split()), " ".join(i.number.split())
            if i.date > sampai or not i.amount or not nomor:
                raise _Gagal(f"{nomor or 'A row'} cannot be saved: it needs a number, an amount, and a date up to {sampai:%d %b %Y}.")
            if i.account not in akun:
                raise _Gagal(f"Account {i.account} is not a {'receivable' if p.side == 'ar' else 'payable'} account.")
            k = (nama.upper(), nomor.upper(), i.date)
            if k in baru:
                raise _Gagal(f"{nomor} is listed twice.")
            r = ada.get(k)
            isi = {"c": kid, "s": p.side, "p": nama, "n": nomor, "d": i.date, "t": i.due_date, "a": i.amount, "k": i.account, "ket": i.notes.strip() or None, "i": impor, "f": p.file_name,
                   "u": u.get("id"), "un": bc._nama(u)}
            if r is None:
                baru[k] = isi
            elif (Decimal(r.amount), r.due_date) != (i.amount, i.due_date):
                ubah.append({**isi, "id": r.id})
            else:
                sama += 1
        if baru:
            session.execute(text("INSERT INTO finance_opening_items (client_id, side, party, document_no, document_date, due_date, amount, account_code, notes, import_id, import_name, created_by, created_by_name) "
                                 "VALUES (:c, :s, :p, :n, :d, :t, :a, :k, :ket, :i, :f, :u, :un)"), list(baru.values()))
        if ubah:
            session.execute(text("UPDATE finance_opening_items SET amount = :a, due_date = :t, edited_at = now(), edited_by = :u WHERE id = :id"), ubah)
        return {"import_id": impor if baru else None, "created": len(baru), "updated": len(ubah), "unchanged": sama}
    return bc._respon(aksi, "List saved.")


@router.get("", summary="Riwayat upload rincian saldo awal")
def riwayat(client_id: UUID = Query(...), side: Sisi = Query(...), u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    company_access(u, kid)
    return bc._respon(lambda s: [{"id": r[0], "file_name": r[1], "count": r[2], "amount": bc._f(r[3]), "created_at": r[4], "created_by_name": r[5]} for r in s.execute(text(
        "SELECT import_id::text, max(import_name), count(*), sum(amount), min(created_at), max(created_by_name) FROM finance_opening_items "
        "WHERE client_id = :c AND side = :s AND deleted_at IS NULL GROUP BY 1 ORDER BY 5 DESC LIMIT 20"), {"c": kid, "s": side}).all()])


@router.delete("/{import_id}", summary="Batalkan 1 upload rincian saldo awal (Supervisor+)")
def batalkan(import_id: UUID, client_id: UUID = Query(...), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(client_id)
    company_access(u, kid)

    def aksi(session):
        n = session.execute(text("UPDATE finance_opening_items SET deleted_at = now(), deleted_by = :u WHERE client_id = :c AND import_id = :i AND deleted_at IS NULL"),
                            {"c": kid, "i": str(import_id), "u": u.get("id")}).rowcount
        if not n:
            raise _Gagal("This upload was not found or is already removed.", kode="NOT_FOUND", status_code=404)
        return {"removed": n}
    return bc._respon(aksi, "Upload removed.")
