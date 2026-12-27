"""
modules/assets_and_equity/asset_import_v1.py
============================================
Fixed Assets > Upload asset list: daftar aset klien (Excel) masuk ke Asset Register sekaligus, TANPA jurnal.

    POST   /api/v1/asset/fixed-assets/import/preview   baca file, pasangkan akun, bandingkan dengan Trial Balance (tidak menyimpan)
    POST   /api/v1/asset/fixed-assets/import           simpan aset baru, perbarui akumulasi aset yang sudah ada
    GET    /api/v1/asset/fixed-assets/import           riwayat upload
    DELETE /api/v1/asset/fixed-assets/import/{id}      batalkan 1 upload (hanya aset yang belum dipakai)

Harga perolehan dan penyusutannya sudah ada di pembukuan (saldo awal / Journal Entry), jadi register hanya diisi rinciannya.
Mengunggah daftar yang diperbarui aman: aset yang sama (nama, tanggal beli, harga) tidak dibuat dua kali, hanya akumulasinya
yang maju, selama aset itu belum disusutkan lewat modul ini.
"""

from __future__ import annotations

import re
import uuid
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from starlette.concurrency import run_in_threadpool

from ..api_response import gagal
from ..auth.v1 import get_current_user_v1
from ..finance import control_accounts
from ..management.clients_v1 import _require_level_v1
from ..transactions import bank_cash_helpers as bc
from ..transactions.sales_import_v1 import MAX_UPLOAD_BYTES
from . import asset_list as al
from . import fixed_assets_v1 as fa

router = APIRouter(prefix="/api/v1/asset/fixed-assets/import", tags=["fixed-assets"])

_Gagal, NOL, FA, CAT = bc._Gagal, fa.NOL, fa.FA, fa.CAT
_digit = lambda v: re.sub(r"\D", "", str(v or ""))


# ------------------------------------------------------------------ akun
def _beban_dari_jurnal(session, kid: str) -> Dict[str, str]:
    """{kode akun akumulasi: kode akun beban} yang paling sering berpasangan (nominal sama) di jurnal klien."""
    hasil: Dict[str, str] = {}
    for akum, beban, _ in session.execute(text("""
        SELECT k.account_code, d.account_code, count(*) FROM financial_transaction_journal_entry_draft_lines k
        JOIN financial_transaction_journal_entry_drafts j ON j.id = k.draft_id AND j.deleted_at IS NULL AND j.management_client_id = :c
        JOIN management_client_coa ak ON ak.client_id = :c AND ak.acc_no = k.account_code AND ak.deleted_at IS NULL AND ak.account_classification = 'ASSET'
        JOIN financial_transaction_journal_entry_draft_lines d ON d.draft_id = k.draft_id AND d.debit = k.credit AND d.deleted_at IS NULL
        JOIN management_client_coa ab ON ab.client_id = :c AND ab.acc_no = d.account_code AND ab.deleted_at IS NULL AND ab.account_classification IN ('EXPENSE', 'COST OF SALES')
        WHERE k.credit > 0 AND k.deleted_at IS NULL AND (ak.account_name ~* 'akum|accum' OR ak.standard_account_code ~* 'accum')
        GROUP BY 1, 2 ORDER BY 3 DESC"""), {"c": kid}).all():
        hasil.setdefault(akum, beban)
    return hasil


def _cari_akun_aset(group: str, jenis: str, akun: List[Any]) -> Any:
    kode = _digit(group) if re.search(r"\d{3}", group) else ""
    if kode:
        for kolom in ("source_acc_no", "acc_no"):
            a = next((a for a in akun if _digit(getattr(a, kolom)) == kode), None)
            if a is not None:
                return a
    nama = " ".join((jenis or group).casefold().split())
    return next((a for a in akun if " ".join((a.account_name or "").casefold().split()) == nama), None)


