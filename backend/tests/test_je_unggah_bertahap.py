"""Upload jurnal besar sepotong demi sepotong: alur, kondisi gagal, dan kepemilikan. Endpoint upload biasa diganti tiruan (tanpa database)."""
import time
import uuid
from contextlib import nullcontext

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from modules.api_response import gagal, sukses
from modules.auth.v1 import get_current_user_v1
from modules.transactions import je_unggah_bertahap_v1 as v

DASAR = "/api/v1/transactions/journal-entries/import/parts"


@pytest.fixture()
def alat(monkeypatch, tmp_path):
    terima = []

    async def unggah(file, management_client_id, sheets, current_user, _bergantian):
        isi = await file.read()
        terima.append((file.filename, management_client_id, isi))
        if isi.startswith(b"ledak"):
            raise RuntimeError("uji")
        return gagal(message="Rusak", errors={"code": "X"}, status_code=400) if isi.startswith(b"rusak") else sukses(data={"id": "1"}, message="Masuk", status_code=201)
    monkeypatch.setattr(v, "TEMPAT", tmp_path / "bagian")
    monkeypatch.setattr(v, "POTONGAN", 10)
    monkeypatch.setattr(v, "require_company", lambda *a, **k: None)
    monkeypatch.setattr(v.ganda, "kunci", lambda *a: nullcontext())
    monkeypatch.setattr(v.unggah, "upload_journal_entry_import", unggah)
    app = FastAPI()
    app.include_router(v.router)
    siapa = {"id": "a", "level": 5, "role": "tahap_5"}
    app.dependency_overrides[get_current_user_v1] = lambda: siapa
    return TestClient(app), terima, siapa


def _mulai(c, n):
    r = c.post(DASAR, json={"management_client_id": "k", "file_name": "b.xlsx", "size": n})
    assert r.status_code == 201, r.text
    return f"{DASAR}/{r.json()['data']['upload_id']}"


def _kirim(c, isi, urutan=None):
    u = _mulai(c, len(isi))
    for i in urutan or range(-(-len(isi) // 10)):
        assert c.put(f"{u}/{i}", content=isi[i * 10:(i + 1) * 10]).status_code == 200
    return u


def _hasil(c, u):
    assert c.post(f"{u}/finish", json={}).status_code == 202
    for _ in range(100):
        d = c.get(u).json()["data"]
        if d["state"] == "done":
            return d["result"]
        time.sleep(0.05)
    raise AssertionError("tidak selesai")


def test_isi_utuh_walau_potongan_acak_dan_dikirim_ulang(alat):
    c, terima, _ = alat
    isi = bytes(range(37))
    r = _hasil(c, _kirim(c, isi, [3, 0, 2, 0, 1]))
    assert r["code"] == 201 and r["body"]["data"] == {"id": "1"} and terima == [("b.xlsx", "k", isi)]


def test_finish_dua_kali_hanya_diproses_sekali(alat):
    c, terima, _ = alat
    u = _kirim(c, b"0123456789ab")
    _hasil(c, u)
    assert c.post(f"{u}/finish", json={}).status_code == 202 and len(terima) == 1


def test_penolakan_dan_kesalahan_disampaikan(alat):
    c, _, _ = alat
    assert _hasil(c, _kirim(c, b"rusak"))["body"]["message"] == "Rusak"
    r = _hasil(c, _kirim(c, b"ledak"))
    assert r["code"] == 500 and r["body"]["errors"]["code"] == "PROCESS_FAILED"


def test_potongan_salah_dan_file_terlalu_besar(alat):
    c, terima, _ = alat
    u = _mulai(c, 15)
    assert c.put(f"{u}/0", content=b"pendek").status_code == 400 and c.put(f"{u}/2", content=b"x").status_code == 400
    assert c.put(f"{u}/0", content=b"0123456789").status_code == 200
    r = c.post(f"{u}/finish", json={})
    assert r.status_code == 400 and r.json()["errors"]["code"] == "MISSING_PARTS" and not terima
    assert c.post(DASAR, json={"management_client_id": "k", "file_name": "b", "size": v.je_besar.MAKS_MB * 1048576 + 1}).status_code == 400


def test_milik_orang_lain_dan_server_mati(alat):
    c, _, siapa = alat
    u = _mulai(c, 5)
    d = v.TEMPAT / u.rsplit("/", 1)[1]
    v._tulis(d, {**v._baca(d), "state": "processing", "pid": 99999999})
    assert c.get(u).json()["data"]["result"]["body"]["errors"]["code"] == "INTERRUPTED"
    siapa["id"] = "b"
    assert c.get(u).status_code == 404 and c.get(f"{DASAR}/{uuid.uuid4()}").status_code == 404
