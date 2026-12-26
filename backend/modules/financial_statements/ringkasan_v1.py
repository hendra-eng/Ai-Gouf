"""
modules/financial_statements/ringkasan_v1.py
==============================================
    GET /api/v1/reports/financial-statements/monthly-summary?management_client_id=&year=
    GET /api/v1/reports/financial-statements/overview-kpi?management_client_id=&year=&branch=

Dipakai Overview, Financial Analytics, Budget & Forecast, Liabilities, dan Equity (lewat ambilLaporanBulanan /
ambilKpiBento di src/app/zafeb-ai/lib/api.js). Angkanya dari buku yang sama dengan Financial Statements
(fs_store.buat_buku), dihitung langsung dari jurnal posted; tidak ada snapshot tersimpan yang bisa basi.

Sengaja di bawah /api/v1: grup ini wajib login (header atau cookie gouf_session), sedangkan /api/client/... menganggap
request tanpa token sebagai admin di mode development.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Callable, Dict, Literal, Optional

from fastapi import APIRouter, Depends, Query

import db_client as dbc
from ..api_response import gagal, sukses
from ..auth.v1 import get_current_user_v1
from ..logging_config import get_module_logger
from . import fs_store, ringkasan_core
from .statements_v1 import GagalValidasi, _klien, _respon_gagal

logger = get_module_logger("fs_ringkasan_v1")

router = APIRouter(prefix="/api/v1/reports/financial-statements", tags=["reports-financial-statements-v1"])


def _akhir_tahun(tahun: Optional[int]) -> date:
    return date(tahun or date.today().year, 12, 31)


def _akun_kontrol(client_id: str) -> Dict[str, str]:
    """{kode: peran} dari Settings > Control Accounts (atau usulannya), supaya kartu AR / AP sama dengan halaman AR / AP."""
    from ..finance import control_accounts
    with dbc.SessionLocal() as s:
        return {kode: peran for peran, akun in control_accounts.peta(s, client_id)["roles"].items() for kode in akun}


def _jalankan(client_id: str, user: Dict[str, Any], hitung: Callable[[Any, Dict[str, str]], Dict[str, Any]]):
    try:
        kid = _klien(client_id, user)
        return sukses(data=hitung(fs_store.buat_buku(kid, pakai_cache=True), _akun_kontrol(str(kid))))
    except GagalValidasi as e:
        return _respon_gagal(e)
    except Exception as e:  # noqa: BLE001
        logger.exception("Gagal menyusun ringkasan bulanan: %s", e)
        return gagal(message="Gagal membaca data transaksi.", errors={"code": "DB_ERROR"}, status_code=500)


@router.get("/monthly-summary", summary="Saldo & laba rugi per bulan untuk Overview, Analytics, Budget, Liabilities, Equity")
def monthly_summary(
    management_client_id: str = Query(...), year: Optional[int] = Query(None, ge=1900, le=9998),
    user: Dict[str, Any] = Depends(get_current_user_v1),
):
    return _jalankan(management_client_id, user, lambda b, k: ringkasan_core.susun_laporan_bulanan(b.untuk(_akhir_tahun(year)), year or date.today().year, kontrol=k))


@router.get("/overview-kpi", summary="8 kartu KPI Overview")
def overview_kpi(
    management_client_id: str = Query(...), year: Optional[int] = Query(None, ge=1900, le=9998),
    branch: Optional[str] = Query(None, max_length=200), user: Dict[str, Any] = Depends(get_current_user_v1),
):
    return _jalankan(management_client_id, user, lambda b, k: ringkasan_core.susun_kpi(b.untuk(_akhir_tahun(year)), year, (branch or "").strip() or None, kontrol=k))


# Bagian neraca / laba rugi yang boleh diminta di /ledger-lines.
_BAGIAN = {
    "liability": ("current_liabilities", "non_current_liabilities"), "equity": ("equity",),
    "expense": ("cost_of_sales", "operating_expenses", "other_expense", "income_tax"), "revenue": ("revenue",),
}


def _berkas(pihak: Optional[str]) -> bool:
    """Jurnal hasil upload menyimpan nama file di kolom pihak; itu bukan nama vendor / customer."""
    return (pihak or "").lower().endswith((".xlsx", ".xlsm", ".xls", ".csv", ".pdf"))


@router.get("/ledger-lines", summary="Baris jurnal posted terbaru untuk satu bagian laporan (Liabilities, Equity, AI Financial Analyst)")
def ledger_lines(
    management_client_id: str = Query(...), section: Literal["liability", "equity", "expense", "revenue"] = Query(...),
    year: Optional[int] = Query(None, ge=1900, le=9998), limit: int = Query(300, ge=1, le=5000), user: Dict[str, Any] = Depends(get_current_user_v1),
):
    try:
        kid = str(_klien(management_client_id, user))
        peta = fs_store.peta_akun_klien(kid)
        t = year or date.today().year
        baris = [b for b in dbc.ambil_baris_jurnal_posted_transaksi(management_client_id=kid, dari_tanggal=date(t, 1, 1), sampai_tanggal=date(t, 12, 31))
                 if (peta.get(str(b.get("account_code") or "").strip()) or {}).get("section") in _BAGIAN[section]]
        baris.sort(key=lambda b: (b["tanggal"], b.get("nomor") or ""), reverse=True)
        return sukses(data={"year": t, "total": len(baris), "lines": [{
            "id": f"{b.get('jurnal_id')}-{i}", "date": b["tanggal"].isoformat(), "source": b.get("sumber"), "number": b.get("nomor"),
            "account_code": b.get("account_code"), "account_name": b.get("account_name") or (peta.get(str(b.get("account_code"))) or {}).get("name"),
            "description": b.get("keterangan"), "party": None if _berkas(b.get("pihak")) else b.get("pihak"),
            "debit": round(float(b.get("debit") or 0), 2), "credit": round(float(b.get("kredit") or 0), 2),
        } for i, b in enumerate(baris[:limit])]})
    except GagalValidasi as e:
        return _respon_gagal(e)
    except Exception as e:  # noqa: BLE001
        logger.exception("Gagal membaca baris buku besar: %s", e)
        return gagal(message="The ledger lines could not be loaded.", errors={"code": "DB_ERROR"}, status_code=500)


@router.get("/client-figures", summary="Angka utama & skor kesehatan 1 klien (halaman Clients)")
def client_figures(management_client_id: str = Query(...), user: Dict[str, Any] = Depends(get_current_user_v1)):
    return _jalankan(management_client_id, user, lambda b, k: ringkasan_core.susun_angka_klien(b.untuk(_akhir_tahun(None)), kontrol=k))
