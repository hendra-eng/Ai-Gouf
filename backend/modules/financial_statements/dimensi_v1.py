"""
modules/financial_statements/dimensi_v1.py
============================================
Halaman Financial Statements > Branch Tagging dan pilihan dimensi di formulir transaksi (dimensi.py):

    GET  /api/v1/management/dimensions            nilai per dimensi (pilihan formulir)
    PUT  /api/v1/management/dimensions            tambah / aktifkan / nonaktifkan nilai (Tahap 3+)
    GET  /api/v1/management/dimensions/lines      baris laba rugi posted + dimensinya, bisa disaring
    POST /api/v1/management/dimensions/assign     tetapkan dimensi baris posted (Tahap 3+), semua atau tidak sama sekali
    GET  /api/v1/management/dimensions/history    penandaan terakhir
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

import db_client as dbc
from ..api_response import gagal, sukses
from ..auth.v1 import get_current_user_v1
from ..logging_config import get_module_logger
from ..management.clients_v1 import _require_level_v1
from . import dimensi, fs_store, mapped
from .statements_v1 import GagalValidasi, _klien, _level, _respon_gagal

logger = get_module_logger("fs_dimensi_v1")
router = APIRouter(prefix="/api/v1/management/dimensions", tags=["management-dimensions-v1"])

LEVEL_UBAH = 3
MAKS_BARIS_PILIH = 5000
Dimensi = Literal["branch", "department", "project", "cost_center"]


def _jalankan(client_id: str, user: Dict[str, Any], kerja, message: str = "OK", tulis: bool = False):
    session = None
    try:
        kid = _klien(client_id, user)
        session = dbc.SessionLocal()
        if not dimensi.siap(session):
            raise GagalValidasi("Run migration 83 first: the dimension tables do not exist yet.", "DIMENSIONS_NOT_INSTALLED", 409)
        hasil = kerja(session, kid)
        if tulis:
            session.commit()
        return sukses(data=hasil, message=message)
    except GagalValidasi as e:
        return _respon_gagal(e)
    except dimensi.TandaDitolak as e:
        return gagal(message=str(e), errors={"code": "PERIOD_LOCKED"}, status_code=409)
    except Exception as e:  # noqa: BLE001
        logger.exception("Dimensi: %s", e)
        return gagal(message="Could not process the request.", errors={"code": "DB_ERROR"}, status_code=500)
    finally:
        if session is not None:
            session.rollback()
            session.close()


@router.get("", summary="Nilai cabang, departemen, proyek, cost center milik klien")
def daftar(management_client_id: str = Query(...), user: Dict[str, Any] = Depends(get_current_user_v1)):
    return _jalankan(management_client_id, user, lambda s, k: {"dimensions": dimensi.daftar(s, k), "can_edit": _level(user) >= LEVEL_UBAH})


class NilaiRequest(BaseModel):
    management_client_id: str
    dimension: Dimensi
    name: str = Field(..., min_length=1, max_length=150)
    is_active: bool = True


@router.put("", summary="Tambah atau aktifkan / nonaktifkan 1 nilai. Nonaktif = tidak ditawarkan di formulir; laporan tidak berubah")
def atur(body: NilaiRequest, user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_UBAH))):
    def kerja(s, k):
        if not dimensi.rapi(body.name):
            raise GagalValidasi("Enter a name.", "INVALID_NAME")
        dimensi.atur_nilai(s, k, body.dimension, body.name, body.is_active, user.get("nama") or user.get("username") or "")
        return {"dimensions": dimensi.daftar(s, k)}
    return _jalankan(body.management_client_id, user, kerja, "Saved.", tulis=True)


class Saringan(BaseModel):
    dimension: Dimensi = "branch"
    start: date
    end: date
    state: Literal["untagged", "tagged", "all"] = "untagged"
    value: Optional[str] = Field(None, max_length=150)
    source: Optional[str] = Field(None, max_length=30)
    account: Optional[str] = Field(None, max_length=50)
    search: Optional[str] = Field(None, max_length=200)


def _nilai(b: Dict[str, Any], dim: str) -> Optional[str]:
    return dimensi.rapi((b.get("segmen") or {}).get(dim))


def _saring(kid: str, f: Saringan) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(semua baris laba rugi periode, baris yang cocok saringan). Urutan: tanggal terbaru dulu."""
    if f.end < f.start:
        raise GagalValidasi("The end date is before the start date.", "INVALID_DATE_RANGE")
    semua = dimensi.baris_laba_rugi(kid, fs_store.peta_akun_klien(kid), f.start, f.end)
    cari, nilai = (f.search or "").strip().lower(), (dimensi.rapi(f.value) or "").lower()
    cocok = []
    for b in semua:
        v = _nilai(b, f.dimension)
        if (f.state == "untagged" and v) or (f.state == "tagged" and not v) or (nilai and (v or "").lower() != nilai):
            continue
        if (f.source and b["sumber"] != f.source) or (f.account and b["account_code"] != f.account):
            continue
        if cari and cari not in " ".join(str(b.get(x) or "") for x in ("nomor", "keterangan", "pihak", "account_code", "account_name")).lower():
            continue
        cocok.append(b)
    cocok.sort(key=lambda b: (b["tanggal"], b.get("nomor") or "", str(b["detail_line_id"])), reverse=True)
    return semua, cocok


