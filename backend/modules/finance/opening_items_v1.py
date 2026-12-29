"""
modules/finance/opening_items_v1.py
=====================================
AR / AP > Upload opening invoices / bills: rincian piutang dan utang yang belum lunas per saldo awal.

    GET    /api/v1/finance/control/opening/template   contoh file Excel
    POST   /api/v1/finance/control/opening/preview    baca daftar tagihan ATAU buku besar, bandingkan dengan saldo awal dan jurnal (tidak menyimpan)
    GET    /api/v1/finance/control/opening/from-journals   susun invoice lama dari pembayaran di jurnal (tidak menyimpan)
    GET    /api/v1/finance/control/opening/summary    kelengkapan data dan asalnya
    GET    /api/v1/finance/control/opening/to-check   baris yang perlu diperiksa orang
    POST   /api/v1/finance/control/opening/checked    tandai sudah diperiksa
    POST   /api/v1/finance/control/opening/ai-suggestions  saran AI untuk baris yang meragukan (tidak menyimpan)
    POST   /api/v1/finance/control/opening            simpan
    GET    /api/v1/finance/control/opening            riwayat upload
    DELETE /api/v1/finance/control/opening/{id}       batalkan 1 upload

Nilainya sudah ada di jurnal Opening Balance, jadi tidak ada jurnal baru dan saldo awal tidak perlu dibuka lagi. Pembayaran di
jurnal tahun berjalan yang menyebut nomor invoice-nya terpasang sendiri (journal_items).

Tiap baris mencatat asalnya: file (daftar dari klien), ledger (disusun dari buku besar), journal (disusun dari pembayaran di jurnal). Data yang
asalnya lebih bisa dipercaya menggantikan baris bernomor sama; idnya tetap, jadi nama dan pasangan yang diatur orang tidak hilang (ledger_items.rencana).
Nomor, tanggal, atau nilai yang kosong di file tetap disimpan (kolom missing) dan ditampilkan sebagai "-", sampai file yang lebih lengkap mengisinya.
"""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import date, timedelta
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
from ..data_versions import kosong
from ..management.clients_v1 import _require_level_v1
from ..transactions import bank_cash_helpers as bc
from ..transactions.je_controls import company_access
from ..transactions.sales_import_v1 import MAX_UPLOAD_BYTES
from ..api_response import sukses
from . import control_accounts, data_ai, journal_items as ji, ledger_items as li, opening_list as ol, receivables_payables_v1 as rp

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
        f"Write the {d.lower()} number exactly as it is written in the payment description, so the payments are matched automatically.\nLeave a cell empty if you do not have the data yet: the app shows (-), and a later upload fills it in. Delete the two example rows.")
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


def _yang_ada(session, kid: str, sisi: str) -> List[Dict[str, Any]]:
    return [dict(r._mapping) for r in session.execute(text(
        "SELECT id::text AS id, import_id::text AS import_id, party, document_no, document_date, due_date, amount, account_code, notes, source, date_estimated, review, missing FROM finance_opening_items "
        "WHERE client_id = :c AND side = :s AND deleted_at IS NULL ORDER BY document_date, document_no, id"), {"c": kid, "s": sisi}).all()]


def _semua_akun(session, kid: str) -> Dict[str, Dict[str, str]]:
    """{sisi: {kode digit (kode aplikasi atau kode asli klien): kode aplikasi}} untuk AR, AP, dan Inventory."""
    peran = control_accounts.peta(session, kid)["roles"]
    per_kode = {k: sisi for sisi in ("ar", "ap", "inventory") for k in peran[sisi]}
    C = dbc.ManagementClientCoa
    hasil: Dict[str, Dict[str, str]] = {"ar": {}, "ap": {}, "inventory": {}}
    for a in session.query(C).filter(C.client_id == kid, C.deleted_at.is_(None), C.acc_no.in_(list(per_kode))).all():
        for v in (a.acc_no, a.source_acc_no):
            if li.digit(v):
                hasil[per_kode[a.acc_no]].setdefault(li.digit(v), a.acc_no)
    return hasil


