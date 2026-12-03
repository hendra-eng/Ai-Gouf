"""Cek akses klien di jalur data download Excel: Trial Balance, General Ledger, Adjustment, Isi AI, Saldo RK
(semuanya lewat v1._filter_pemilik)."""

import json
import os
import sys
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db_client as dbc  # noqa: E402
from modules.financial_statements import v1  # noqa: E402

KID = str(uuid.uuid4())


def _body(resp):
    return json.loads(resp.body)


def test_tanpa_akses_403_dan_tidak_ada_filter(monkeypatch):
    monkeypatch.setattr(dbc, "user_has_client_access", lambda uid, cid, role=None: False)
    filter_, err = v1._filter_pemilik(None, KID, {"id": str(uuid.uuid4()), "role": "tahap_2"})
    assert filter_ is None
    assert err.status_code == 403
    assert _body(err)["errors"]["code"] == "FORBIDDEN"


def test_dengan_akses_lolos_dan_args_dioper_benar(monkeypatch):
    dipanggil = []
    monkeypatch.setattr(dbc, "user_has_client_access", lambda uid, cid, role=None: dipanggil.append((uid, cid, role)) or True)
    filter_, err = v1._filter_pemilik(None, KID, {"id": "u1", "role": "tahap_2"})
    assert err is None and filter_["management_client_id"] == KID
    assert dipanggil == [("u1", KID, "tahap_2")]


def test_uuid_tidak_valid_tetap_400_dan_tidak_menyentuh_db(monkeypatch):
    monkeypatch.setattr(dbc, "user_has_client_access", lambda *a, **k: (_ for _ in ()).throw(AssertionError("tidak boleh dipanggil")))
    _, err = v1._filter_pemilik(None, "bukan-uuid", {"id": "u1", "role": "tahap_2"})
    assert err.status_code == 400


def test_tanpa_management_client_id_tidak_kena_cek_klien(monkeypatch):
    monkeypatch.setattr(dbc, "user_has_client_access", lambda *a, **k: (_ for _ in ()).throw(AssertionError("tidak boleh dipanggil")))
    uid = str(uuid.uuid4())
    filter_, err = v1._filter_pemilik(None, None, {"id": uid, "role": "tahap_2"})
    assert err is None and filter_["client_id"] == uid and filter_["management_client_id"] is None


def test_endpoint_tb_gl_adj_menjawab_403_tanpa_menyentuh_jurnal(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from modules.auth.v1 import get_current_user_v1
    from modules.financial_statements import adjustment_v1, general_ledger_v1, trial_balance_v1

    monkeypatch.setattr(dbc, "user_has_client_access", lambda uid, cid, role=None: False)

    def _jangan_dibaca(*a, **k):
        raise AssertionError("jurnal tidak boleh dibaca sebelum cek akses lolos")
    monkeypatch.setattr(dbc, "ambil_baris_jurnal_posted_transaksi", _jangan_dibaca)

    app = FastAPI()
    for m in (trial_balance_v1, general_ledger_v1, adjustment_v1):
        app.include_router(m.router)
    app.dependency_overrides[get_current_user_v1] = lambda: {"id": str(uuid.uuid4()), "role": "tahap_2"}
    c = TestClient(app)
    for path in ("/api/v1/reports/trial-balance", "/api/v1/reports/general-ledger", "/api/v1/reports/adjustment"):
        r = c.get(path, params={"management_client_id": KID, "year": 2026, "end_month": 3,
                                "start_date": "2026-01-01", "end_date": "2026-03-31"})
        assert r.status_code == 403, (path, r.status_code, r.text[:200])
        assert r.json()["errors"]["code"] == "FORBIDDEN"