def _kelompok(session, kid: str, aset: List[Dict[str, Any]], sampai: Optional[date]) -> List[Dict[str, Any]]:
    """Aset per akun di file: akun aset, akumulasi, dan beban yang diusulkan, plus saldonya di Trial Balance."""
    semua = [a for a in fa._peta_akun(session, kid).values() if a.is_active]
    semua.sort(key=lambda a: a.acc_no or "")
    peran = control_accounts.peta(session, kid)["roles"]
    akun_aset = [a for a in semua if a.acc_no in peran["fa_cost"]] or [a for a in semua if a.account_classification == "ASSET"]
    akun_akum = [a for a in semua if a.acc_no in peran["fa_accum"]]
    akun_beban = [a for a in semua if re.search(r"deprec|amorti", a.standard_account_code or "", re.I) and a.account_classification in ("EXPENSE", "COST OF SALES")]
    per_kode, per_id = {a.acc_no: a for a in semua}, {a.id: a for a in semua}
    kategori = {c.asset_coa_id: c for c in session.query(CAT).filter(CAT.client_id == kid, CAT.deleted_at.is_(None)).order_by(CAT.created_at.desc()).all()}
    jurnal = _beban_dari_jurnal(session, kid)
    buku = None
    if sampai:
        from ..financial_statements import fs_store
        buku = fs_store.buat_buku(kid, pakai_cache=True)
    grup: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for a in aset:
        grup[a["group"]].append(a)
    hasil = []
    for g, isi in grup.items():
        jenis = Counter(a["type"] for a in isi).most_common(1)[0][0]
        a = _cari_akun_aset(g, jenis, akun_aset) or _cari_akun_aset(g, jenis, [x for x in semua if x.account_classification == "ASSET"])
        k = kategori.get(a.id) if a is not None else None
        akum = per_id.get(k.accum_coa_id) if k is not None else None
        beban = per_id.get(k.expense_coa_id) if k is not None else None
        if akum is None and a is not None:
            akum = fa._paling_mirip(a, akun_akum) if akun_akum else None
        if beban is None and akum is not None:
            beban = per_kode.get(jurnal.get(akum.acc_no, "")) or (fa._paling_mirip(a, akun_beban) if akun_beban else None)
        hasil.append({
            "key": g, "type": jenis, "count": len(isi), "cost": fa._f(sum((x["cost"] for x in isi), NOL)),
            "accumulated": fa._f(sum((x["accumulated"] for x in isi), NOL)), "depreciable": any(x["accumulated"] or x["life_months"] for x in isi),
            "category": k.name if k is not None else None, "asset_account": fa._akun_ringkas(a), "accum_account": fa._akun_ringkas(akum), "expense_account": fa._akun_ringkas(beban),
            "ledger_cost": round(buku.saldo(a.acc_no, sampai), 2) + 0.0 if buku and a is not None else None,
            "ledger_accumulated": round(-buku.saldo(akum.acc_no, sampai), 2) + 0.0 if buku and akum is not None else None,
            # Nomor akun dan nama jenis di file menunjuk akun yang berbeda: yang dipakai nomor akunnya, pengguna diberi tahu.
            "name_mismatch": sum(1 for x in isi if a is not None and x["type"] and (b := _cari_akun_aset("", x["type"], akun_aset)) is not None and b.id != a.id),
        })
    return sorted(hasil, key=lambda x: -x["cost"])


# ------------------------------------------------------------------ aset yang sudah ada
def _yang_ada(session, kid: str) -> Dict[Any, List[Any]]:
    ada: Dict[Any, List[Any]] = defaultdict(list)
    for r in session.query(FA).filter(FA.client_id == kid, FA.deleted_at.is_(None)).order_by(FA.asset_code).all():
        ada[al.kunci(r.name, r.purchase_date, r.cost)].append(r)
    return ada