def _buku(kid: str, akun: List[str], sampai: date, tanda: int) -> Dict[str, Decimal]:
    from ..financial_statements import fs_store
    buku = fs_store.buat_buku(kid, pakai_cache=True)
    return {k: Decimal(str(round(buku.saldo(k, sampai) * tanda, 2))) for k in akun}


def baris_jurnal(session, kid: str, akun: List[str], dari: date, sampai: date, tanda: int) -> List[tuple]:
    """Baris jurnal posted di `akun` dalam [dari, sampai], untuk dibandingkan dengan buku besar dari klien."""
    D, L = dbc.JournalEntryDraft, dbc.JournalEntryDraftLine
    return [(k, tgl, (Decimal(d or 0) - Decimal(c or 0)) * tanda, no or "", ket or "") for k, tgl, d, c, no, ket in session.query(
        L.account_code, D.entry_date, L.debit, L.credit, D.je_number, L.description).join(L, L.draft_id == D.id).filter(
        D.management_client_id == kid, dbc.func.lower(D.status) == "posted", D.deleted_at.is_(None), L.deleted_at.is_(None), L.account_code.in_(akun), D.entry_date >= dari, D.entry_date <= sampai).all() if (d or 0) != (c or 0)]


def bandingkan(session, kid: str, baris: List[li.Baris], akun: Dict[str, str], sampai: date, tanda: int) -> Optional[Dict[str, Any]]:
    """Buku besar dari klien sesudah `sampai` vs jurnal di aplikasi, baris per baris. None kalau filenya tidak punya baris sesudahnya."""
    lanjut = [b for b in baris if b.tanggal > sampai]
    if not lanjut:
        return None
    dari, akhir = min(b.tanggal for b in lanjut).replace(day=1), max(b.tanggal for b in lanjut)
    dari = max(dari, sampai + timedelta(days=1))
    file = [(akun[b.kode], b.tanggal, (b.debit - b.kredit) * tanda, b.nomor, b.ket) for b in lanjut]
    buku = baris_jurnal(session, kid, sorted(set(akun.values())), dari, akhir, tanda)
    kiri, kanan = li.beda_baris(file, buku)
    ringkas = lambda l: [{"account": k, "date": t, "amount": bc._f(n), "number": no[:80], "description": ket[:160]} for k, t, n, no, ket in l[:60]]  # noqa: E731
    jumlah = lambda l: bc._f(sum((x[2] for x in l), NOL))  # noqa: E731
    return {"from": dari, "to": akhir, "file": jumlah(file), "journals": jumlah(buku), "difference": bc._f(Decimal(str(jumlah(file))) - Decimal(str(jumlah(buku)))),
            "only_file": ringkas(kiri), "only_file_count": len(kiri), "only_file_total": jumlah(kiri), "only_journals": ringkas(kanan), "only_journals_count": len(kanan), "only_journals_total": jumlah(kanan)}


def _baca_file(raw: bytes, sisi: str, sheet: Optional[str], akun: Dict[str, Dict[str, str]], ai: bool) -> Dict[str, Any]:
    """{jenis: file, ...} dari daftar tagihan, atau {jenis: ledger, sheets_buku} dari buku besar. Dijalankan di luar event loop."""
    semua = [k for d in akun.values() for k in d]
    if ai:
        s = data_ai.susunan_file(raw, ["list", "ledger"])
        if s["kind"] == "list":
            return {"jenis": "file", "ai": True, **ol.baca_susunan(raw, s)}
        return {"jenis": "ledger", "ai": True, "buku": li.baca_buku(raw, semua, kolom=s)}
    gagal = None
    try:
        return {"jenis": "file", **ol.baca(raw, sisi, sheet)}
    except TidakTerbaca as e:
        gagal = e
    buku = li.baca_buku(raw, semua)
    if sheet:
        buku = [b for b in buku if b["sheet"] == sheet] or buku
    if not buku:
        raise gagal
    return {"jenis": "ledger", "buku": buku}