def _ringkas(baris: List[Dict[str, Any]]) -> Dict[str, Any]:
    masuk = keluar = 0.0
    per_sumber: Dict[str, List[float]] = defaultdict(lambda: [0, 0.0])
    for b in baris:
        n = mapped.tampil(b["_info"], b["debit"] - b["kredit"])
        if b["_info"]["section"] in mapped.SEKSI_KREDIT:
            masuk += n
        else:
            keluar += n
        s = per_sumber[b["sumber"]]
        s[0] += 1
        s[1] += abs(n)
    return {"lines": len(baris), "income": mapped._r(masuk), "expense": mapped._r(keluar),
            "sources": [{"source": k, "lines": int(n), "amount": mapped._r(v)} for k, (n, v) in sorted(per_sumber.items(), key=lambda x: -x[1][1])]}


@router.get("/lines", summary="Baris jurnal laba rugi yang sudah posted beserta dimensinya")
def baris(
    management_client_id: str = Query(...), dimension: Dimensi = Query("branch"), start: date = Query(...), end: date = Query(...),
    state: Literal["untagged", "tagged", "all"] = Query("untagged"), value: Optional[str] = Query(None, max_length=150),
    source: Optional[str] = Query(None, max_length=30), account: Optional[str] = Query(None, max_length=50),
    search: Optional[str] = Query(None, max_length=200), page: int = Query(1, ge=1), page_size: int = Query(50, ge=10, le=200),
    user: Dict[str, Any] = Depends(get_current_user_v1),
):
    def kerja(s, k):
        from . import gl_ledger
        semua, cocok = _saring(k, Saringan(dimension=dimension, start=start, end=end, state=state, value=value, source=source, account=account, search=search))
        terkunci = gl_ledger.pemeriksa_kunci(s, k)
        belum = [b for b in semua if not _nilai(b, dimension)]
        hal = cocok[(page - 1) * page_size:page * page_size]
        akun = {b["account_code"]: b["_info"]["name"] for b in semua}
        return {
            "period": _ringkas(semua), "untagged": _ringkas(belum), "matched": _ringkas(cocok),
            "locked_lines": sum(1 for b in cocok if terkunci(b["tanggal"])),
            "accounts": [{"code": c, "name": n} for c, n in sorted(akun.items())],
            "page": page, "page_size": page_size, "can_edit": _level(user) >= LEVEL_UBAH,
            "items": [{
                "journal_key": b["jurnal_id"], "line_key": str(b["detail_line_id"]), "source": b["sumber"], "number": b.get("nomor"),
                "date": b["tanggal"].isoformat(), "description": b.get("keterangan"), "party": b.get("pihak"),
                "account_code": b["account_code"], "account_name": b["_info"]["name"], "section": b["_info"]["section"],
                "amount": mapped._r(mapped.tampil(b["_info"], b["debit"] - b["kredit"])), "locked": terkunci(b["tanggal"]),
                "dimensions": {d: _nilai(b, d) for d in dimensi.KUNCI},
            } for b in hal],
        }
    return _jalankan(management_client_id, user, kerja)


class KunciBaris(BaseModel):
    journal_key: str = Field(..., max_length=100)
    line_key: str = Field(..., max_length=200)


class TetapkanRequest(BaseModel):
    management_client_id: str
    filter: Saringan
    value: Optional[str] = Field(None, max_length=150, description="Kosong = hapus dimensi dari baris itu")
    lines: Optional[List[KunciBaris]] = Field(None, max_length=MAKS_BARIS_PILIH, description="Kosong = semua baris yang cocok saringan")
    expected_lines: int = Field(..., ge=1, description="Jumlah baris yang dilihat pengguna; beda = datanya sudah berubah, tidak ada yang disimpan")
    skip_locked: bool = False
    reason: Optional[str] = Field(None, max_length=300)


@router.post("/assign", summary="Tetapkan dimensi baris posted. Nominal, akun, dan tanggal tidak berubah")
def tetapkan(body: TetapkanRequest, user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_UBAH))):
    def kerja(s, k):
        from . import gl_ledger
        semua, cocok = _saring(k, body.filter)
        if body.lines is not None:
            pilih = {(x.journal_key, x.line_key) for x in body.lines}
            cocok = [b for b in semua if (b["jurnal_id"], str(b["detail_line_id"])) in pilih]
        if len(cocok) != body.expected_lines:
            raise GagalValidasi(f"The list has changed: {len(cocok)} lines match now, {body.expected_lines} were selected. Refresh and select again.", "SELECTION_CHANGED", 409)
        dilewati = 0
        if body.skip_locked:
            terkunci = gl_ledger.pemeriksa_kunci(s, k)
            terbuka = [b for b in cocok if not terkunci(b["tanggal"])]
            dilewati, cocok = len(cocok) - len(terbuka), terbuka
        return {**dimensi.tandai(s, k, body.filter.dimension, body.value, cocok, body.reason, user), "skipped_locked": dilewati}
    return _jalankan(body.management_client_id, user, kerja, "Saved.", tulis=True)


@router.get("/history", summary="Penandaan terakhir")
def riwayat(management_client_id: str = Query(...), user: Dict[str, Any] = Depends(get_current_user_v1)):
    return _jalankan(management_client_id, user, lambda s, k: {"items": dimensi.riwayat(s, k)})
