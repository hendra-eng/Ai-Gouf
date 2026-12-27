"""
modules/api_response.py
========================
Amplop (envelope) response standar untuk endpoint REST API versi baru
(grup /api/v1/...):

    {
        "status": "success" | "error",
        "message": "...",
        "data": <apa saja, null kalau error>,
        "errors": <detail error, null kalau sukses>
    }

Dipakai supaya konsumen API (frontend, dokumentasi, integrasi pihak
ketiga) selalu tahu bentuk response tanpa harus baca kode tiap endpoint.

Endpoint LAMA (semua yang bukan di bawah /api/v1/...) SENGAJA TIDAK
diubah ke format ini -- sudah dipakai frontend dengan bentuk response
masing-masing, mengubahnya berisiko breaking change di luar scope fitur
auth ini.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse


def _lain(o: Any) -> Any:
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    if isinstance(o, Decimal):
        return int(o) if isinstance(o.as_tuple().exponent, int) and o.as_tuple().exponent >= 0 else float(o)   # sama dengan jsonable_encoder
    return jsonable_encoder(o)


class _Json(JSONResponse):
    """Isi yang sudah berupa dict / list biasa langsung ditulis; jsonable_encoder (5x lebih lama daripada menyusun datanya sendiri
    untuk daftar besar) hanya untuk nilai yang memerlukannya."""

    def render(self, content: Any) -> bytes:
        try:
            return json.dumps(content, default=_lain, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError):   # mis. kunci dict berupa tanggal
            return super().render(jsonable_encoder(content))


def sukses(data: Any = None, message: str = "OK", status_code: int = 200) -> JSONResponse:
    """Bungkus response sukses ke amplop standar."""
    return _Json(
        status_code=status_code,
        content={
            "status": "success",
            "message": message,
            "data": data,
            "errors": None,
        },
    )


def sukses_daftar(data: Any, message: str = "OK") -> JSONResponse:
    """Amplop yang sama untuk daftar puluhan ribu baris: kolom kosong tidak ikut dikirim, pemanggil mengisinya sebagai null."""
    return sukses([{k: v for k, v in d.items() if v is not None} for d in data], message)


def gagal(
    message: str = "Terjadi kesalahan.",
    errors: Optional[Any] = None,
    status_code: int = 400,
) -> JSONResponse:
    """Bungkus response gagal ke amplop standar."""
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "error",
            "message": message,
            "data": None,
            "errors": jsonable_encoder(errors) if errors is not None else None,
        },
    )