def _dari_buku(session, kid: str, sisi: str, isi: Dict[str, Any], akun: Dict[str, Dict[str, str]], sampai: date) -> Dict[str, Any]:
    tanda, nama = 1 if sisi == "ar" else -1, {"ar": "receivable", "ap": "payable", "inventory": "inventory"}
    halaman = {"ar": "Accounts Receivable", "ap": "Accounts Payable", "inventory": "Inventory"}
    buku = isi["buku"]
    punya = [s for s in ("ar", "ap", "inventory") if any(k in akun[s] for b in buku for k in b["lines"])]
    pilih = li.pilih_sheet(buku, akun[sisi], _buku(kid, sorted(set(akun[sisi].values())), sampai, tanda), sampai, tanda)
    if pilih is None:
        lain = [s for s in punya if s != sisi]
        if sisi not in punya and lain:
            raise _Gagal(f"This file is a ledger of the {nama[lain[0]]} accounts. Open {halaman[lain[0]]} and upload it there.", kode="OTHER_MODULE")
        raise _Gagal(f"The ledger in this file has no entries up to {sampai:%d %b %Y}, so it does not show what was still unpaid on that date. Ask for the same ledger including the year {sampai.year}.", kode="LEDGER_TOO_LATE")
    if (sampai - pilih["terakhir"]).days > li.JEDA_AKHIR:
        raise _Gagal(f"The ledger in this file stops on {pilih['terakhir']:%d %b %Y} and continues after the opening balance on {sampai:%d %b %Y}. The months in between are missing, so the unpaid amounts would be wrong.", kode="LEDGER_GAP")
    h = li.susun(pilih["baris"], sampai, tanda)
    for i in h.items:
        i.update(account=akun[sisi][i["account"]], due_date=None)
    return {"sheet": pilih["sheet"], "sheets": [b["sheet"] for b in buku if any(k in akun[sisi] for k in b["lines"])], "items": h.items, "problems": [], "has_party": any(i["party"] for i in h.items),
            "reading": {"documents": h.tagihan, "settled": h.lunas, "by_number": h.cara["number"], "by_amount": h.cara["amount"] + h.cara["group"], "to_check": sum(1 for i in h.items if i["review"])},
            "compare": bandingkan(session, kid, pilih["baris"], akun[sisi], sampai, tanda)}


def _pihak_dipakai(session, kid: str, ada: List[Dict[str, Any]]) -> None:
    """Nama yang diisi orang di halaman AR / AP berlaku juga saat mencocokkan."""
    if ada:
        nama = dict(session.execute(text("SELECT line_id::text, party FROM finance_journal_items WHERE client_id = :c AND source_kind = 'opening' AND party IS NOT NULL"), {"c": kid}).all())
        for a in ada:
            a["party"] = nama.get(a["id"]) or a["party"]


def _kosong(i: Dict[str, Any]) -> List[str]:
    return [k for k in li.UTAMA if kosong(i[k])]


