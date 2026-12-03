"""Tes: (1) cek akses klien di statements_v1._klien, (2) pecah DPP/PPN invoice Sales."""
import uuid

import pytest

import db_client as dbc
from modules.financial_statements import statements_v1 as sv


# ---------- 1) akses klien ----------

KID = str(uuid.uuid4())


def test_klien_tolak_user_tanpa_akses(monkeypatch):
    monkeypatch.setattr(dbc, "user_has_client_access", lambda uid, cid, role=None: False)
    monkeypatch.setattr(dbc, "get_management_client_by_id", lambda cid: {"id": cid})
    with pytest.raises(sv.GagalValidasi) as e:
        sv._klien(KID, {"id": "u1", "role": "tahap_2"})
    assert e.value.status_code == 403 and e.value.code == "FORBIDDEN"


def test_klien_403_sama_untuk_klien_tidak_ada(monkeypatch):
    # user tanpa akses tidak boleh bisa membedakan klien ada / tidak ada
    monkeypatch.setattr(dbc, "user_has_client_access", lambda uid, cid, role=None: False)
    monkeypatch.setattr(dbc, "get_management_client_by_id", lambda cid: None)
    with pytest.raises(sv.GagalValidasi) as e:
        sv._klien(KID, {"id": "u1", "role": "tahap_2"})
    assert e.value.status_code == 403


def test_klien_lolos_kalau_punya_akses(monkeypatch):
    monkeypatch.setattr(dbc, "user_has_client_access", lambda uid, cid, role=None: True)
    monkeypatch.setattr(dbc, "get_management_client_by_id", lambda cid: {"id": cid})
    assert sv._klien(KID, {"id": "u1", "role": "tahap_2"}) == KID


def test_klien_404_kalau_punya_akses_tapi_klien_tidak_ada(monkeypatch):
    monkeypatch.setattr(dbc, "user_has_client_access", lambda uid, cid, role=None: True)
    monkeypatch.setattr(dbc, "get_management_client_by_id", lambda cid: None)
    with pytest.raises(sv.GagalValidasi) as e:
        sv._klien(KID, {"id": "u1", "role": "tahap_5"})
    assert e.value.status_code == 404


def test_klien_uuid_invalid():
    with pytest.raises(sv.GagalValidasi) as e:
        sv._klien("bukan-uuid", {"id": "u1", "role": "tahap_5"})
    assert e.value.code == "INVALID_MANAGEMENT_CLIENT_ID"


# ---------- 2) pecah DPP / PPN ----------

@pytest.mark.parametrize("gross,dpp,ppn,harapan", [
    (1_110_000, 1_000_000, 110_000, (1_000_000, 110_000)),   # lengkap
    (1_110_000, 1_000_000, 0, (1_000_000, 110_000)),         # ppn kosong -> selisih
    (1_110_000, 0, 110_000, (1_000_000, 110_000)),           # dpp kosong -> gross - ppn
    (500_000, 0, 0, (500_000, 0.0)),                         # non-PPN: TIDAK ada utang PPN palsu
    (0, 0, 0, (0, 0.0)),
])
def test_pecah_dpp_ppn(gross, dpp, ppn, harapan, monkeypatch):
    monkeypatch.delenv("FS_ASUMSI_PPN_11_BILA_KOSONG", raising=False)
    d, p = dbc.pecah_dpp_ppn_sales(gross, dpp, ppn)
    assert (d, p) == harapan
    assert d + p == gross  # jurnal seimbang


def test_pecah_dpp_ppn_flag_legacy(monkeypatch):
    monkeypatch.setenv("FS_ASUMSI_PPN_11_BILA_KOSONG", "true")
    d, p = dbc.pecah_dpp_ppn_sales(1_110_000, 0, 0)
    assert (d, p) == (1_000_000, 110_000)
