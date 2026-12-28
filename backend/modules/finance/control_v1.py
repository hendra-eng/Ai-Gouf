"""
modules/finance/control_v1.py
===============================
/api/v1/finance/control/...

    GET  /accounts            akun kontrol AR, AP, Fixed Assets, Inventory + usulan aplikasi
    PUT  /accounts            simpan pilihan (Manager+)
    GET  /status              ringkasan empat modul vs Trial Balance per tanggal
    GET  /fixed-assets        register aset vs akun aset tetap
    GET  /inventory           kartu stok vs akun persediaan
    GET  /parties             nama di AR / AP, nama yang sudah digabung, dan usulan gabung
    PUT  /parties/merge       gabungkan beberapa nama menjadi satu (Supervisor+)
    POST /parties/split       batalkan gabungan satu nama (Supervisor+)
    POST /parties/not-same    tolak usulan gabung (Supervisor+)
    PUT  /items               nama / jatuh tempo untuk baris jurnal (Supervisor+)
    PUT  /items/match         pasangkan 1 pembayaran jurnal dengan tagihannya (Supervisor+)
    PUT  /items/apply         pakai beberapa saran (pasangan atau nama) sekaligus (Supervisor+)
    GET  /names/files         file import yang jurnalnya belum punya nama
    POST /names/read          baca ulang file aslinya dan lengkapi namanya (Supervisor+)

Tidak ada endpoint di sini yang mengubah jurnal, nilai, atau saldo.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

import db_client as dbc
from ..auth.v1 import get_current_user_v1
from ..management.clients_v1 import _require_level_v1
from ..transactions import bank_cash_helpers as bc
from ..transactions.je_controls import company_access
from . import control_accounts, control_check, journal_items as ji, journal_names, receivables_payables_v1 as rp

router = APIRouter(prefix="/api/v1/finance/control", tags=["finance-control-v1"])
Sisi = Literal["ar", "ap"]
_SUPERVISOR = _require_level_v1(bc.LEVEL_INPUT)
_MANAGER = _require_level_v1(bc.LEVEL_POST)


def _sisi(s: str) -> rp.Sisi:
    return rp.AR if s == "ar" else rp.AP


# ---------------- Akun kontrol & status ----------------

class AccountsIn(BaseModel):
    client_id: UUID
    roles: Dict[str, Optional[Literal["ar", "ap", "fa_cost", "fa_accum", "inventory"]]] = Field(..., max_length=5000)


@router.get("/accounts", summary="Akun kontrol per modul + usulan aplikasi")
def ambil_akun(client_id: UUID = Query(...), as_of: Optional[date] = Query(None), u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    company_access(u, kid)

    def aksi(session):
        from ..financial_statements import fs_store
        d = control_accounts.baca(session, kid)
        buku, per = fs_store.buat_buku(kid, pakai_cache=True), as_of or date.today()
        for a in d["accounts"]:
            a["balance"] = round(buku.saldo(a["account_code"], per) * (1 if a["account_classification"] == "ASSET" else -1), 2) + 0.0
        return d
    return bc._respon(aksi)


@router.put("/accounts", summary="Simpan akun kontrol (Manager+)")
def simpan_akun(p: AccountsIn, u: Dict[str, Any] = Depends(_MANAGER)):
    kid = str(p.client_id)
    company_access(u, kid)

    def aksi(session):
        control_accounts.simpan(session, kid, p.roles, u)
        return control_accounts.baca(session, kid)
    return bc._respon(aksi, "Control accounts saved.")


@router.get("/status", summary="AR, AP, Fixed Assets, Inventory dibandingkan dengan Trial Balance")
def status(client_id: UUID = Query(...), as_of: Optional[date] = Query(None), u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    company_access(u, kid)
    return bc._respon(lambda s: control_check.semua(s, kid, as_of or date.today()))


@router.get("/fixed-assets", summary="Register aset vs akun aset tetap di Trial Balance")
def cek_aset(client_id: UUID = Query(...), as_of: Optional[date] = Query(None), detail: bool = Query(False), u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    company_access(u, kid)
    return bc._respon(lambda s: control_check.periksa_aset(s, kid, as_of or date.today(), detail))


@router.get("/inventory", summary="Nilai stok vs akun persediaan di Trial Balance")
def cek_stok(client_id: UUID = Query(...), as_of: Optional[date] = Query(None), detail: bool = Query(False), u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    company_access(u, kid)
    return bc._respon(lambda s: control_check.periksa_stok(s, kid, as_of or date.today(), detail))


# ---------------- Nama vendor / customer ----------------

class MergeIn(BaseModel):
    client_id: UUID
    side: Sisi
    names: List[str] = Field(..., min_length=1, max_length=200)
    party: str = Field(..., min_length=1, max_length=255)


class NameIn(BaseModel):
    client_id: UUID
    side: Sisi
    name: str = Field(..., min_length=1, max_length=255)


class NotSameIn(BaseModel):
    client_id: UUID
    side: Sisi
    names: List[str] = Field(..., min_length=2, max_length=2)


def _pihak(session, kid: str, sisi: str) -> Dict[str, Any]:
    hitung: Counter = Counter()
    saldo: Dict[str, Any] = {}
    for d in rp.muat_lengkap(session, kid, _sisi(sisi)):
        hitung[d.pihak] += 1
        saldo[d.pihak] = saldo.get(d.pihak, bc.NOL) + d.sisa(date.today())
    beda = {(r[0], r[1]) for r in session.execute(text(
        "SELECT name_a, name_b FROM finance_party_not_same WHERE client_id = :c AND side = :s"), {"c": kid, "s": sisi}).all()}
    return {
        "parties": [{"name": n, "documents": c, "balance": bc._f(saldo[n])} for n, c in sorted(hitung.items())],
        "merged": [{"name": a, "party": p} for a, p in sorted(ji.alias(session, kid, sisi).items(), key=lambda x: (x[1], x[0]))],
        "suggestions": ji.usul_gabung(dict(hitung), beda),
    }


@router.get("/parties", summary="Nama di AR / AP, gabungan yang sudah ada, dan usulan gabung")
def daftar_nama(client_id: UUID = Query(...), side: Sisi = Query(...), u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    company_access(u, kid)
    return bc._respon(lambda s: _pihak(s, kid, side))


@router.put("/parties/merge", summary="Gabungkan nama yang ejaannya berbeda (Supervisor+)")
def gabung(p: MergeIn, u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid, utama = str(p.client_id), ji.norm(p.party)
    company_access(u, kid)
    nama = sorted({ji.norm(n) for n in p.names} - {"", utama})

    def aksi(session):
        if not utama or not nama or ji.TANPA_NAMA in (utama, *nama):
            raise bc._Gagal("Choose at least two different names.")
        k = {"c": kid, "s": p.side, "p": utama, "u": u.get("id"), "n": bc._nama(u)}
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"party-alias:{kid}"})
        session.execute(text("DELETE FROM finance_party_aliases WHERE client_id = :c AND side = :s AND alias = :p"), k)
        # Nama yang sudah lebih dulu digabung ke salah satu nama ini ikut pindah, supaya tidak ada rantai.
        session.execute(text("UPDATE finance_party_aliases SET party = :p WHERE client_id = :c AND side = :s AND party = ANY(:l)"), {**k, "l": nama})
        session.execute(text("INSERT INTO finance_party_aliases (client_id, side, alias, party, created_by, created_by_name) VALUES (:c, :s, :a, :p, :u, :n) "
                             "ON CONFLICT (client_id, side, alias) DO UPDATE SET party = EXCLUDED.party, created_at = now(), created_by = EXCLUDED.created_by, "
                             "created_by_name = EXCLUDED.created_by_name"), [{**k, "a": n} for n in nama])
        return _pihak(session, kid, p.side)
    return bc._respon(aksi, f"{len(nama)} name{'s' if len(nama) != 1 else ''} combined into {utama}.")


@router.post("/parties/split", summary="Pisahkan lagi satu nama dari gabungannya (Supervisor+)")
def pisah(p: NameIn, u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(p.client_id)
    company_access(u, kid)

    def aksi(session):
        n = session.execute(text("DELETE FROM finance_party_aliases WHERE client_id = :c AND side = :s AND alias = :a"),
                            {"c": kid, "s": p.side, "a": ji.norm(p.name)}).rowcount
        if not n:
            raise bc._Gagal("This name is not combined with another name.", kode="NOT_FOUND", status_code=404)
        return _pihak(session, kid, p.side)
    return bc._respon(aksi, "Names separated.")


@router.post("/parties/not-same", summary="Tolak usulan gabung: dua nama ini memang berbeda (Supervisor+)")
def bukan_sama(p: NotSameIn, u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(p.client_id)
    company_access(u, kid)
    a, b = sorted(ji.norm(n) for n in p.names)

    def aksi(session):
        if a == b or not a:
            raise bc._Gagal("Choose two different names.")
        session.execute(text("INSERT INTO finance_party_not_same (client_id, side, name_a, name_b, created_by) VALUES (:c, :s, :a, :b, :u) ON CONFLICT DO NOTHING"),
                        {"c": kid, "s": p.side, "a": a, "b": b, "u": u.get("id")})
        return _pihak(session, kid, p.side)
    return bc._respon(aksi, "Kept as different names.")


# ---------------- Baris jurnal ----------------

class ItemsIn(BaseModel):
    client_id: UUID
    side: Sisi
    ids: List[UUID] = Field(..., min_length=1, max_length=2000)
    party: Optional[str] = Field(None, max_length=200)
    due_date: Optional[date] = None
    due_days: Optional[int] = Field(None, ge=0, le=3650, description="Jatuh tempo = tanggal jurnal + sekian hari")
    clear_due_date: bool = False


class MatchIn(BaseModel):
    client_id: UUID
    side: Sisi
    payment_id: UUID
    bill_id: Optional[UUID] = None
    mode: Literal["bill", "auto", "none"] = "bill"      # none = biarkan belum terpasang


def _item(session, kid: str, sisi: str) -> Dict[str, ji.Item]:
    docs = rp._muat_dokumen(session, kid, _sisi(sisi))
    return {i.id: i for i in ji.muat(session, kid, sisi, {d.pihak for d in docs}, {d.akun_kode for d in docs})}


def _tulis(session, kid: str, i: ji.Item, u: Dict[str, Any], **kolom: Any) -> None:
    nama = list(kolom)
    session.execute(text(
        f"INSERT INTO finance_journal_items (source_kind, line_id, client_id, {', '.join(nama)}, edited_by, edited_by_name) "
        f"VALUES (:k, :l, :c, {', '.join(':' + n for n in nama)}, :u, :un) ON CONFLICT (source_kind, line_id) DO UPDATE SET "
        f"{', '.join(f'{n} = EXCLUDED.{n}' for n in nama)}, edited_at = now(), edited_by = EXCLUDED.edited_by, edited_by_name = EXCLUDED.edited_by_name"),
        {"k": i.kind, "l": i.id, "c": kid, "u": u.get("id"), "un": bc._nama(u), **kolom})


@router.put("/items", summary="Nama atau jatuh tempo untuk baris jurnal di AR / AP (Supervisor+)")
def ubah_item(p: ItemsIn, u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(p.client_id)
    company_access(u, kid)

    def aksi(session):
        ada = _item(session, kid, p.side)
        pilih = [ada[str(i)] for i in p.ids if str(i) in ada]
        if not pilih:
            raise bc._Gagal("These journal lines are no longer available. Refresh the page.", kode="NOT_FOUND", status_code=404)
        nama = ji.norm(p.party) if p.party is not None else None
        if p.party is not None and not nama:
            raise bc._Gagal("Enter a name.")
        if nama is None and p.due_date is None and p.due_days is None and not p.clear_due_date:
            raise bc._Gagal("Nothing to change.")
        for i in pilih:
            kolom: Dict[str, Any] = {}
            if nama is not None:
                kolom["party"] = nama
            if p.clear_due_date:
                kolom["due_date"] = None
            elif p.due_date or p.due_days is not None:
                tempo = p.due_date or i.tanggal + timedelta(days=p.due_days or 0)
                if tempo < i.tanggal:
                    raise bc._Gagal(f"The due date of {i.no} cannot be earlier than its journal date ({i.tanggal:%d %b %Y}).")
                if i.nilai > 0:
                    kolom["due_date"] = tempo
            if kolom:
                _tulis(session, kid, i, u, **kolom)
        return {"updated": len(pilih)}
    return bc._respon(aksi, "Saved.")


def _pasang(session, kid: str, bayar: Optional[ji.Item], tagih: Optional[ji.Item], u: Dict[str, Any]) -> None:
    if bayar is None or bayar.nilai >= 0:
        raise bc._Gagal("This payment is no longer available. Refresh the page.", kode="NOT_FOUND", status_code=404)
    if tagih is None or tagih.nilai <= 0:
        raise bc._Gagal("Choose the bill this payment belongs to.")
    tanpa = [i for i in (tagih, bayar) if i.pihak == ji.TANPA_NAMA]
    if len(tanpa) == 1:          # yang belum bernama ikut nama pasangannya, supaya orang tidak perlu mengisinya dulu
        nama = next(i.pihak for i in (tagih, bayar) if i.pihak != ji.TANPA_NAMA)
        _tulis(session, kid, tanpa[0], u, party=nama)
        tanpa[0].pihak = nama
    elif tagih.pihak != bayar.pihak:
        raise bc._Gagal(f"The payment is for {bayar.pihak}, but the bill belongs to {tagih.pihak}. Combine the names first if they are the same.")
    _tulis(session, kid, bayar, u, match_line_id=tagih.id, no_auto_match=False)


class SaranIn(BaseModel):
    id: UUID
    bill_id: Optional[UUID] = None
    party: Optional[str] = Field(None, max_length=200)


class ApplyIn(BaseModel):
    client_id: UUID
    side: Sisi
    items: List[SaranIn] = Field(..., min_length=1, max_length=200)


@router.put("/items/apply", summary="Pakai beberapa saran sekaligus; yang tidak bisa dipakai dilaporkan beserta alasannya (Supervisor+)")
def pakai_saran(p: ApplyIn, u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(p.client_id)
    company_access(u, kid)

    def aksi(session):
        ada, gagal = _item(session, kid, p.side), []
        for s in p.items:
            i = ada.get(str(s.id))
            try:
                if s.bill_id:
                    _pasang(session, kid, i, ada.get(str(s.bill_id)), u)
                elif i is None or not ji.norm(s.party):
                    raise bc._Gagal("This line is no longer available. Refresh the page.")
                else:
                    _tulis(session, kid, i, u, party=ji.norm(s.party))
                    i.pihak = ji.norm(s.party)
            except bc._Gagal as e:
                gagal.append({"id": str(s.id), "number": i.no if i else "", "reason": e.message})
        return {"used": len(p.items) - len(gagal), "failed": gagal}
    return bc._respon(aksi, "Saved.")


@router.put("/items/match", summary="Pasangkan 1 pembayaran jurnal dengan tagihannya (Supervisor+)")
def pasangkan_item(p: MatchIn, u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(p.client_id)
    company_access(u, kid)

    def aksi(session):
        ada = _item(session, kid, p.side)
        bayar, tagih = ada.get(str(p.payment_id)), ada.get(str(p.bill_id)) if p.bill_id else None
        if p.mode == "bill":
            _pasang(session, kid, bayar, tagih, u)
        elif bayar is None or bayar.nilai >= 0:
            raise bc._Gagal("This payment is no longer available. Refresh the page.", kode="NOT_FOUND", status_code=404)
        else:
            _tulis(session, kid, bayar, u, match_line_id=None, no_auto_match=p.mode == "none")
        return {"updated": 1}
    return bc._respon(aksi, "Payment matched." if p.mode == "bill" else "Saved.")


# ---------------- Nama dari file asli ----------------

@router.get("/names/files", summary="File import yang jurnalnya belum punya nama vendor / customer")
def file_nama(client_id: UUID = Query(...), u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    company_access(u, kid)
    return bc._respon(lambda s: journal_names.daftar_file(s, kid))


@router.post("/names/read", summary="Lengkapi nama dari file aslinya (Supervisor+)")
async def baca_nama(client_id: UUID = Form(...), file: Optional[UploadFile] = File(None), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    kid = str(client_id)
    company_access(u, kid)
    isi = await file.read() if file is not None else None
    if isi and len(isi) > 25 * 1024 * 1024:
        return bc._respon_gagal(bc._Gagal("The file is larger than 25 MB."))

    def aksi(session):
        if isi:
            try:
                return {**journal_names.terapkan(session, kid, isi, file.filename or "file.xlsx", u), "missing_files": [], "failed_files": []}
            except ValueError as e:
                raise bc._Gagal(str(e))
        return journal_names.baca_semua_file(session, kid, u)
    return await run_in_threadpool(bc._respon, aksi, "Names read from the file.")