def _terkunci(session, kid: str) -> set:
    """Aset yang nilainya sudah dipakai modul ini (jurnal, batch penyusutan, disposal): akumulasinya tidak boleh ditimpa."""
    return {str(i) for (i,) in session.execute(text("""
        SELECT asset_id FROM asset_fixed_asset_journals WHERE client_id = :c AND asset_id IS NOT NULL AND status = 'posted'
        UNION SELECT l.asset_id FROM asset_fixed_asset_depreciation_lines l JOIN asset_fixed_asset_depreciation_runs r ON r.id = l.run_id
              WHERE r.client_id = :c AND r.deleted_at IS NULL AND r.status <> 'reversed'
        UNION SELECT asset_id FROM asset_fixed_asset_disposals WHERE client_id = :c AND deleted_at IS NULL"""), {"c": kid}).all()}


def _tindakan(r: Any, akumulasi: Decimal, sampai: date, terkunci: set) -> str:
    if str(r.id) in terkunci or r.status == "disposed" or r.is_draft or (r.opening_accumulated_date and r.opening_accumulated_date > sampai):
        return "keep"
    sama = fa._dec(r.opening_accumulated_depreciation) == fa._dec(akumulasi) and r.opening_accumulated_date == sampai
    return "same" if sama else "update"


# ------------------------------------------------------------------ endpoint
@router.post("/preview", summary="Baca daftar aset dari Excel tanpa menyimpan (Supervisor+)")
async def pratinjau(client_id: UUID = Form(...), file: UploadFile = File(...), sheet: Optional[str] = Form(None), as_of: Optional[date] = Form(None),
                    _u: Dict[str, Any] = Depends(_require_level_v1(fa.LEVEL_INPUT))):
    kid, nama = str(client_id), file.filename or "file.xlsx"
    if not nama.lower().endswith((".xlsx", ".xlsm")):
        return gagal(message="Upload an Excel file (.xlsx). An .xls file must be saved as .xlsx first.", status_code=422, errors={"code": "INVALID_FILE"})
    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        return gagal(message=f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.", status_code=413, errors={"code": "FILE_TOO_LARGE"})
    try:
        isi = await run_in_threadpool(al.baca, raw, sheet)
    except al.TidakTerbaca as e:
        return gagal(message=str(e), status_code=422, errors={"code": "NO_ASSET_LIST"})

    def aksi(session):
        bc._wajib_klien(kid)
        sampai = as_of or isi["accumulated_to"]
        ada, terkunci = _yang_ada(session, kid), _terkunci(session, kid)
        jumlah: Counter = Counter()
        for a in isi["assets"]:
            sisa = ada.get(al.kunci(a["name"], a["purchase_date"], a["cost"]))
            a["action"] = _tindakan(sisa.pop(0), a["accumulated"], sampai or date.today(), terkunci) if sisa else "new"
            jumlah[a["action"]] += 1
        return {
            "file_name": nama, "sheet": isi["sheet"], "sheets": isi["sheets"] if not sheet else None, "as_of": sampai,
            "as_of_detected": isi["accumulated_to"] is not None, "has_accumulated": isi["has_accumulated"],
            "groups": _kelompok(session, kid, isi["assets"], sampai), "problems": isi["problems"][:200], "problem_count": len(isi["problems"]),
            "counts": {k: jumlah[k] for k in ("new", "update", "same", "keep")}, "not_in_file": sum(len(v) for v in ada.values()),
            "assets": [{**a, "cost": fa._f(a["cost"]), "residual": fa._f(a["residual"]), "accumulated": fa._f(a["accumulated"])} for a in isi["assets"]],
        }
    return await run_in_threadpool(fa._respon, aksi)


class BarisAset(BaseModel):
    code: str = Field("", max_length=50)
    name: str = Field(..., min_length=1, max_length=255)
    group: str = Field(..., max_length=200)
    location: str = Field("", max_length=255)
    purchase_date: date
    start_date: date
    life_months: Optional[int] = Field(None, gt=0, le=1200)
    cost: Decimal = Field(..., gt=0, max_digits=22, decimal_places=2)
    residual: Decimal = Field(NOL, ge=0, max_digits=22, decimal_places=2)
    accumulated: Decimal = Field(NOL, ge=0, max_digits=22, decimal_places=2)


class AkunKelompok(BaseModel):
    asset_coa_id: UUID
    accum_coa_id: Optional[UUID] = None
    expense_coa_id: Optional[UUID] = None


class SimpanRequest(BaseModel):
    client_id: UUID
    file_name: str = Field(..., max_length=255)
    as_of: date
    accounts: Dict[str, AkunKelompok]
    assets: List[BarisAset] = Field(..., min_length=1, max_length=al.MAKS_BARIS)


def _kategori(session, kid: str, p: AkunKelompok, isi: List[BarisAset], user: Dict[str, Any]) -> Any:
    """Kategori untuk satu akun aset: pakai yang sudah ada (akun kosongnya dilengkapi), atau buat baru."""
    aset = bc._akun(session, kid, str(p.asset_coa_id))
    if (aset.account_classification or "").upper() != "ASSET":
        raise _Gagal(f"{aset.account_name} is not an asset account.")
    akum, beban = fa._akun_opsional(session, kid, p.accum_coa_id), fa._akun_opsional(session, kid, p.expense_coa_id)
    umur = Counter(a.life_months for a in isi if a.life_months).most_common(1)
    if umur and (akum is None or beban is None):
        raise _Gagal(f"Choose the accumulated depreciation and expense accounts for {aset.account_name}.")
    k = session.query(CAT).filter(CAT.client_id == kid, CAT.deleted_at.is_(None), CAT.asset_coa_id == aset.id).order_by(CAT.created_at).first()
    if k is not None:
        k.accum_coa_id = k.accum_coa_id or (akum.id if akum is not None else None)
        k.expense_coa_id = k.expense_coa_id or (beban.id if beban is not None else None)
        if umur and not k.is_depreciable:
            k.is_depreciable, k.depreciation_method, k.useful_life_months = True, "straight_line", umur[0][0]
        return k
    nama = re.sub(r"^\s*(aset tetap|fixed assets?)\s*[-:]?\s*", "", aset.account_name.strip(), flags=re.I).strip() or aset.account_name.strip()
    if session.query(CAT.id).filter(CAT.client_id == kid, CAT.deleted_at.is_(None), func.upper(CAT.name) == nama.upper()).first():
        nama = f"{nama[:130]} ({aset.acc_no})"
    k = CAT(client_id=kid, name=nama[:150], is_depreciable=bool(umur), depreciation_method="straight_line" if umur else "none",
            useful_life_months=umur[0][0] if umur else None, residual_rate=0, asset_coa_id=aset.id, accum_coa_id=akum.id if akum is not None else None,
            expense_coa_id=beban.id if beban is not None else None, description="Created from an uploaded asset list", created_by=user.get("id"))
    session.add(k)
    session.flush()
    return k


def simpan(session, kid: str, p: SimpanRequest, user: Dict[str, Any]) -> Dict[str, Any]:
    if p.as_of > fa._akhir_bulan(date.today()):
        raise _Gagal("The accumulated depreciation date cannot be in the future.")
    per_grup: Dict[str, List[BarisAset]] = defaultdict(list)
    for a in p.assets:
        if a.accumulated > a.cost - a.residual:
            raise _Gagal(f"Accumulated depreciation of {a.name} is higher than its price.")
        per_grup[a.group].append(a)
    if kurang := [g for g in per_grup if g not in p.accounts]:
        raise _Gagal(f"Choose the asset account for {', '.join(kurang[:5])}.")
    ada, terkunci = _yang_ada(session, kid), _terkunci(session, kid)
    baru: List[BarisAset] = []
    hitung: Counter = Counter()
    for a in p.assets:
        sisa = ada.get(al.kunci(a.name, a.purchase_date, a.cost))
        if not sisa:
            baru.append(a)
            continue
        r = sisa.pop(0)
        t = _tindakan(r, a.accumulated, p.as_of, terkunci)
        hitung[t] += 1
        if t == "update":
            r.opening_accumulated_depreciation, r.opening_accumulated_date = a.accumulated, p.as_of
            r.updated_at, r.edited_by = fa._sekarang(), user.get("id")
    kategori = {g: _kategori(session, kid, p.accounts[g], isi, user) for g, isi in per_grup.items() if any(a.group == g for a in baru)}
    kode = al.kode_unik([a.code for a in baru], {k for (k,) in session.query(FA.asset_code).filter(FA.client_id == kid, FA.deleted_at.is_(None)).all()})
    impor = str(uuid.uuid4())
    beda = lambda pilih, bawaan: str(pilih) if pilih and str(pilih) != str(bawaan or "") else None
    for a, no in zip(baru, kode):
        k, akun = kategori[a.group], p.accounts[a.group]
        session.add(FA(
            client_id=kid, asset_code=no, name=" ".join(a.name.split()), category_id=k.id, category=k.name, location=fa._teks(a.location),
            purchase_date=a.purchase_date, depreciation_start_date=max(a.start_date, a.purchase_date), cost=a.cost, residual_value=a.residual,
            useful_life_months=a.life_months if a.life_months != k.useful_life_months else None, useful_life_years=a.life_months // 12 if a.life_months else None,
            depreciation_method="none" if not a.life_months and k.is_depreciable else None, status="active", is_draft=False,
            opening_accumulated_depreciation=a.accumulated, opening_accumulated_date=p.as_of, import_id=impor, import_name=p.file_name,
            accum_coa_id=beda(akun.accum_coa_id, k.accum_coa_id), expense_coa_id=beda(akun.expense_coa_id, k.expense_coa_id),
            created_by=user.get("id"), created_by_name=fa._nama(user)))
    session.flush()
    return {"import_id": impor if baru else None, "created": len(baru), "updated": hitung["update"], "unchanged": hitung["same"], "kept": hitung["keep"], "as_of": p.as_of}


@router.post("", summary="Simpan daftar aset ke Asset Register tanpa jurnal (Supervisor+)")
def simpan_daftar(payload: SimpanRequest, u: Dict[str, Any] = Depends(_require_level_v1(fa.LEVEL_INPUT))):
    kid = str(payload.client_id)

    def aksi(session):
        bc._wajib_klien(kid)
        fa._kunci_klien(session, kid)
        return simpan(session, kid, payload, u)
    return fa._respon(aksi, "Asset list saved.")


@router.get("", summary="Riwayat upload daftar aset")
def riwayat(client_id: UUID = Query(...), _u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid = str(client_id)
    return fa._respon(lambda s: [
        {"id": i, "file_name": n, "assets": jml, "cost": fa._f(c), "created_at": t, "created_by_name": o}
        for i, n, jml, c, t, o in s.query(FA.import_id, func.max(FA.import_name), func.count(FA.id), func.sum(FA.cost), func.min(FA.created_at), func.max(FA.created_by_name))
        .filter(FA.client_id == kid, FA.deleted_at.is_(None), FA.import_id.isnot(None)).group_by(FA.import_id).order_by(func.min(FA.created_at).desc()).limit(20).all()])


@router.delete("/{import_id}", summary="Batalkan 1 upload: hapus aset yang dibuatnya (Supervisor+)")
def batalkan(import_id: UUID, client_id: UUID = Query(...), u: Dict[str, Any] = Depends(_require_level_v1(fa.LEVEL_INPUT))):
    kid = str(client_id)

    def aksi(session):
        fa._kunci_klien(session, kid)
        aset = session.query(FA).filter(FA.client_id == kid, FA.import_id == str(import_id), FA.deleted_at.is_(None)).all()
        if not aset:
            raise _Gagal("This upload was not found or is already removed.", kode="NOT_FOUND", status_code=404)
        if n := len({str(a.id) for a in aset} & _terkunci(session, kid)):
            raise _Gagal(f"{n} asset(s) from this upload already have depreciation, a journal, or a disposal. Reverse those first.", kode="CONFLICT", status_code=409)
        for a in aset:
            a.deleted_at, a.deleted_by = fa._sekarang(), u.get("id")
        return {"removed": len(aset)}
    return fa._respon(aksi, "Upload removed from the Asset Register.")
