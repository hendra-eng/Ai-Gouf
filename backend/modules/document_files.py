"""
modules/document_files.py
=========================
Simpan FILE ASLI yang di-upload user ke disk server, lalu daftarkan ke halaman Documents
(tabel management_documents). Dipakai oleh endpoint upload (rekening koran, sales/purchase import,
journal entry import) dan oleh halaman Documents sendiri.

Lokasi file: <backend>/uploads_documents/<client_id>/<2 huruf hash>/<hash>_<nama_file>
(ubah lewat env DOCUMENTS_DIR). Folder ini HARUS ikut di-backup, sama seperti database.

File yang sama persis (hash SHA-256 sama) untuk klien yang sama hanya disimpan SEKALI.
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import db_client as dbc
from .logging_config import get_module_logger

logger = get_module_logger("document_files")

BASE_DIR = Path(os.environ.get("DOCUMENTS_DIR") or (Path(__file__).resolve().parent.parent / "uploads_documents"))

_FORMAT = {
    "pdf": "PDF", "xlsx": "Excel", "xls": "Excel", "xlsm": "Excel", "csv": "CSV",
    "png": "Image", "jpg": "Image", "jpeg": "Image", "gif": "Image", "webp": "Image",
    "doc": "Word", "docx": "Word",
}


def _format_file(nama: str) -> str:
    return _FORMAT.get(nama.rsplit(".", 1)[-1].lower() if "." in nama else "", "PDF")


def _ukuran_teks(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} MB"
    if n >= 1_000:
        return f"{n / 1_000:.0f} KB"
    return f"{n} B"


def _nama_aman(nama: str) -> str:
    nama = Path(nama or "file").name
    return re.sub(r"[^A-Za-z0-9._\- ]+", "_", nama).strip()[:150] or "file"


def simpan_file_dokumen(
    client_id: str, filename: str, content: bytes, category: Optional[str] = "Other",
    source: Optional[str] = None, related_record: Optional[str] = None,
    uploaded_by: Optional[str] = None, status: str = "Processed", tags: Optional[str] = None,
) -> Dict[str, Any]:
    """Simpan file ke disk + catat di Documents. Melempar exception kalau gagal.
    Return {"id", "name", "created"}; created=False kalau file yang sama sudah tersimpan."""
    if not content:
        raise ValueError("File kosong.")
    kategori = category if category in dbc.DOCUMENT_CATEGORY_VALID else "Other"
    nama = (filename or "file").strip() or "file"
    h = hashlib.sha256(content).hexdigest()

    session = dbc.SessionLocal()
    try:
        ada = session.query(dbc.DocumentRow).filter(
            dbc.DocumentRow.client_id == client_id, dbc.DocumentRow.file_hash == h,
            dbc.DocumentRow.file_path.isnot(None),
        ).first()
        if ada is not None and Path(ada.file_path).is_file():
            return {"id": str(ada.id), "name": ada.name, "created": False}

        folder = BASE_DIR / str(client_id) / h[:2]
        folder.mkdir(parents=True, exist_ok=True)
        tujuan = folder / f"{h}_{_nama_aman(nama)}"
        tmp = tujuan.with_suffix(tujuan.suffix + ".tmp")
        tmp.write_bytes(content)
        os.replace(tmp, tujuan)

        row = dbc.DocumentRow(
            id=uuid.uuid4(), client_id=client_id, name=nama[:200], category=kategori,
            file_format=_format_file(nama), file_size=_ukuran_teks(len(content)),
            storage_url=None, uploaded_by=(uploaded_by or "")[:100] or None, status=status,
            tags=(tags or "")[:255] or None, related_record=(related_record or "")[:200] or None,
            file_path=str(tujuan), file_hash=h, source=(source or "")[:60] or None,
            created_at=datetime.now(), updated_at=datetime.now(),
        )
        session.add(row)
        session.commit()
        return {"id": str(row.id), "name": row.name, "created": True}
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def simpan_file_dokumen_aman(*args, **kwargs) -> Optional[Dict[str, Any]]:
    """Sama seperti simpan_file_dokumen, tapi TIDAK PERNAH melempar error (untuk dipanggil dari endpoint
    upload lain: gagal menyimpan arsip tidak boleh menggagalkan upload utamanya)."""
    try:
        return simpan_file_dokumen(*args, **kwargs)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Gagal menyimpan file ke Documents: {e}")
        return None


def user_label(user: Any) -> Optional[str]:
    if isinstance(user, dict):
        return user.get("nama") or user.get("username")
    return None


def ambil_file_dokumen(client_id: str, document_id: str):
    """Return (Path file, nama dokumen). ValueError kalau tidak ada / file fisik hilang."""
    try:
        doc_uuid = uuid.UUID(str(document_id))
    except ValueError:
        raise ValueError("Dokumen tidak ditemukan untuk client ini.")
    session = dbc.SessionLocal()
    try:
        row = session.query(dbc.DocumentRow).filter(
            dbc.DocumentRow.id == doc_uuid, dbc.DocumentRow.client_id == client_id
        ).first()
        if row is None:
            raise ValueError("Dokumen tidak ditemukan untuk client ini.")
        if not row.file_path:
            raise ValueError("Dokumen ini tidak punya file tersimpan (hanya metadata).")
        p = Path(row.file_path).resolve()
        if BASE_DIR.resolve() not in p.parents or not p.is_file():
            raise ValueError("File dokumen tidak ditemukan di server.")
        return p, row.name
    finally:
        session.close()
