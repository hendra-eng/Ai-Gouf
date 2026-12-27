"""
modules/kompres_json.py
=======================
Mengompres jawaban JSON besar (daftar puluhan ribu jurnal / tagihan: 30 MB menjadi 2-3 MB) bila browser mendukung gzip.

Sengaja HANYA jawaban `application/json` yang dikirim utuh dalam satu potongan: token AI yang mengalir (text/event-stream) dan
unduhan file tidak disentuh, jadi tidak pernah tertahan. Jawaban yang sudah punya Content-Encoding juga dilewati.
"""

from __future__ import annotations

import asyncio
import gzip

BATAS = 50_000


class KompresJson:
    def __init__(self, app, batas: int = BATAS):
        self.app, self.batas = app, batas

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or b"gzip" not in dict(scope["headers"]).get(b"accept-encoding", b"").lower():
            return await self.app(scope, receive, send)
        tunda = None

        async def kirim(pesan):
            nonlocal tunda
            if pesan["type"] == "http.response.start":
                h = {k.lower(): v for k, v in pesan["headers"]}
                if h.get(b"content-type", b"").startswith(b"application/json") and b"content-encoding" not in h and int(h.get(b"content-length", b"0")) >= self.batas:
                    tunda = pesan          # kepala dikirim bersama isinya, sesudah ukurannya diketahui
                    return
            elif tunda is not None:
                awal, tunda = tunda, None
                isi = pesan.get("body", b"")
                if not pesan.get("more_body"):
                    isi = await asyncio.to_thread(gzip.compress, isi, 4)
                    awal = {**awal, "headers": [(k, v) for k, v in awal["headers"] if k.lower() != b"content-length"]
                            + [(b"content-length", str(len(isi)).encode()), (b"content-encoding", b"gzip"), (b"vary", b"Accept-Encoding")]}
                    pesan = {**pesan, "body": isi}
                await send(awal)
            await send(pesan)

        await self.app(scope, receive, kirim)
