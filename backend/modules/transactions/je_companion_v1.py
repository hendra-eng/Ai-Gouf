"""
modules/transactions/je_companion_v1.py
=======================================
Sheet COA dan TB dari file Journal Entry -> /api/v1/transactions/journal-entries/source-files/{id}/companion...

    GET  .../companion                  akun baru, saldo awal, dan hasil pencocokan dengan Trial Balance di file
    POST .../companion/match-accounts   pasangkan akun yang kodenya hanya beda penulisan (1-10006 = 110006) (Supervisor ke atas)
    POST .../companion/accounts         tambahkan akun dari sheet COA yang belum ada (Supervisor ke atas)
    POST .../companion/opening-balance  buat dan post saldo awal dari kolom Beginning Balance (Supervisor ke atas)

Isi sheet disimpan sekali di mapping_rules["companion"] file sumbernya; file yang di-upload sebelum fitur ini ada dibaca lagi dari
salinannya di Documents. Semua pencocokan dihitung saat dibuka, jadi selalu mengikuti jurnal terbaru.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, text

import db_client as dbc
from .. import document_files
from ..api_response import gagal, sukses
from ..auth.v1 import get_current_user_v1
from ..financial_statements import coa_guess
from ..logging_config import get_module_logger
from ..management import opening_balance_v1 as ob
from ..management.clients_v1 import _require_level_v1
from . import je_companion as jc
from .final_access import source_access, source_operation

logger = get_module_logger("je_companion_v1")
router = APIRouter(prefix="/api/v1/transactions/journal-entries", tags=["transactions-journal-entry-companion-v1"])

F, R = dbc.JournalEntrySourceFile, dbc.JournalEntrySourceRow
D, L = dbc.JournalEntryDraft, dbc.JournalEntryDraftLine
NOL = Decimal(0)
LEVEL_UBAH = 3
KOSONG = {"coa": None, "tb": None}


def baca_aman(content: bytes, filename: str) -> Dict[str, Any]:
    """Isi sheet COA dan TB. Gagal membaca tidak pernah menggagalkan upload jurnalnya."""
    nama = filename.lower()
    try:
        if nama.endswith(".xls") and content.lstrip()[:1] != b"<":
            from .journal_entry_import_v1 import _pastikan_xlsx
            content, nama = _pastikan_xlsx(content), nama + "x"
        return jc.baca(content) if nama.endswith((".xlsx", ".xlsm")) else dict(KOSONG)
    except Exception as e:  # noqa: BLE001
        logger.warning("Sheet COA / TB di %s tidak terbaca: %s", filename, e)
        return dict(KOSONG)


def _isi(session, f: Any) -> Dict[str, Any]:
    aturan = dict(f.mapping_rules or {})
    if aturan.get("companion") is not None:
        return aturan["companion"]
    isi = None
    X = dbc.DocumentRow
    for d in session.query(X).filter(X.client_id == f.management_client_id, X.name == (f.file_name or "")[:200], X.file_path.isnot(None)).order_by(X.created_at.desc()).all():
        p = Path(d.file_path)
        if p.is_file() and document_files.BASE_DIR.resolve() in p.resolve().parents:
            isi = baca_aman(p.read_bytes(), f.file_name or "")
            break
    if isi is None:
        return dict(KOSONG)   # salinannya tidak ada: jangan disimpan, supaya bisa dicoba lagi
    f.mapping_rules = {**aturan, "companion": isi}
    session.commit()
    return isi


_BERJALAN = ("current period earnings", "current year earnings", "laba tahun berjalan", "laba periode berjalan", "laba berjalan", "laba rugi tahun berjalan")


def _akun(kid: str) -> Tuple[Dict[str, Dict[str, Any]], List[str], Optional[str], Dict[str, str]]:
    """(kode huruf kecil -> {acc_no, name, klas, id}, akun laba berjalan, akun laba ditahan, acc_no -> id). Kode lama dan pemetaan
    yang pernah disimpan di Match Accounts ikut dikenali."""
    C = dbc.ManagementClientCoa
    with dbc.SessionLocal() as s:
        rows = s.query(C).filter(C.client_id == kid, C.deleted_at.is_(None)).order_by(C.acc_no).all()
        peta: Dict[str, Dict[str, Any]] = {}
        berjalan: List[str] = []   # bisa lebih dari satu: akun bawaan ZAFEB dan akun klien sendiri
        ditahan = None
        for utama in (False, True):   # acc_no menang atas kode lama yang kebetulan sama
            for c in rows:
                k = str((c.acc_no if utama else c.source_acc_no) or "").strip().lower()
                if k:
                    peta[k] = dict(acc_no=str(c.acc_no), name=c.account_name or "", klas=(c.account_classification or "").upper(), id=str(c.id))
        for c in rows:
            std = (c.standard_account_code or "").strip().lower() or coa_guess.tebak(
                dict(standard_account_code=None, account_classification=c.account_classification, account_name=c.account_name, acc_no=c.acc_no)) or ""
            if std == "std_equity_current_period_earnings" or jc.norm(c.account_name) in _BERJALAN:
                berjalan.append(str(c.acc_no))
            elif std == "std_equity_retained_earnings":
                ditahan = ditahan or str(c.acc_no)
    for k, v in dbc.peta_alias_coa(kid).items():
        t = peta.get(str(v["acc_no"]).lower())
        if t and k not in peta:
            peta[k] = t
    return peta, berjalan, ditahan, {v["acc_no"]: v["id"] for v in peta.values()}


def _akhir_bulan(t: date) -> date:
    return (t.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _saldo_aplikasi(session, kid: str, sampai: date, peta: Dict[str, Dict[str, Any]]) -> Tuple[Dict[str, Decimal], int]:
    """(acc_no -> debit - kredit s.d. `sampai`, jumlah jurnal yang belum diposting). Jurnal yang belum diposting ikut dihitung, supaya
    hasil upload bisa dicocokkan sebelum diposting. Akun laba rugi: hanya tahun berjalan, tanpa jurnal penutup."""
    awal = date(sampai.year, 1, 1)
    saldo: Dict[str, Decimal] = defaultdict(lambda: NOL)

    def tambah(kode: Any, tgl: date, n: Any) -> None:
        a = peta.get(str(kode or "").strip().lower())
        if a is None or a["klas"] in jc.NERACA or tgl >= awal:
            saldo[a["acc_no"] if a else str(kode)] += Decimal(str(n or 0))

    for kode, lama, tutup, n in session.execute(text(
        "SELECT account_code, entry_date < :a, coalesce(is_closing, false), sum(debit - credit) FROM gl_entries WHERE client_id = :c AND entry_date <= :s GROUP BY 1, 2, 3"),
            {"c": kid, "a": awal, "s": sampai}).all():
        if tutup and (peta.get(str(kode).lower()) or {}).get("klas") not in jc.NERACA:
            continue
        tambah(kode, date(awal.year - 1, 12, 31) if lama else awal, n)
    belum = set()
    for i, kode, tgl, n in session.query(D.id, L.account_code, D.entry_date, func.sum(L.debit - L.credit)).join(L, L.draft_id == D.id).filter(
            D.management_client_id == kid, D.deleted_at.is_(None), L.deleted_at.is_(None), D.entry_date <= sampai,
            func.lower(D.status).notin_(("posted", "rejected"))).group_by(D.id, L.account_code, D.entry_date).all():
        belum.add(("d", i))
        tambah(kode, tgl, n)
    for i, isi in session.query(R.id, R.payload).join(F, F.id == R.source_file_id).filter(
            F.management_client_id == kid, F.deleted_at.is_(None), R.deleted_at.is_(None), R.draft_id.is_(None), R.is_valid.is_(True), R.tanggal <= sampai).all():
        belum.add(("r", i))
        for l in (isi or {}).get("lines") or []:
            tambah(l.get("account_code"), date.fromisoformat(str(isi["entry_date"])[:10]), Decimal(str(l.get("debit") or 0)) - Decimal(str(l.get("credit") or 0)))
    return dict(saldo), len(belum)


def _cocok_kode(kid: str, coa: Optional[Dict[str, Any]], tb: Optional[Dict[str, Any]], peta: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Akun di sheet COA / TB yang belum dikenali tetapi kode dan namanya sama dengan akun COA, hanya beda tanda pemisah."""
    nama = {a["code"]: a["name"] for a in [*(tb or {}).get("rows", []), *(coa or {}).get("accounts", [])] if a["code"].lower() not in peta}
    if not nama:
        return []
    ketemu = dbc.cari_akun_kode_lama(dbc.peta_coa_untuk_import(kid)[1], nama.items())
    return [dict(code=k, name=v, acc_no=ketemu[k.lower()][0]["acc_no"], account_name=ketemu[k.lower()][0]["name"])
            for k, v in sorted(nama.items()) if ketemu.get(k.lower(), (None, False))[1]]