def _pratinjau(session, kid: str, sisi: str, asal: str, isi: Dict[str, Any], sampai: date, nama_file: str) -> Dict[str, Any]:
    docs = _tolak_dokumen_awal(session, kid, sisi)
    akun, saldo, bawaan = _akun(session, kid, sisi, sampai)
    items, telat = ol.lewat_tanggal(ol.gabung(isi["items"]), sampai)
    peta = _semua_akun(session, kid)[sisi]
    for i in items:
        i["account"] = i["account"] if i["account"] in akun else peta.get(li.digit(i["account"]), bawaan)
        i.setdefault("due_date", None)
    ada = _yang_ada(session, kid, sisi)
    _pihak_dipakai(session, kid, ada)
    total, besar = sum((i["amount"] or NOL for i in items), NOL), sum(saldo.values(), NOL)
    lengkap = asal != "journal" and abs(besar - total) < 1
    buang = li.rencana(ada, items, asal, lengkap)
    per_id = {a["id"]: a for a in ada}
    jumlah = Counter(i["action"] for i in items)
    calon = [{"id": i["target"] or str(uuid.uuid4()), "import_id": "", "party": i["party"], "document_no": i["number"] or "-", "document_date": i["date"] or sampai, "due_date": i["due_date"],
              "amount": i["amount"] or NOL, "account_code": i["account"], "notes": i["notes"], "source": i["source"], "missing": _kosong(i)} for i in items if i["action"] != "keep"]
    tersentuh = {i["target"] for i in items if i["target"]}
    tetap = [a for a in ada if a["id"] not in tersentuh and a not in buang]
    masuk = sum((per_id[i["target"]]["amount"] if i["action"] == "keep" else i["amount"] or NOL for i in items), NOL)
    lain = sum((Decimal(a["amount"]) for a in tetap), NOL)
    id_awal = {c["id"] for c in calon} | {a["id"] for a in ada}
    muat = ji.muat(session, kid, sisi, {d.pihak for d in docs}, {d.akun_kode for d in docs}, calon, {a["id"] for a in buang})
    terpasang = [n for n in (sum((n for t, n, _, _ in b.pasangan if t.id in id_awal), NOL) for b in muat if b.nilai < 0 and b.kind != ji.AWAL) if n]
    masalah = isi["problems"] + telat
    return {
        "file_name": nama_file, "source": asal, "sheet": isi.get("sheet"), "sheets": isi.get("sheets"), "ai": bool(isi.get("ai")), "as_of": sampai, "has_party": isi.get("has_party", True), "complete": lengkap,
        "total": bc._f(masuk), "already_there": bc._f(lain), "already_there_count": len(tetap), "ledger": bc._f(besar), "difference": bc._f(besar - masuk - lain),
        "accounts": [{"code": k, "name": akun[k], "balance": bc._f(v)} for k, v in sorted(saldo.items()) if v],
        "matched_payments": len(terpasang), "matched_amount": bc._f(sum(terpasang, NOL)), "no_name": sum(1 for i in items if not i["party"]),
        "empty": {k: sum(1 for i in items if i["action"] != "keep" and k in _kosong(i)) for k in li.UTAMA},
        "counts": {k: jumlah[k] for k in ("new", "update", "same", "keep", "ask")}, "replaced": sum(1 for i in items if i["action"] == "update" and per_id[i["target"]]["source"] != asal),
        "removed": {"count": len(buang), "amount": bc._f(sum((Decimal(a["amount"]) for a in buang), NOL))}, "reading": isi.get("reading"), "compare": isi.get("compare"), "unclear": isi.get("unclear", 0),
        "problems": masalah[:200], "problem_count": len(masalah),
        "items": [{k: v for k, v in {**i, "amount": None if i["amount"] is None else bc._f(i["amount"]), "review": i.get("review"), "estimated": bool(i.get("estimated"))}.items() if k != "target"} for i in items],
    }


