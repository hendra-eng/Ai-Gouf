"""Jawaban JSON: penyandi cepat memberi hasil yang sama, kompresi hanya untuk JSON besar yang utuh."""
import asyncio
import gzip
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi.encoders import jsonable_encoder

from modules.api_response import sukses, sukses_daftar
from modules.kompres_json import KompresJson


def test_isi_sama_dengan_jsonable_encoder():
    data = {"a": Decimal("5"), "b": Decimal("5.25"), "c": date(2026, 1, 2), "d": datetime(2026, 1, 2, tzinfo=timezone.utc), "e": UUID(int=7), "f": {1, 1}, "g": (1, None), "h": "é"}
    assert json.loads(sukses(data).body)["data"] == json.loads(json.dumps(jsonable_encoder(data)))
    assert json.loads(sukses({date(2026, 1, 1): 1}).body)["data"] == {"2026-01-01": 1}
    assert json.loads(sukses_daftar([{"a": None, "b": 0, "c": ""}]).body)["data"] == [{"b": 0, "c": ""}]


def _panggil(jenis, potongan, terima=b"gzip, br"):
    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", jenis), *([(b"content-length", str(len(potongan[0])).encode())] if len(potongan) == 1 else [])]})
        for i, p in enumerate(potongan):
            await send({"type": "http.response.body", "body": p, "more_body": i < len(potongan) - 1})
    keluar = []

    async def send(m):
        keluar.append(m)
    asyncio.run(KompresJson(app)({"type": "http", "headers": [(b"accept-encoding", terima)]}, None, send))
    return dict(keluar[0]["headers"]), [m["body"] for m in keluar[1:]]


def test_kompresi_hanya_json_besar_yang_utuh():
    besar = b'{"x":"' + b"a" * 60_000 + b'"}'
    kepala, isi = _panggil(b"application/json", [besar])
    assert kepala[b"content-encoding"] == b"gzip" and gzip.decompress(isi[0]) == besar and int(kepala[b"content-length"]) == len(isi[0])
    for args in ((b"application/json", [b"{}"]), (b"text/event-stream", [besar]), (b"text/event-stream", [b"a", b"b"]), (b"application/pdf", [besar]), (b"application/json", [besar], b"identity")):
        kepala, isi = _panggil(*args)
        assert b"content-encoding" not in kepala and isi == args[1]
