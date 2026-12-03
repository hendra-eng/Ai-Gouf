"""Poin 5 (susun_neraca gagal -> envelope 500, bukan 500 mentah), PPN di tax compliance, dan isolasi klien terpusat /api/v1."""

import os
import sys
import uuid
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db_client as dbc  # noqa: E402
from modules.auth import v1 as auth_v1  # noqa: E402
from modules.financial_statements import mapped, statements_v1  # noqa: E402

KID = str(uuid.uuid4())
USER = {"id": str(uuid.uuid4()), "role": "tahap_2"}


def _app():
    from fastapi import FastAPI
    app = FastAPI()
    app.include_router(statements_v1.router)
    app.dependency_overrides[auth_v1.get_current_user_v1] = lambda: USER
    return app


def _siapkan(monkeypatch):
    monkeypatch.setattr(dbc, "user_has_client_access", lambda *a, **k: True)
    monkeypatch.setattr(dbc, "get_management_client_by_id", lambda *a, **k: {"id": KID})
    monkeypatch.setattr(statements_v1, "_buku", lambda kid: object())

    def _meledak(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(mapped, "susun_neraca", _meledak)


def test_balance_sheet_gagal_susun_jadi_envelope_500(monkeypatch):
    from fastapi.testclient import TestClient
    _siapkan(monkeypatch)
    c = TestClient(_app(), raise_server_exceptions=False)
    r = c.get("/api/v1/reports/financial-statements/balance-sheet", params={"management_client_id": KID, "as_of": "2026-10-31"})
    assert r.status_code == 500 and r.json()["errors"]["code"] == "DB_ERROR"


def test_series_gagal_susun_jadi_envelope_500(monkeypatch):
    from fastapi.testclient import TestClient
    _siapkan(monkeypatch)
    c = TestClient(_app(), raise_server_exceptions=False)
    r = c.get("/api/v1/reports/financial-statements/balance-sheet/series", params={"management_client_id": KID, "dates": "2026-10-31"})
    assert r.status_code == 500 and r.json()["errors"]["code"] == "DB_ERROR"


def test_tax_dpp_tanpa_ppn_tidak_dibagi_111():
    # Fungsi yang dipakai tax_compliance_v1 untuk DPP kosong: seluruh gross = DPP bila PPN juga kosong.
    assert dbc.pecah_dpp_ppn_sales(1110.0, 0.0, 0.0)[0] == 1110.0
    assert dbc.pecah_dpp_ppn_sales(1110.0, 0.0, 110.0)[0] == 1000.0


def _req(path, query=""):
    from starlette.requests import Request
    return Request({"type": "http", "method": "GET", "path": path, "query_string": query.encode(), "headers": []})


def test_klien_id_dari_query_dan_path():
    assert auth_v1.klien_id_dari_request(_req("/api/v1/x", f"management_client_id={KID}")) == KID
    assert auth_v1.klien_id_dari_request(_req("/api/v1/x", f"client_id={KID}")) is None  # client_id ambigu: bukan "pasti klien"
    assert auth_v1.client_id_ambigu(_req("/api/v1/x", f"client_id={KID}")) == KID
    assert auth_v1.klien_id_dari_request(_req(f"/api/v1/management/coa/client/{KID}/codes")) == KID
    assert auth_v1.klien_id_dari_request(_req("/api/v1/management/coa/client/list")) is None
    assert auth_v1.klien_id_dari_request(_req("/api/v1/x")) is None


def test_klien_id_dimatikan_via_env(monkeypatch):
    monkeypatch.setenv("AKSES_KLIEN_V1_PARAM", "false")
    assert auth_v1.klien_id_dari_request(_req("/api/v1/x", f"management_client_id={KID}")) is None


def test_middleware_403_untuk_user_tanpa_akses(monkeypatch):
    import asyncio
    from starlette.requests import Request
    monkeypatch.setattr(dbc, "user_has_client_access", lambda *a, **k: False)
    monkeypatch.setattr(dbc, "get_management_client_by_id", lambda *a, **k: {"id": KID})  # KID memang id klien
    monkeypatch.setattr(auth_v1.auth, "decode_token", lambda t: USER)
    dipanggil = []

    async def _next(request):
        dipanggil.append(1)

    req = Request({"type": "http", "method": "GET", "path": "/api/v1/management/coa/unassigned",
                   "query_string": f"client_id={KID}".encode(), "headers": [(b"authorization", b"Bearer x")]})
    resp = asyncio.run(auth_v1.jwt_v1_middleware(req, _next))
    assert resp.status_code == 403 and not dipanggil
    monkeypatch.setattr(dbc, "user_has_client_access", lambda *a, **k: True)
    asyncio.run(auth_v1.jwt_v1_middleware(req, _next))
    assert dipanggil == [1]


def test_client_id_berisi_id_user_tidak_diblokir_middleware(monkeypatch):
    import asyncio
    from starlette.requests import Request
    monkeypatch.setattr(dbc, "user_has_client_access", lambda *a, **k: False)
    monkeypatch.setattr(dbc, "get_management_client_by_id", lambda *a, **k: None)  # bukan id klien
    monkeypatch.setattr(auth_v1.auth, "decode_token", lambda t: USER)
    dipanggil = []

    async def _next(request):
        dipanggil.append(1)

    req = Request({"type": "http", "method": "GET", "path": "/api/v1/transactions/journal-entry",
                   "query_string": f"client_id={USER['id']}".encode(), "headers": [(b"authorization", b"Bearer x")]})
    asyncio.run(auth_v1.jwt_v1_middleware(req, _next))
    assert dipanggil == [1]


def test_body_json_klien_tanpa_akses_403(monkeypatch):
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient
    monkeypatch.setattr(dbc, "user_has_client_access", lambda *a, **k: False)
    monkeypatch.setattr(dbc, "get_management_client_by_id", lambda *a, **k: {"id": KID})
    app = FastAPI(dependencies=[Depends(auth_v1.cek_akses_klien_body)])

    @app.middleware("http")
    async def _set_user(request, call_next):
        request.state.user = USER
        return await call_next(request)

    @app.post("/api/v1/x")
    def _x(payload: dict):
        return {"ok": True}

    c = TestClient(app, raise_server_exceptions=False)
    assert c.post("/api/v1/x", json={"management_client_id": KID}).status_code == 403
    assert c.post("/api/v1/x", json={"client_id": KID}).status_code == 403
    monkeypatch.setattr(dbc, "get_management_client_by_id", lambda *a, **k: None)
    assert c.post("/api/v1/x", json={"client_id": USER["id"]}).status_code == 200
    monkeypatch.setattr(dbc, "user_has_client_access", lambda *a, **k: True)
    assert c.post("/api/v1/x", json={"management_client_id": KID}).status_code == 200


def test_filter_pemilik_client_id_user_lain_403():
    from modules.financial_statements import v1
    lain = str(uuid.uuid4())
    _, err = v1._filter_pemilik(lain, None, USER)
    assert err.status_code == 403
    filter_, err = v1._filter_pemilik(USER["id"], None, USER)
    assert err is None and filter_["client_id"] == USER["id"]
    filter_, err = v1._filter_pemilik(lain, None, {"id": USER["id"], "role": "super_admin"})
    assert err is None