@router.post("/preview", summary="Baca daftar tagihan atau buku besar tanpa menyimpan (Supervisor+)")
async def pratinjau(client_id: UUID = Form(...), side: Sisi = Form(...), file: UploadFile = File(...), sheet: Optional[str] = Form(None), ai: bool = Form(False), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(client_id)
    company_access(u, kid)
    try:
        raw = await isi_file(file)
        akun = await run_in_threadpool(bc._jalankan, lambda s: _semua_akun(s, kid))
        isi = await run_in_threadpool(_baca_file, raw, side, sheet, akun, ai)
    except _Gagal as e:
        return bc._respon_gagal(e)
    except data_ai.AiGagal as e:
        return bc._respon_gagal(_Gagal(str(e), kode="AI_FAILED", status_code=502))
    except TidakTerbaca as e:
        return bc._respon_gagal(_Gagal(str(e), kode="NO_LIST", data={"ai": data_ai.siap()}))

    def aksi(session):
        bc._wajib_klien(kid)
        sampai = _cut_off(session, kid)
        siap = isi if isi["jenis"] == "file" else {**_dari_buku(session, kid, side, isi, akun, sampai), "ai": isi.get("ai")}
        hasil = _pratinjau(session, kid, side, isi["jenis"], siap, sampai, file.filename)
        return {**hasil, "sheets": None if sheet else hasil["sheets"]}
    return await run_in_threadpool(bc._respon, aksi)


NAMA_JURNAL = "Payments in the journals"


def _saldo_per_pihak(akun: Dict[str, str], saldo: Dict[str, Decimal], ada: List[Dict[str, Any]], jurnal: List[Dict[str, Any]], sampai: date) -> List[Dict[str, Any]]:
    """Perusahaan dengan satu akun per pelanggan / vendor: sisa saldo awal tiap akun yang belum dirinci = satu baris untuk pihak itu."""
    hasil = []
    for k, nama in sorted(ji.pihak_dari_akun(akun).items()):
        sisa = saldo[k] - sum((Decimal(a["amount"]) for a in ada if a["account_code"] == k), NOL) - sum((i["amount"] for i in jurnal if i["account"] == k), NOL)
        if sisa >= 1:
            hasil.append({"row": len(jurnal) + len(hasil) + 1, "party": nama, "number": f"OB {sampai.year} {nama}"[:100], "date": sampai, "amount": sisa, "account": k,
                          "notes": "Opening balance of this account. The documents behind it are not listed one by one.", "review": None, "estimated": True})
    return hasil


@router.get("/from-journals", summary="Susun invoice lama dari pembayaran di jurnal, tanpa menyimpan (Supervisor+)")
def dari_jurnal(client_id: UUID = Query(...), side: Sisi = Query(...), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(client_id)
    company_access(u, kid)

    def aksi(session):
        bc._wajib_klien(kid)
        sampai = _cut_off(session, kid)
        docs = _tolak_dokumen_awal(session, kid, side)
        h = li.dari_jurnal(ji.muat(session, kid, side, {d.pihak for d in docs}, {d.akun_kode for d in docs}), sampai, side)
        akun, saldo, _ = _akun(session, kid, side, sampai)
        per_pihak = _saldo_per_pihak(akun, saldo, _yang_ada(session, kid, side), h["items"], sampai)
        h["items"] += per_pihak
        if not h["items"]:
            raise _Gagal(f"No payment in the journals mentions {'an invoice' if side == 'ar' else 'a bill'} from before {sampai:%d %b %Y} that is not listed yet.", kode="NOTHING_FOUND", status_code=409)
        return {**_pratinjau(session, kid, side, "journal", {**h, "problems": []}, sampai, NAMA_JURNAL), "balances": len(per_pihak)}
    return bc._respon(aksi)


@router.get("/summary", summary="Kelengkapan rincian saldo awal: saldo, asal data, yang perlu diperiksa, yang bisa disusun dari jurnal")
def ringkasan(client_id: UUID = Query(...), side: Sisi = Query(...), u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    company_access(u, kid)

    def aksi(session):
        sampai = _cut_off(session, kid)
        docs = _tolak_dokumen_awal(session, kid, side)
        akun, saldo, _ = _akun(session, kid, side, sampai)
        ada = _yang_ada(session, kid, side)
        muat = ji.muat(session, kid, side, {d.pihak for d in docs}, {d.akun_kode for d in docs})
        besar, rinci = sum(saldo.values(), NOL), sum((Decimal(a["amount"]) for a in ada), NOL)
        # Kalau rinciannya sudah pas, tidak ada lagi yang perlu ditambah dari jurnal.
        jurnal = li.dari_jurnal(muat, sampai, side)["items"] if abs(besar - rinci) >= 1 else []
        per_pihak = _saldo_per_pihak(akun, saldo, ada, jurnal, sampai)
        jurnal = jurnal + per_pihak
        return {"as_of": sampai, "ledger": bc._f(besar), "listed": bc._f(rinci), "difference": bc._f(besar - rinci),
                "sources": [{"source": s, "count": sum(1 for a in ada if a["source"] == s), "amount": bc._f(sum((Decimal(a["amount"]) for a in ada if a["source"] == s), NOL))} for s in ("file", "ledger", "journal") if any(a["source"] == s for a in ada)],
                "to_check": len(_perlu_dicek(muat)), "no_name": sum(1 for i in muat if i.kind == ji.AWAL and i.pihak == ji.TANPA_NAMA),
                "from_journals": {"count": len(jurnal), "balances": len(per_pihak), "amount": bc._f(sum((i["amount"] for i in jurnal), NOL))}, "ai": data_ai.siap()}
    return bc._respon(aksi)


Hari = date          # nama lain: di dalam model ini `date` adalah nama isiannya


class BarisAwal(BaseModel):
    party: str = Field("", max_length=200)
    number: str = Field("", max_length=100)
    date: Optional[Hari] = None
    due_date: Optional[Hari] = None
    amount: Optional[Decimal] = Field(None, max_digits=22, decimal_places=2)
    account: str = Field(..., min_length=1, max_length=50)
    notes: str = Field("", max_length=500)
    review: Optional[Literal["overpaid", "no_bill", "old"]] = None
    estimated: bool = False
    same_as: Optional[UUID] = Field(None, description="Jawaban untuk nomor yang mirip: id invoice yang ternyata sama")
    different: bool = Field(False, description="Jawaban untuk nomor yang mirip: memang invoice lain")


BarisAwal.model_rebuild()


class SimpanAwal(BaseModel):
    client_id: UUID
    side: Sisi
    file_name: str = Field(..., max_length=255)
    source: Literal["file", "ledger", "journal"] = "file"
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
        akun, saldo, _ = _akun(session, kid, p.side, sampai)
        ada, impor, items, jawab, terlihat = _yang_ada(session, kid, p.side), str(uuid.uuid4()), [], {}, set()
        for n, i in enumerate(p.items):
            nama, nomor = " ".join(i.party.split()), " ".join(i.number.split())
            nomor = "" if kosong(nomor) else nomor
            if (i.date and i.date > sampai) or (i.amount is not None and not i.amount) or not (nomor or i.date):
                raise _Gagal(f"{nomor or 'A row'} cannot be saved: it needs a number or a date, and the date cannot be after {sampai:%d %b %Y}.")
            if i.account not in akun:
                raise _Gagal(f"Account {i.account} is not a {'receivable' if p.side == 'ar' else 'payable'} account.")
            if nomor and (nama.upper(), nomor.upper(), i.date) in terlihat:
                raise _Gagal(f"{nomor} is listed twice.")
            terlihat.add((nama.upper(), nomor.upper(), i.date))
            items.append({"party": nama, "number": nomor, "date": i.date, "due_date": i.due_date, "amount": i.amount, "account": i.account, "notes": i.notes.strip(), "review": i.review, "estimated": i.estimated})
            if i.same_as or i.different:
                jawab[n] = str(i.same_as) if i.same_as else None
        asli = {a["id"]: a["party"] for a in ada}
        _pihak_dipakai(session, kid, ada)
        total, besar = sum((i["amount"] or NOL for i in items), NOL), sum(saldo.values(), NOL)
        buang = li.rencana(ada, items, p.source, p.source != "journal" and abs(besar - total) < 1, jawab)
        if tanya := [i["number"] for i in items if i["action"] == "ask"]:
            raise _Gagal(f"Choose whether {tanya[0]} is the same as the one already saved.", kode="NEEDS_ANSWER", status_code=409)
        orang = {"u": u.get("id"), "un": bc._nama(u)}
        kolom = lambda i: {"c": kid, "s": p.side, "p": i["party"], "n": i["number"] or "-", "d": i["date"] or sampai, "t": i["due_date"], "a": i["amount"] or NOL, "k": i["account"], "ket": i["notes"] or None, "src": i["source"], "m": _kosong(i),  # noqa: E731
                           "e": i["estimated"], "r": i["review"], "i": impor, "f": p.file_name, **orang}
        if buang:
            session.execute(text("UPDATE finance_opening_items SET deleted_at = now(), deleted_by = :u WHERE id = :id"), [{"id": a["id"], "u": u.get("id")} for a in buang])
        # Id barisnya tetap, sehingga nama, jatuh tempo, dan pasangan yang sudah diatur orang tidak hilang.
        if ubah := [{**kolom(i), "id": i["target"]} for i in items if i["action"] == "update"]:
            session.execute(text("UPDATE finance_opening_items SET party = :p, document_no = :n, document_date = :d, due_date = :t, amount = :a, account_code = :k, notes = coalesce(:ket, notes), source = :src, "
                                 "date_estimated = :e, review = :r, missing = :m, import_id = :i, import_name = :f, edited_at = now(), edited_by = :u WHERE id = :id"), ubah)
        if nama := [{"id": i["target"], "p": i["party"], "u": u.get("id")} for i in items if i["action"] == "keep" and i["party"] and not asli[i["target"]]]:
            session.execute(text("UPDATE finance_opening_items SET party = :p, edited_at = now(), edited_by = :u WHERE id = :id"), nama)
        if baru := [kolom(i) for i in items if i["action"] == "new"]:
            session.execute(text("INSERT INTO finance_opening_items (client_id, side, party, document_no, document_date, due_date, amount, account_code, notes, source, date_estimated, review, missing, import_id, import_name, created_by, created_by_name) "
                                 "VALUES (:c, :s, :p, :n, :d, :t, :a, :k, :ket, :src, :e, :r, :m, :i, :f, :u, :un)"), baru)
        n = Counter(i["action"] for i in items)
        return {"import_id": impor if baru or ubah else None, "created": len(baru), "updated": len(ubah), "unchanged": n["same"], "kept": n["keep"], "named": len(nama), "removed": len(buang)}
    return bc._respon(aksi, "List saved.")


# ---------------- Yang perlu diperiksa ----------------

def _perlu_dicek(items: List[ji.Item]) -> List[ji.Item]:
    """Baris saldo awal yang ditandai saat disusun dan belum selesai, lalu pembayaran di jurnal yang belum punya tagihan (kecuali yang ditetapkan orang)."""
    return [i for i in items if i.sisa and i.tinjau] + [i for i in items if i.kind != ji.AWAL and i.nilai < 0 and i.sisa and not i.tanpa_otomatis]


def _dict_cek(i: ji.Item) -> Dict[str, Any]:
    return {"id": i.id, "kind": i.kind, "number": i.no, "date": i.tanggal, "party": "" if i.pihak == ji.TANPA_NAMA else i.pihak, "amount": bc._f(i.sisa if i.nilai > 0 else -i.sisa),
            "reason": i.tinjau or "no_bill", "origin": i.asal, "notes": i.keterangan or ""}


def _bahan(session, kid: str, sisi: str) -> List[ji.Item]:
    docs = rp._muat_dokumen(session, kid, rp.AR if sisi == "ar" else rp.AP)
    return ji.muat(session, kid, sisi, {d.pihak for d in docs}, {d.akun_kode for d in docs})


MAKS_CEK = 200


def _dict_tagihan(t: ji.Item) -> Dict[str, Any]:
    return {"id": t.id, "number": t.no if t.kind == ji.AWAL else (t.ref or t.no), "date": t.tanggal, "open": bc._f(t.sisa), "party": "" if t.pihak == ji.TANPA_NAMA else t.pihak, "notes": (t.keterangan or "")[:200]}


@router.get("/open-bills", summary="Tagihan yang masih terbuka, untuk dipilih sendiri sebagai pasangan pembayaran")
def tagihan_terbuka(client_id: UUID = Query(...), side: Sisi = Query(...), u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    company_access(u, kid)
    return bc._respon(lambda s: [_dict_tagihan(t) for t in _bahan(s, kid, side) if t.nilai > 0 and t.sisa])


@router.get("/to-check", summary="Baris yang perlu diperiksa orang, terbesar dulu")
def perlu_dicek(client_id: UUID = Query(...), side: Sisi = Query(...), u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    company_access(u, kid)

    def aksi(session):
        semua = _bahan(session, kid, side)
        cek = sorted(_perlu_dicek(semua), key=lambda i: (-i.sisa, i.tanggal, i.id))
        usul = li.usul_nilai_sama([i for i in cek if i.nilai < 0], [t for t in semua if t.nilai > 0])
        hasil = [{**_dict_cek(i), "same_amount": [_dict_tagihan(usul[i.id])] if i.id in usul else []} for i in cek[:MAKS_CEK]]
        return {"items": hasil, "count": len(cek), "amount": bc._f(sum((i.sisa if i.nilai > 0 else -i.sisa for i in cek), NOL)), "ai": data_ai.siap()}
    return bc._respon(aksi)


class SudahDicek(BaseModel):
    client_id: UUID
    side: Sisi
    ids: List[UUID] = Field(..., min_length=1, max_length=500)


@router.post("/checked", summary="Tandai baris sudah diperiksa dan memang benar (Supervisor+)")
def sudah_dicek(p: SudahDicek, u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid, ids = str(p.client_id), [str(i) for i in p.ids]
    company_access(u, kid)

    def aksi(session):
        n = session.execute(text("UPDATE finance_opening_items SET review = NULL, edited_at = now(), edited_by = :u WHERE client_id = :c AND side = :s AND id::text = ANY(:i) AND deleted_at IS NULL AND review IS NOT NULL"),
                            {"c": kid, "s": p.side, "i": ids, "u": u.get("id")}).rowcount
        if not n:
            raise _Gagal("These lines are already checked. Refresh the page.", kode="NOT_FOUND", status_code=404)
        return {"updated": n}
    return bc._respon(aksi, "Marked as checked.")


class MintaSaran(BaseModel):
    client_id: UUID
    side: Sisi


@router.post("/ai-suggestions", summary="Saran AI untuk baris yang belum punya pasangan atau nama; tidak menyimpan apa pun (Supervisor+)")
def saran_ai(p: MintaSaran, u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(p.client_id)
    company_access(u, kid)
    if not data_ai.siap():
        return bc._respon_gagal(_Gagal("AI is not connected on this server.", kode="NO_AI", status_code=409))

    def bahan(session):
        semua = _bahan(session, kid, p.side)
        terbuka = [_dict_tagihan(t) for t in semua if t.nilai > 0 and t.sisa]
        nama = Counter(i.pihak for i in semua if i.pihak != ji.TANPA_NAMA)
        return [_dict_cek(i) for i in _perlu_dicek(semua)], terbuka, [n for n, _ in nama.most_common(data_ai.MAKS_NAMA)]
    try:
        baris, terbuka, nama = bc._jalankan(bahan)          # koneksi database sudah dilepas sebelum menunggu AI
        return sukses(data={"items": data_ai.saran(p.side, baris, terbuka, nama), "read": min(len(baris), data_ai.MAKS_BARIS)}, message="OK")
    except _Gagal as e:
        return bc._respon_gagal(e)
    except data_ai.AiGagal as e:
        return bc._respon_gagal(_Gagal(str(e), kode="AI_FAILED", status_code=502))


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
