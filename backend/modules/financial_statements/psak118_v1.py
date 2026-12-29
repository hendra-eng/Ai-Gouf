"""
modules/financial_statements/psak118_v1.py
============================================
Halaman Financial Statements > PSAK 118:

    GET  /api/v1/reports/psak-118                laba rugi, arus kas, catatan, dan daftar akun menurut PSAK 118 untuk 1 periode
    PUT  /api/v1/reports/psak-118/settings       standar akuntansi, aktivitas bisnis utama, UKTM (Tahap 3+)
    PUT  /api/v1/reports/psak-118/accounts       kategori, sifat beban, dan nama baris laporan per akun (Tahap 3+)
    POST /api/v1/reports/psak-118/ai             usulan AI, belum disimpan (Tahap 3+)
    GET  /api/v1/reports/psak-118/history        riwayat perubahan

Aturan kategori, laba rugi, dan arus kas: psak118_core.py. Posisi keuangan, OCI, per bulan, dan rekonsiliasi: psak118_reports.py. Jurnal, saldo, dan laporan lain tidak pernah berubah oleh halaman ini.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

import db_client as dbc
from ..api_response import gagal, sukses
from ..auth.v1 import get_current_user_v1
from ..logging_config import get_module_logger
from ..management.clients_v1 import _require_level_v1
from . import mapped, psak118_ai, psak118_core as pc, psak118_reports as pr, psak118_store as store
from .statements_v1 import GagalValidasi, _buku, _klien, _level, _meta_klien, _respon_gagal, geser_tahun

logger = get_module_logger("psak118_v1")
router = APIRouter(prefix="/api/v1/reports/psak-118", tags=["reports-psak-118-v1"])
LEVEL_UBAH = 3
BELUM_SIAP = "The PSAK 118 storage is not ready. Run migration 94-psak-118.py on the server first."


def susun(kid: str, dari: date, sampai: date, atur: Dict[str, Any], semua_buku: Optional[mapped.Buku] = None) -> Dict[str, Any]:
    buku = (semua_buku or _buku(kid)).untuk(sampai)
    kini, banding = (dari, sampai), (geser_tahun(dari), geser_tahun(sampai))
    profil = atur["profile"]
    h = pc.Hitung(buku, pc.klasifikasi(buku.peta, profil, atur["accounts"]), profil, (kini, banding))
    klas = h.klas
    laba, laba_sifat = pc.susun_laba_rugi(h, kini, banding), pc.susun_laba_rugi(h, kini, banding, True)
    sifat = pc.beban_menurut_sifat(h, kini, banding)
    akun = []
    for kode, info in buku.akun("PL"):
        k = klas[kode]
        akun.append({"code": kode, "name": info["name"], "section": info["section"], "line": info["line"], "in_coa": info["in_coa"],
                     "amount": pc.nilai_akun(buku, kode, kini), "compare": pc.nilai_akun(buku, kode, banding), **k,
                     "parts": [{"category": x["category"], "amount": a, "compare": b} for x, a, b in h.pasangan(kode, kini, banding)] if k["auto"] else None})
    ada_banding = any(abs(a["compare"] or 0) >= 0.005 for a in akun)
    arus = pc.arus_kas_dengan_pembanding(h, kini, banding if ada_banding else None)
    posisi = pr.susun_posisi(buku, sampai)
    menurut_sifat = profil["presentation"] == "nature"
    campuran = pr.akun_campuran(h, store.campuran(kid, dari, sampai))
    return {
        "period": {"start": dari.isoformat(), "end": sampai.isoformat()}, "compare_period": {"start": banding[0].isoformat(), "end": banding[1].isoformat()},
        "has_data": any(abs(a["amount"]) >= 0.005 for a in akun), "has_compare": ada_banding,
        "statement": laba, "statement_nature": laba_sifat, "months": pr.per_bulan(h, kini), "months_nature": pr.per_bulan(h, kini, True),
        "comprehensive": pr.susun_komprehensif(buku, kini, banding, laba["summary"]["profit"]), "position": posisi,
        "transition": {"period": "compare" if ada_banding else "current", "rows": pr.rekonsiliasi(h, banding if ada_banding else kini, menurut_sifat)},
        "bridge": pc.jembatan(h, kini), "cash_flow": arus, "natures": sifat, "mixed": campuran,
        "measures": pc.susun_uktm(h, atur["measures"], laba["summary"], kini, banding), "accounts": akun,
        "checks": pc.periksa(h, akun, laba_sifat if menurut_sifat else laba, round(buku.laba(*kini), 2), arus, sifat, ada_banding, campuran, posisi), "client": _meta_klien(kid, buku, dari, "profit_loss"),
    }


@router.get("", summary="Laporan menurut PSAK 118 untuk 1 periode, dengan tanggal yang sama tahun lalu sebagai pembanding")
def laporan(management_client_id: str = Query(...), start_date: date = Query(...), end_date: date = Query(...), _u: Dict[str, Any] = Depends(get_current_user_v1)):
    try:
        kid = _klien(management_client_id, _u)
        if start_date > end_date:
            raise GagalValidasi("The start date must be on or before the end date.", "INVALID_DATE_RANGE")
        atur = store.baca(kid)
        data = susun(kid, start_date, end_date, atur)
    except GagalValidasi as e:
        return _respon_gagal(e)
    except Exception as e:  # noqa: BLE001
        logger.exception("Gagal menyusun laporan PSAK 118: %s", e)
        return gagal(message="The PSAK 118 report could not be prepared.", errors={"code": "DB_ERROR"}, status_code=500)
    data["settings"] = {k: atur[k] for k in ("ready", "profile", "measures", "updated_at", "updated_by")}
    data["can_edit"] = _level(_u) >= LEVEL_UBAH
    data["ai"] = psak118_ai.siap()
    data["categories"] = [{"key": k, "label": en, "label_id": i} for k, en, i in pc.KATEGORI]
    data["nature_options"] = [{"key": k, "label": en, "label_id": i} for k, en, i in pc.SIFAT]
    return sukses(data=data)


class Profil(BaseModel):
    framework: Optional[Literal["sak_indonesia", "sak_ep", "sak_emkm"]] = None
    invest_financial: bool = False
    invest_property: bool = False
    customer_financing: bool = False
    financing_policy: Literal["related", "all"] = "related"
    presentation: Literal["function", "nature"] = "function"
    confirmed: bool = False


class Penyesuaian(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    codes: List[str] = Field(min_length=1, max_length=100)
    tax_rate: float = Field(0, ge=0, le=100)


class Ukuran(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    reason: str = Field("", max_length=1000)
    base: Literal["operating_profit", "profit_before_financing_tax", "profit_before_tax", "profit"]
    adjustments: List[Penyesuaian] = Field(min_length=1, max_length=20)


class SimpanPengaturan(BaseModel):
    client_id: str
    profile: Optional[Profil] = None
    measures: Optional[List[Ukuran]] = Field(None, max_length=10)


def _boleh_simpan(client_id: str, user: Dict[str, Any]) -> str:
    kid = _klien(client_id, user)
    if not store.siap():
        raise GagalValidasi(BELUM_SIAP, "NOT_READY", 409)
    return kid


@router.put("/settings", summary="Simpan standar akuntansi, aktivitas bisnis utama, dan UKTM (Tahap 3+)")
def simpan_pengaturan(body: SimpanPengaturan, user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_UBAH))):
    try:
        kid = _boleh_simpan(body.client_id, user)
        bagian: Dict[str, Any] = {}
        if body.profile is not None:
            bagian["profile"] = store.rapikan_profil(body.profile.model_dump())
        if body.measures is not None:
            for u in body.measures:
                kode = [k for a in u.adjustments for k in a.codes]
                if len(kode) != len(set(kode)):
                    raise GagalValidasi(f"In “{u.name}”, an account is adjusted twice.", "DUPLICATE_ACCOUNT")
            bagian["measures"] = [u.model_dump() for u in body.measures]
        if bagian:
            store.simpan_pengaturan(kid, bagian, user)
    except GagalValidasi as e:
        return _respon_gagal(e)
    except Exception as e:  # noqa: BLE001
        logger.exception("Gagal menyimpan pengaturan PSAK 118: %s", e)
        return gagal(message="The settings could not be saved.", errors={"code": "DB_ERROR"}, status_code=500)
    return sukses(data=None, message="Saved.")


class PilihanAkun(BaseModel):
    code: str = Field(min_length=1, max_length=60)
    category: Optional[Literal["operating", "investing", "financing", "income_tax", "discontinued"]] = None
    nature: Optional[Literal["depreciation", "amortisation", "employee", "impairment", "inventory", "none"]] = None
    report_name: Optional[str] = Field(None, max_length=120)
    source: Literal["user", "ai"] = "user"
    reason: Optional[str] = Field(None, max_length=300)


class SimpanAkun(BaseModel):
    client_id: str
    accounts: List[PilihanAkun] = Field(min_length=1, max_length=1000)


@router.put("/accounts", summary="Simpan kategori, sifat beban, dan nama baris per akun (Tahap 3+). Semuanya kosong = kembali ke aturan bawaan.")
def simpan_akun(body: SimpanAkun, user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_UBAH))):
    try:
        kid = _boleh_simpan(body.client_id, user)
        dikenal = {k for k, _ in _buku(kid).akun("PL")}
        asing = [a.code for a in body.accounts if a.code not in dikenal]
        if asing:
            raise GagalValidasi(f"Not a profit and loss account of this company: {', '.join(asing[:5])}.", "UNKNOWN_ACCOUNT")
        n = store.simpan_akun(kid, [{**a.model_dump(exclude_unset=True), "source": a.source, "report_name_sent": "report_name" in a.model_fields_set, "report_name": " ".join((a.report_name or "").split()) or None} for a in body.accounts], user)
    except GagalValidasi as e:
        return _respon_gagal(e)
    except Exception as e:  # noqa: BLE001
        logger.exception("Gagal menyimpan kategori PSAK 118: %s", e)
        return gagal(message="The categories could not be saved.", errors={"code": "DB_ERROR"}, status_code=500)
    return sukses(data={"changed": n}, message="Saved.")


class MintaAi(BaseModel):
    client_id: str


@router.post("/ai", summary="Usulan AI untuk kategori semua akun laba rugi (Tahap 3+). Tidak menyimpan apa pun.")
def minta_ai(body: MintaAi, user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_UBAH))):
    try:
        kid = _klien(body.client_id, user)
        if not psak118_ai.siap():
            raise GagalValidasi("The AI is not connected on this server.", "AI_NOT_READY", 409)
        atur, buku, klien = store.baca(kid), _buku(kid), dbc.get_management_client_by_id(kid) or {}
        klas = pc.klasifikasi(buku.peta, atur["profile"], atur["accounts"])
        tahun = date.today().year
        # Akun selisih kurs dibagi dari jurnalnya, bukan dari namanya, jadi tidak ditanyakan ke AI.
        pakai = lambda k: 0 if any(abs(buku.mutasi(k, date(t, 1, 1), date(t, 12, 31))) >= 0.005 for t in range(tahun - 2, tahun + 1)) else 1  # noqa: E731 -- akun yang dipakai lebih dulu
        akun = sorted(({"code": k, "name": i["name"], "group": i["section"], "line": i["line"], "standard": i.get("standard_account_code")} for k, i in buku.akun("PL") if klas[k]["kind"] != "fx" or klas[k]["chosen"]), key=lambda a: (pakai(a["code"]), a["code"]))
        usul = psak118_ai.usulkan({"name": klien.get("nama_client"), "business": klien.get("industry") or klien.get("klasifikasi_lapangan_usaha") or None}, atur["profile"], akun)
    except GagalValidasi as e:
        return _respon_gagal(e)
    except psak118_ai.AiGagal as e:
        return gagal(message=str(e), errors={"code": "AI_FAILED"}, status_code=502)
    except Exception as e:  # noqa: BLE001
        logger.exception("Gagal meminta usulan PSAK 118: %s", e)
        return gagal(message="The AI suggestion could not be prepared.", errors={"code": "ERROR"}, status_code=500)
    beda, sama = [], 0
    for kode, u in usul["accounts"].items():
        k = klas[kode]
        if u["category"] == k["category"] and u["nature"] == k["nature"]:
            sama += 1
            if k["review"] and u["sure"]:   # AI mengonfirmasi akun yang diragukan aturan
                beda.append({"code": kode, "name": buku.peta[kode]["name"], "confirm": True, "from": k["category"], "from_nature": k["nature"], **u})
            continue
        beda.append({"code": kode, "name": buku.peta[kode]["name"], "confirm": False, "from": k["category"], "from_nature": k["nature"], **u})
    beda.sort(key=lambda x: (x["confirm"], x["category"] == x["from"], x["code"]))
    return sukses(data={"suggestions": beda, "agreed": sama, "checked": len(usul["accounts"]), "missing": usul["missing"], "profile": usul["profile"]})


@router.get("/history", summary="Riwayat perubahan pengaturan PSAK 118")
def riwayat(management_client_id: str = Query(...), _u: Dict[str, Any] = Depends(get_current_user_v1)):
    try:
        kid = _klien(management_client_id, _u)
    except GagalValidasi as e:
        return _respon_gagal(e)
    return sukses(data={"items": store.riwayat(kid)})
