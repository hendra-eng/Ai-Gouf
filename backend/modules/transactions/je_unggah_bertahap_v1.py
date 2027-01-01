"""
modules/transactions/je_unggah_bertahap_v1.py
=============================================
Upload file Journal Entry yang besar -> /api/v1/transactions/journal-entries/import/parts...

    POST /import/parts                 mulai: {management_client_id, file_name, size} -> {upload_id, part_size}
    PUT  /import/parts/{id}/{urutan}   satu potongan isi file (body mentah)
    POST /import/parts/{id}/finish     semua potongan sudah terkirim: file dibaca di latar belakang
    GET  /import/parts/{id}            keadaan: uploading | processing | done, beserta jawaban upload biasa kalau sudah selesai

File dikirim sepotong demi sepotong supaya tidak tertahan batas ukuran di nginx / Cloudflare, dan dibaca di latar belakang supaya koneksi
yang terputus di tengah jalan tidak membatalkannya. Isi file diproses oleh endpoint upload yang biasa, jadi aturannya sama persis.

Keadaannya disimpan di disk, bukan di memori, supaya tetap terbaca kalau backend memakai lebih dari satu proses.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import threading
import time
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Request, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .. import document_files
from ..api_response import gagal, sukses
from ..logging_config import get_module_logger
from . import duplicate_guard as ganda
from . import je_besar
from . import journal_entry_import_v1 as unggah
from .final_access import require_company
from .journal_entry_v1 import _require_level_v1

logger = get_module_logger("je_unggah_bertahap_v1")
router = APIRouter(prefix="/api/v1/transactions/journal-entries", tags=["transactions-journal-entry-import-v1"])

POTONGAN = 5 * 1024 * 1024
UMUR = 24 * 3600                 # sisa upload yang ditinggalkan dihapus setelah ini
TEMPAT = document_files.BASE_DIR / "_upload_parts"


class Mulai(BaseModel):
    management_client_id: str = Field(..., max_length=100)
    file_name: str = Field(..., min_length=1, max_length=255)
    size: int = Field(..., gt=0)


class Selesai(BaseModel):
    sheets: Optional[List[str]] = Field(None, max_length=100)


# ------------------------------------------------------------------ keadaan di disk
def _tulis(d: Path, isi: Dict[str, Any]) -> None:
    sementara = d / f"keadaan.{uuid.uuid4().hex}.tmp"
    sementara.write_text(json.dumps(isi, default=str, ensure_ascii=False), encoding="utf-8")
    os.replace(sementara, d / "keadaan.json")


def _baca(d: Path) -> Optional[Dict[str, Any]]:
    try:
        return json.loads((d / "keadaan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _milik(upload_id: str, user: Dict[str, Any]) -> Optional[Path]:
    """Folder upload ini, hanya untuk orang yang memulainya."""
    try:
        d = TEMPAT / str(uuid.UUID(upload_id))
    except ValueError:
        return None
    k = _baca(d)
    return d if k and str(k.get("user")) == str(user.get("id")) else None


def _bersihkan() -> None:
    try:
        for d in TEMPAT.iterdir():
            if d.is_dir() and time.time() - d.stat().st_mtime > UMUR:
                shutil.rmtree(d, ignore_errors=True)
    except OSError:
        pass


def _hidup(pid: Any) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (OSError, TypeError, ValueError):
        return False


_TIDAK_ADA = dict(message="This upload was not found. Upload the file again.", errors={"code": "UPLOAD_NOT_FOUND"}, status_code=404)


# ------------------------------------------------------------------ kerja di latar belakang
def _kerjakan(d: Path, k: Dict[str, Any], user: Dict[str, Any], sheets: Optional[List[str]]) -> None:
    """Dijalankan di thread sendiri. Hasilnya = jawaban endpoint upload biasa: {code, body}."""
    try:
        isi = (d / "isi").read_bytes()

        async def jalankan() -> Any:
            return await unggah.upload_journal_entry_import(file=UploadFile(BytesIO(isi), filename=k["file_name"]), management_client_id=k["management_client_id"],
                                                            sheets=json.dumps(sheets) if sheets else None, current_user=user, _bergantian=None)
        with ganda.kunci("semua", "upload-besar"), ganda.kunci(k["management_client_id"], "upload"):      # file besar satu per satu, supaya memori server cukup
            r = asyncio.run(jalankan())
        hasil = {"code": r.status_code, "body": json.loads(bytes(r.body))}
    except Exception as e:  # noqa: BLE001
        logger.exception("Gagal memproses upload bertahap %s: %s", k.get("file_name"), e)
        hasil = {"code": 500, "body": {"status": "error", "message": "This file could not be processed. Nothing was saved. Try again, or contact the administrator if it keeps failing.", "errors": {"code": "PROCESS_FAILED"}}}
    _tulis(d, {**k, "state": "done", "result": hasil})
    (d / "isi").unlink(missing_ok=True)


# ------------------------------------------------------------------ endpoint
@router.post("/import/parts", summary="Mulai upload bertahap untuk file jurnal yang besar (Supervisor ke atas)")
def mulai(body: Mulai, current_user: Dict[str, Any] = Depends(_require_level_v1(3))):
    require_company(current_user, body.management_client_id, 3)
    if body.size > je_besar.MAKS_MB * 1024 * 1024:
        return gagal(message=f"File size ({body.size / 1048576:.1f} MB) exceeds the {je_besar.MAKS_MB} MB limit.", errors={"code": "FILE_TOO_LARGE"}, status_code=400)
    TEMPAT.mkdir(parents=True, exist_ok=True)
    _bersihkan()
    if shutil.disk_usage(TEMPAT).free < 4 * body.size:
        return gagal(message="The server does not have enough free disk space for this file. Contact the administrator.", errors={"code": "DISK_FULL"}, status_code=507)
    i = str(uuid.uuid4())
    d = TEMPAT / i
    d.mkdir()
    _tulis(d, {"state": "uploading", "user": str(current_user.get("id")), "management_client_id": body.management_client_id, "file_name": body.file_name, "size": body.size})
    return sukses(data={"upload_id": i, "part_size": POTONGAN}, message="OK", status_code=201)


@router.put("/import/parts/{upload_id}/{urutan}", summary="Satu potongan file (Supervisor ke atas)")
async def potongan(upload_id: str, urutan: int, request: Request, current_user: Dict[str, Any] = Depends(_require_level_v1(3))):
    d = await run_in_threadpool(_milik, upload_id, current_user)
    k = _baca(d) if d else None
    if d is None or k is None or k["state"] != "uploading":
        return gagal(**_TIDAK_ADA)
    jumlah = -(-k["size"] // POTONGAN)
    harap = min(POTONGAN, k["size"] - urutan * POTONGAN)
    if not 0 <= urutan < jumlah:
        return gagal(message="This part is not part of the file.", errors={"code": "BAD_PART"}, status_code=400)
    isi = bytearray()
    async for x in request.stream():
        isi += x
        if len(isi) > harap:
            break
    if len(isi) != harap:
        return gagal(message="A part of the file arrived incomplete. It is sent again.", errors={"code": "BAD_PART"}, status_code=400)

    def simpan() -> None:
        sementara = d / f"{urutan}.{uuid.uuid4().hex}.tmp"
        sementara.write_bytes(isi)
        os.replace(sementara, d / f"{urutan}.part")
    await run_in_threadpool(simpan)
    return sukses(data={"part": urutan}, message="OK")


@router.post("/import/parts/{upload_id}/finish", summary="Semua potongan terkirim: baca filenya di latar belakang (Supervisor ke atas)")
def selesai(upload_id: str, body: Selesai, current_user: Dict[str, Any] = Depends(_require_level_v1(3))):
    d = _milik(upload_id, current_user)
    k = _baca(d) if d else None
    if d is None or k is None:
        return gagal(**_TIDAK_ADA)
    require_company(current_user, k["management_client_id"], 3)
    if k["state"] != "uploading":                    # tombol atau koneksi yang mengirim dua kali
        return sukses(data={"state": k["state"]}, message="OK", status_code=202)
    jumlah = -(-k["size"] // POTONGAN)
    kurang = [i for i in range(jumlah) if not (d / f"{i}.part").is_file()]
    if kurang:
        return gagal(message="The file has not arrived completely. Upload it again.", errors={"code": "MISSING_PARTS", "parts": kurang[:50]}, status_code=400)
    with open(d / "isi", "wb") as f:
        for i in range(jumlah):
            p = d / f"{i}.part"
            f.write(p.read_bytes())
            p.unlink()
    k = {**k, "state": "processing", "pid": os.getpid()}
    _tulis(d, k)
    threading.Thread(target=_kerjakan, args=(d, k, dict(current_user), body.sheets), name=f"je-upload-{upload_id[:8]}", daemon=True).start()
    return sukses(data={"state": "processing"}, message="OK", status_code=202)


@router.get("/import/parts/{upload_id}", summary="Keadaan upload bertahap (Supervisor ke atas)")
def keadaan(upload_id: str, current_user: Dict[str, Any] = Depends(_require_level_v1(3))):
    d = _milik(upload_id, current_user)
    k = _baca(d) if d else None
    if d is None or k is None:
        return gagal(**_TIDAK_ADA)
    if k["state"] == "processing" and not _hidup(k.get("pid")):      # backend dimatikan di tengah jalan
        k = {**k, "state": "done", "result": {"code": 503, "body": {"status": "error", "message": "The server was restarted while reading this file. Check Source Data, then upload it again if it is missing.", "errors": {"code": "INTERRUPTED"}}}}
        _tulis(d, k)
    return sukses(data={"state": k["state"], "result": k.get("result")}, message="OK")
