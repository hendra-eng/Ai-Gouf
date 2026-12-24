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
from typing import Any, Callable, Dict, Optional

from fastapi import APIRouter, Depends, Query

from ..api_response import gagal, sukses
from ..auth.v1 import get_current_user_v1
from ..logging_config import get_module_logger
from . import fs_store, ringkasan_core
from .statements_v1 import GagalValidasi, _klien, _respon_gagal

logger = get_module_logger("fs_ringkasan_v1")

router = APIRouter(prefix="/api/v1/reports/financial-statements", tags=["reports-financial-statements-v1"])


def _akhir_tahun(tahun: Optional[int]) -> date:
    return date(tahun or date.today().year, 12, 31)


def _jalankan(client_id: str, user: Dict[str, Any], hitung: Callable[[Any], Dict[str, Any]]):
    try:
        return sukses(data=hitung(fs_store.buat_buku(_klien(client_id, user), pakai_cache=True)))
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
    return _jalankan(management_client_id, user, lambda b: ringkasan_core.susun_laporan_bulanan(b.untuk(_akhir_tahun(year)), year or date.today().year))


@router.get("/overview-kpi", summary="8 kartu KPI Overview")
def overview_kpi(
    management_client_id: str = Query(...), year: Optional[int] = Query(None, ge=1900, le=9998),
    branch: Optional[str] = Query(None, max_length=200), user: Dict[str, Any] = Depends(get_current_user_v1),
):
    return _jalankan(management_client_id, user, lambda b: ringkasan_core.susun_kpi(b.untuk(_akhir_tahun(year)), year, (branch or "").strip() or None))
