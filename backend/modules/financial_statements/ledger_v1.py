"""
modules/financial_statements/ledger_v1.py
===========================================
Halaman Financial Statements > Ledger Check (buku besar permanen, gl_ledger.py):

    GET  /api/v1/reports/ledger/status        ringkasan + hasil pemeriksaan terakhir
    GET  /api/v1/reports/ledger/corrections   dokumen yang pernah dikoreksi
    GET  /api/v1/reports/ledger/document      seluruh baris 1 dokumen, termasuk yang dibatalkan
    POST /api/v1/reports/ledger/check         bandingkan buku besar dengan modul (Tahap 3+)
    POST /api/v1/reports/ledger/sync          samakan buku besar dengan modul (Tahap 4+)
    POST /api/v1/reports/ledger/mode          pindahkan laporan ke / dari buku besar (Tahap 4+)
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from ..api_response import gagal, sukses
from ..auth.v1 import get_current_user_v1
from ..logging_config import get_module_logger
from ..management.clients_v1 import _require_level_v1
from . import gl_ledger
from .statements_v1 import GagalValidasi, _klien, _level, _respon_gagal, _uuid_atau_gagal

logger = get_module_logger("ledger_v1")
router = APIRouter(prefix="/api/v1/reports/ledger", tags=["reports-ledger-v1"])

LEVEL_PERIKSA, LEVEL_KELOLA = 3, 4


def _jalankan(client_id: str, user: Dict[str, Any], kerja: Callable[[str], Any], message: str = "OK"):
    try:
        kid = _klien(client_id, user)
        if not gl_ledger.siap():
            raise GagalValidasi("Run migration 82 first: the ledger tables do not exist yet.", "LEDGER_NOT_INSTALLED", 409)
        return sukses(data=kerja(kid), message=message)
    except GagalValidasi as e:
        return _respon_gagal(e)
    except gl_ledger.JurnalDitolak as e:
        return gagal(message=str(e), errors={"code": "LEDGER_NOT_MATCHED"}, status_code=409)
    except Exception as e:  # noqa: BLE001
        logger.exception("Buku besar: %s", e)
        return gagal(message="Gagal memproses buku besar.", errors={"code": "DB_ERROR"}, status_code=500)


class KlienRequest(BaseModel):
    management_client_id: str


class ModeRequest(KlienRequest):
    mode: Literal["shadow", "active"]


@router.get("/status")
def status(management_client_id: str = Query(...), user: Dict[str, Any] = Depends(get_current_user_v1)):
    try:
        kid = _klien(management_client_id, user)
        izin = {"check": _level(user) >= LEVEL_PERIKSA, "manage": _level(user) >= LEVEL_KELOLA}
        return sukses(data={**gl_ledger.ringkasan(kid), "permissions": izin})
    except GagalValidasi as e:
        return _respon_gagal(e)


@router.get("/corrections")
def corrections(management_client_id: str = Query(...), user: Dict[str, Any] = Depends(get_current_user_v1)):
    return _jalankan(management_client_id, user, lambda k: {"items": gl_ledger.koreksi_terbaru(k)})


@router.get("/document")
def document(management_client_id: str = Query(...), source_kind: str = Query(..., max_length=30), source_id: str = Query(...),
             user: Dict[str, Any] = Depends(get_current_user_v1)):
    return _jalankan(management_client_id, user, lambda k: {"entries": gl_ledger.jejak_dokumen(k, source_kind, _uuid_atau_gagal(source_id, "source_id"))})


@router.post("/check")
def check(body: KlienRequest, user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_PERIKSA))):
    return _jalankan(body.management_client_id, user, gl_ledger.periksa)


@router.post("/sync")
def sync(body: KlienRequest, user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_KELOLA))):
    return _jalankan(body.management_client_id, user, lambda k: {**gl_ledger.sinkronkan(k), "check": gl_ledger.periksa(k)})


@router.post("/mode")
def mode(body: ModeRequest, user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_KELOLA))):
    return _jalankan(body.management_client_id, user, lambda k: gl_ledger.ubah_mode(k, body.mode, user))