def _ringkas_akun(coa: Optional[Dict[str, Any]], tb: Optional[Dict[str, Any]], peta: Dict[str, Dict[str, Any]], cocok: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not coa and not cocok:
        return None
    if not coa:
        return {"sheet": tb["sheet"], "total": len(tb["rows"]), "matched": cocok, "missing": [], "no_type": []}
    lewat = {c["code"].lower() for c in cocok}
    dipakai = {r["code"].lower() for r in (tb or {}).get("rows", []) if r.get("opening") or any(r["closing"])}
    baru = [{**a, "classification": a.get("classification") or jc.klasifikasi(a["type"]), "used": a["code"].lower() in dipakai} for a in coa["accounts"] if a["code"].lower() not in peta and a["code"].lower() not in lewat]
    return {"sheet": coa["sheet"], "total": len(coa["accounts"]), "matched": cocok, "missing": [a for a in baru if a["classification"]],
            "no_type": [a["code"] for a in baru if not a["classification"]], "guessed": any(a.get("guessed") for a in baru)}


def _ringkas_awal(session, kid: str, tb: Optional[Dict[str, Any]], tahun_jurnal: Optional[int], akun: Any) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """(ringkasan saldo awal, barisnya). Baris dipakai juga untuk pencocokan selama saldo awalnya belum diposting."""
    if not tb or not any(r.get("opening") for r in tb["rows"]):
        return None, []
    peta, berjalan, ditahan, _ = akun
    awal = tb.get("first_month")
    tahun = int(awal[:4]) if awal else (tb["opening_year"] + 1 if tb.get("opening_year") else tahun_jurnal)
    if tahun is None:
        return None, []
    h = jc.saldo_awal(tb, peta, berjalan, ditahan)
    hasil: Dict[str, Any] = {"sheet": tb["sheet"], "label": tb.get("opening_label"), "fiscal_year": tahun, "as_of": f"{tahun - 1}-12-31", **h,
                             "total_debit": round(sum(l["net"] for l in h["lines"] if l["net"] > 0), 2), "existing": None, "differences": []}
    lama = session.query(ob.OB).filter(ob.OB.client_id == kid, ob.OB.deleted_at.is_(None)).first()
    if lama is not None:
        ada: Dict[str, Decimal] = defaultdict(lambda: NOL)
        for b, c in session.query(ob.OBL, ob.COA).join(ob.COA, ob.COA.id == ob.OBL.coa_id).filter(ob.OBL.opening_balance_id == lama.id).all():
            ada[str(c.acc_no)] += Decimal(b.debit or 0) - Decimal(b.credit or 0)
        di_file = {l["acc_no"]: Decimal(str(l["net"])) for l in h["lines"]}
        nama = {v["acc_no"]: v["name"] for v in peta.values()}
        hasil["existing"] = {"id": str(lama.id), "status": lama.status, "fiscal_year": lama.fiscal_year, "as_of": lama.as_of_date.isoformat()}
        hasil["differences"] = [dict(code=k, name=nama.get(k, ""), file=float(di_file.get(k, NOL)), app=float(ada.get(k, NOL)))
                                for k in sorted({*ada, *di_file}) if abs(di_file.get(k, NOL) - ada.get(k, NOL)) >= 1]
    # Jurnal posted sebelum tahun ini berarti saldonya sudah terbentuk dari jurnal: saldo awal dari file akan dobel.
    terdahulu = lama is None and session.execute(text("SELECT 1 FROM gl_entries WHERE client_id = :c AND entry_date < :t LIMIT 1"), {"c": kid, "t": date(tahun, 1, 1)}).first() is not None
    if lama is not None:
        # Saldo awal lama dari tahun sebelumnya: saldo tahun ini terbentuk dari jurnalnya, tidak ada yang perlu dimasukkan.
        st = "has_history" if lama.fiscal_year < tahun and lama.status != "draft" else "draft" if lama.status == "draft" else "different" if hasil["differences"] or lama.fiscal_year != tahun else "matched"
    elif terdahulu:
        st = "has_history"
    elif awal and not awal.endswith("-01"):
        st = "mid_year"
    elif h["unknown"]:
        st = "accounts_missing"
    elif h["needs_retained"]:
        st = "no_retained_earnings"
    elif abs(h["difference"]) >= 1:
        st = "not_balanced"
    else:
        st = "ready"
    hasil["status"] = st
    return hasil, h["lines"]


def susun(session, f: Any) -> Dict[str, Any]:
    kid = str(f.management_client_id)
    isi = _isi(session, f)
    coa, tb = isi.get("coa"), isi.get("tb")
    if not coa and not tb:
        return {"accounts": None, "opening": None, "check": None}
    akun = _akun(kid)
    peta, berjalan, _, _ = akun
    akhir = session.query(func.max(R.tanggal)).filter(R.source_file_id == f.id, R.deleted_at.is_(None)).scalar()
    awal, baris = _ringkas_awal(session, kid, tb, akhir.year if akhir else None, akun)
    cek = None
    if tb and akhir:
        sampai = _akhir_bulan(akhir)
        saldo, belum = _saldo_aplikasi(session, kid, sampai, peta)
        pakai_awal = bool(awal) and awal["status"] in ("ready", "draft", "accounts_missing", "not_balanced", "no_retained_earnings")
        if pakai_awal:
            for l in baris:
                saldo[l["acc_no"]] = saldo.get(l["acc_no"], NOL) + Decimal(str(l["net"]))
        cek = jc.cocokkan_saldo(tb, sampai, peta, saldo, berjalan)
        if cek:
            tunda = session.query(func.count(R.id)).filter(R.source_file_id == f.id, R.deleted_at.is_(None), R.draft_id.is_(None), R.is_valid.is_(False),
                                                              ~func.coalesce(R.validation_notes, "").startswith(dbc.JE_LEFT_OUT_PREFIX)).scalar() or 0
            cek.update(sheet=tb["sheet"], as_of=sampai.isoformat(), not_posted=belum, undecided=int(tunda), with_opening=pakai_awal)
    return {"accounts": _ringkas_akun(coa, tb, peta, _cocok_kode(kid, coa, tb, peta)), "opening": awal, "check": cek}


def _file(session, source_file_id: str) -> Any:
    return session.query(F).filter(F.id == source_file_id, F.deleted_at.is_(None)).first()


@router.get("/source-files/{source_file_id}/companion", summary="Sheet COA dan TB di file: akun baru, saldo awal, dan pencocokan hasil upload")
def lihat(source_file_id: str, u: Dict[str, Any] = Depends(get_current_user_v1)):
    source_access(u, F, source_file_id, 1)
    with dbc.SessionLocal() as s:
        return sukses(data=susun(s, _file(s, source_file_id)), message="OK")


def _kode_standar(kode: str, nama: str, klas: str, kategori: str) -> Optional[str]:
    """Kode standar hanya kalau kelompok di file lebih jelas daripada nama akunnya, mis. "CROSS VERSE" di kelompok "CASH AND BANKS".
    None = aplikasi menebaknya sendiri dari nama, seperti biasa."""
    tebak = lambda n: coa_guess.tebak(dict(standard_account_code=None, account_classification=klas, account_name=n, acc_no=kode))  # noqa: E731
    if klas == "LIABILITY" and jc.norm(nama).startswith(("akrual", "accrued", "biaya yang masih harus")):   # "Akrual biaya bunga pinjaman" bukan pinjaman
        return "std_liability_current_accrued"
    dari_nama, dari_grup = tebak(nama), tebak(kategori) if kategori else None
    if klas == "ASSET" and coa_guess.akumulasi(kategori) and not coa_guess.akumulasi(nama):   # "Akumulasi Aktiva tetap" di kelompok "Akumulasi Penyusutan"
        return dari_grup
    return dari_grup if (dari_nama or "").endswith("_other") and dari_grup and not dari_grup.endswith("_other") else None


class AccountsIn(BaseModel):
    codes: List[str] = Field(..., min_length=1, max_length=2000)


@router.post("/source-files/{source_file_id}/companion/match-accounts", summary="Pasangkan akun yang kodenya hanya beda penulisan (Supervisor ke atas)")
def pasangkan_akun(source_file_id: str, u: Dict[str, Any] = Depends(_require_level_v1(LEVEL_UBAH))):
    with source_operation(source_file_id):
        kid = source_access(u, F, source_file_id, LEVEL_UBAH)
        with dbc.SessionLocal() as s:
            isi = _isi(s, _file(s, source_file_id))
        cocok = _cocok_kode(kid, isi.get("coa"), isi.get("tb"), _akun(kid)[0])
        if not cocok:
            return gagal(message="There are no accounts left to match.", errors={"code": "NOTHING_TO_MATCH"}, status_code=409)
        h = dbc.je_coa_terapkan_pemetaan(source_file_id, [dict(from_code=c["code"], to_acc_no=c["acc_no"], name=c["name"]) for c in cocok], updated_by=u.get("id"))
        return sukses(data={"matched": len(cocok), "rows_valid": h["rows_valid"], "rows_total": h["rows_total"], "remaining_unmatched": h["remaining_unmatched"]},
                      message=f"{len(cocok)} account{'' if len(cocok) == 1 else 's'} matched. {h['rows_valid']:,} of {h['rows_total']:,} journals are ready.".replace(",", "."))


@router.post("/source-files/{source_file_id}/companion/accounts", summary="Tambahkan akun dari sheet COA (Supervisor ke atas)")
def tambah_akun(source_file_id: str, p: AccountsIn, u: Dict[str, Any] = Depends(_require_level_v1(LEVEL_UBAH))):
    from ..management.coa_v1 import CoaCreateRequest, buat_coa
    kid = source_access(u, F, source_file_id, LEVEL_UBAH)
    with dbc.SessionLocal() as s:
        isi = _isi(s, _file(s, source_file_id))
    coa, tb, peta = isi.get("coa"), isi.get("tb"), _akun(kid)[0]
    r = _ringkas_akun(coa, tb, peta, _cocok_kode(kid, coa, tb, peta))   # akun yang bisa dipasangkan tidak pernah ditambahkan dobel
    minta = {c.strip().lower() for c in p.codes}
    dibuat, ditolak = 0, []
    for a in (r or {}).get("missing", []):
        if a["code"].lower() not in minta:
            continue
        klas = a["classification"]
        kontra = "contra" in jc.norm(a["type"]) or "kontra" in jc.norm(a["type"]) or klas == "ASSET" and (coa_guess.akumulasi(a["name"]) or coa_guess.akumulasi(a["category"]))
        normal = "DEBIT" if (klas in jc._DEBIT) != kontra else "CREDIT"
        kepala, std = jc.kepala(klas, a["category"]), _kode_standar(a["code"], a["name"], klas, a["category"])
        tebakan = std or coa_guess.tebak(dict(standard_account_code=None, account_classification=klas, account_name=a["name"], acc_no=a["code"]))
        if "noncurrent" in (tebakan or ""):
            kepala = f"NON-CURRENT {klas}"
        res = buat_coa(CoaCreateRequest(client_id=kid, acc_no=a["code"], account_name=a["name"], account_classification=klas,
                                        account_head=kepala, account_sub=coa_guess.kelompok(klas, a["name"], tebakan, kepala), normal_balance=normal,
                                        standard_account_code=std), u)
        if res.status_code < 300:
            dibuat += 1
        else:
            ditolak.append(a["code"])
    if not dibuat:
        return gagal(message="No account was added. They may already be in the Chart of Accounts.", errors={"code": "NOTHING_ADDED"}, status_code=409)
    dbc.je_coa_terapkan_pemetaan(source_file_id, [], updated_by=u.get("id"), remember=False)   # baris yang menunggu akun ini langsung valid
    return sukses(data={"added": dibuat, "rejected": ditolak},
                  message=f"{dibuat} account{'' if dibuat == 1 else 's'} added to the Chart of Accounts." + (f" {len(ditolak)} could not be added: {', '.join(ditolak[:5])}." if ditolak else ""))


@router.post("/source-files/{source_file_id}/companion/opening-balance", summary="Buat dan post saldo awal dari sheet TB (Supervisor ke atas)")
def post_saldo_awal(source_file_id: str, u: Dict[str, Any] = Depends(_require_level_v1(LEVEL_UBAH))):
    kid = source_access(u, F, source_file_id, LEVEL_UBAH)
    with dbc.SessionLocal() as s:
        f = _file(s, source_file_id)
        nama_file = f.file_name
        isi = _isi(s, f)
        akun = _akun(kid)
        akhir = s.query(func.max(R.tanggal)).filter(R.source_file_id == f.id, R.deleted_at.is_(None)).scalar()
        awal, baris = _ringkas_awal(s, kid, isi.get("tb"), akhir.year if akhir else None, akun)
    if awal is None or awal["status"] != "ready":
        return gagal(message="The opening balance cannot be posted from this file. Refresh the page to see what is needed.", errors={"code": "NOT_READY"}, status_code=409)

    def aksi(session):
        return ob.buat_dan_post(session, kid, awal["fiscal_year"], [(akun[3][l["acc_no"]], Decimal(str(l["net"]))) for l in baris], u, reference=f"{nama_file}, sheet {awal['sheet']}"[:255])
    try:
        ob._jalankan(aksi)
    except ob._Gagal as e:
        return ob._respon_gagal(e)
    return sukses(data={"lines": len(baris)}, message=f"Opening balance for {awal['fiscal_year']} posted.", status_code=201)
