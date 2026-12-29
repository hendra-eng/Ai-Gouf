"""
modules/financial_statements/trial_balance_v1.py
==================================================
Trial Balance (Neraca Saldo) -- halaman src/app/financial-statements/trial-balance:

    GET /api/v1/reports/trial-balance            TB per akun: periode ringkas, per bulan (Jan..bulan akhir), penyesuaian, YTD
    GET /api/v1/reports/trial-balance/check      cocokkan Balance Sheet, P&L, Cash Flow, Changes in Equity dengan TB
    GET /api/v1/reports/trial-balance/periods    tahun-tahun yang punya transaksi

Alur: transaksi -> post -> General Ledger -> saldo per akun per bulan -> Trial Balance -> Financial Statements.

`status_filter`:
    posted  (default) angka resmi. Dibaca dari saldo per akun yang SAMA dengan Financial Statements (tb_sumber.py).
    all     Working: semua transaksi di Journal Preview (draft / pending / approved / posted), langsung dari modul transaksi.
            Yang rejected / void / cancelled / dihapus tidak ikut. `unposted_*` menunjukkan bagian yang belum di-post.
Mesin hitung & aturan saldo: trial_balance_core.py (murni Python, mudah dites).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query

import db_client as dbc
from ..api_response import gagal, sukses
from ..auth.v1 import get_current_user_v1
from ..logging_config import get_module_logger
from . import tb_cocok, tb_sumber, trial_balance_core as tbc
from .v1 import _filter_pemilik

logger = get_module_logger("trial_balance_v1")

router = APIRouter(prefix="/api/v1/reports/trial-balance", tags=["reports-trial-balance-v1"])


def _baca_baris(filter_: Dict[str, Optional[str]], sampai: Optional[date], hanya_posted: bool):
    return dbc.ambil_baris_jurnal_posted_transaksi(
        sampai_tanggal=sampai,
        termasuk_belum_posted=not hanya_posted,
        termasuk_penutup=True,
        **filter_,
    )


@router.get("", summary="Trial Balance per akun per bulan (Jan..bulan akhir) + YTD")
def trial_balance(
    year: Optional[int] = Query(None, ge=1900, le=9999, description="Tahun buku. Default: tahun terbaru yang punya transaksi."),
    end_month: Optional[int] = Query(None, ge=1, le=12, description="Bulan terakhir. Default: bulan terakhir yang ada transaksi di tahun itu."),
    include: str = Query("non_zero", description="non_zero | with_activity | all"),
    status_filter: str = Query("posted", description="all (semua yang ada di Journal Preview) | posted (hanya posted)"),
    start_date: Optional[date] = Query(None, description="Awal periode kolom ringkas (`range`). Default: 1 Januari."),
    end_date: Optional[date] = Query(None, description="Tanggal akhir persis, boleh di tengah bulan. Menggantikan year & end_month."),
    management_client_id: Optional[str] = Query(None, description="id management_clients (klien); filter utama"),
    client_id: Optional[str] = Query(None, description="id_user management_users; default user yang login kalau management_client_id kosong"),
    current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    if include not in tbc.MODE_INCLUDE:
        return gagal(message=f"include harus salah satu dari: {', '.join(tbc.MODE_INCLUDE)}.", errors={"code": "INVALID_INCLUDE"}, status_code=400)
    if status_filter not in tbc.MODE_STATUS:
        return gagal(message=f"status_filter harus salah satu dari: {', '.join(tbc.MODE_STATUS)}.", errors={"code": "INVALID_STATUS_FILTER"}, status_code=400)

    filter_, error = _filter_pemilik(client_id, management_client_id, current_user)
    if error is not None:
        return error
    hanya_posted = status_filter == "posted"
    if end_date is not None:
        year, end_month = end_date.year, end_date.month
        if start_date is not None and start_date > end_date:
            return gagal(message="The start date must be on or before the end date.", errors={"code": "INVALID_DATE_RANGE"}, status_code=400)
    kid = filter_["management_client_id"]
    resmi = hanya_posted and bool(kid) and not filter_.get("client_id")
    coa = dbc.list_management_client_coa(kid) if kid else []
    penyesuaian = per_bulan = jurnal = None
    sumber = "modules"
    try:
        if resmi:
            if year is None or end_month is None:
                terisi = tb_sumber.periode_terisi(kid)
                if terisi is None:
                    semua = _baca_baris(filter_, None, True)
                    terisi = {}
                    for b in semua:
                        if b.get("tanggal"):
                            terisi.setdefault(b["tanggal"].year, set()).add(b["tanggal"].month)
                year = year or max(terisi, default=date.today().year)
                end_month = end_month or (max(terisi[year]) if year in terisi else tbc.tentukan_sampai_bulan([], year))
            sampai = end_date or tbc.akhir_bulan(year, end_month)
            mulai = max(start_date or date(year, 1, 1), date(year, 1, 1))
            tb = tb_sumber.baca(kid, mulai, sampai, {str(c["acc_no"]).strip() for c in coa if c.get("acc_no")})
            baris, penyesuaian, per_bulan, jurnal, sumber = tb["baris"], tb["penyesuaian"], tb["penyesuaian_bulanan"], tb["jurnal"], tb["sumber"]
        elif year is None:
            baris = _baca_baris(filter_, None, hanya_posted)
            tahun_data = [b["tanggal"].year for b in baris if b.get("tanggal")]
            year = max(tahun_data) if tahun_data else date.today().year
        else:
            baris = _baca_baris(filter_, tbc.akhir_bulan(year, end_month or 12), hanya_posted)
    except Exception as e:  # noqa: BLE001
        logger.exception("Gagal membaca transaksi untuk trial balance: %s", e)
        return gagal(message="Gagal membaca data transaksi.", errors={"code": "DB_ERROR"}, status_code=500)

    sampai_bulan = end_month or tbc.tentukan_sampai_bulan(baris, year)
    sampai = end_date or tbc.akhir_bulan(year, sampai_bulan)
    mulai = max(start_date or date(year, 1, 1), date(year, 1, 1))
    if penyesuaian is None:
        penyesuaian = tb_sumber.penyesuaian_dari_baris(baris, mulai, sampai)
        per_bulan = tb_sumber.penyesuaian_per_bulan(baris, sampai)
    data = tbc.susun_trial_balance(
        baris, coa, year, sampai_bulan, include, mulai=mulai, sampai=sampai, penyesuaian=penyesuaian,
        tujuan=tb_cocok.tujuan_per_akun(kid, sampai) if kid else None, jumlah_jurnal=jurnal,
        penyesuaian_bulanan=per_bulan,
    )
    data["filter"] = {"status_filter": status_filter, **filter_}
    data["source"] = sumber
    return sukses(data=data, message="OK")


@router.get("/check", summary="Cocokkan laporan keuangan dengan Trial Balance untuk 1 periode")
def cocokkan_laporan(
    management_client_id: str = Query(..., description="id management_clients (klien)"),
    start_date: date = Query(...),
    end_date: date = Query(...),
    full: bool = Query(False, description="true = tambah pemeriksaan buku besar dan daftar yang perlu dibereskan (halaman Trial Balance)"),
    current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    filter_, error = _filter_pemilik(None, management_client_id, current_user)
    if error is not None:
        return error
    if start_date > end_date:
        return gagal(message="The start date must be on or before the end date.", errors={"code": "INVALID_DATE_RANGE"}, status_code=400)
    try:
        return sukses(data=tb_cocok.periksa(filter_["management_client_id"], start_date, end_date, full), message="OK")
    except Exception as e:  # noqa: BLE001
        logger.exception("Gagal mencocokkan laporan dengan trial balance: %s", e)
        return gagal(message="Could not compare the statements with the Trial Balance.", errors={"code": "DB_ERROR"}, status_code=500)


@router.get("/periods", summary="Tahun yang punya transaksi (semua status kecuali rejected/void/cancelled)")
def periode_trial_balance(
    status_filter: str = Query("posted", description="all | posted"),
    management_client_id: Optional[str] = Query(None),
    client_id: Optional[str] = Query(None),
    current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    if status_filter not in tbc.MODE_STATUS:
        return gagal(message=f"status_filter harus salah satu dari: {', '.join(tbc.MODE_STATUS)}.", errors={"code": "INVALID_STATUS_FILTER"}, status_code=400)
    filter_, error = _filter_pemilik(client_id, management_client_id, current_user)
    if error is not None:
        return error
    try:
        kid = filter_["management_client_id"]
        terisi = tb_sumber.periode_terisi(kid) if kid and status_filter == "posted" and not filter_.get("client_id") else None
        baris = [] if terisi is not None else _baca_baris(filter_, None, status_filter == "posted")
    except Exception as e:  # noqa: BLE001
        logger.exception("Gagal membaca periode trial balance: %s", e)
        return gagal(message="Gagal membaca data transaksi.", errors={"code": "DB_ERROR"}, status_code=500)
    per_tahun: Dict[int, set] = dict(terisi or {})
    for b in baris:
        if b.get("tanggal"):
            per_tahun.setdefault(b["tanggal"].year, set()).add(b["tanggal"].month)
    tahun = [{"year": t, "last_month": max(bln), "active_months": sorted(bln)} for t, bln in sorted(per_tahun.items(), reverse=True)]
    return sukses(data={**filter_, "years": tahun, "default_year": tahun[0]["year"] if tahun else date.today().year}, message="OK")