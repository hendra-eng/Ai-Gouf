"""Unit test ringkasan_core.py, status arus kas, dan cakupan segmen. Kontrak utamanya: angka Overview / Analytics /
Budget / Liabilities / Equity SAMA dengan halaman Financial Statements (tanpa DB)."""

from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from modules.financial_statements import mapped, ringkasan_core as rc, ringkasan_v1
from test_fs_mapped import ATURAN, BARIS, COA, _buku, _c, _j

HARI_INI = date(2026, 5, 20)
COA2 = COA + [
    _c("7101", "Pendapatan Bunga", "OTHER INCOME", "OTHER INCOME", "INTEREST", "std_other_income_interest"),
    _c("8101", "Beban Bunga Bank", "OTHER EXPENSE", "OTHER EXPENSE", "INTEREST", "std_other_expense_interest"),
    _c("8201", "Rugi Selisih Kurs", "OTHER EXPENSE", "OTHER EXPENSE", "FX", "std_other_expense_fx_loss"),
    _c("2201", "PPN Keluaran", "LIABILITY", "CURRENT LIABILITY", "TAXES", "std_liability_current_tax_vat"),
]
BARIS2 = (
    BARIS
    + _j(date(2026, 3, 5), "D1", ("1102", 25, 0), ("7101", 0, 25))
    + _j(date(2026, 3, 6), "D2", ("8101", 15, 0), ("1102", 0, 15))
    + _j(date(2026, 3, 7), "D3", ("8201", 5, 0), ("1102", 0, 5))
    + _j(date(2026, 3, 8), "D4", ("1201", 111, 0), ("4101", 0, 100), ("2201", 0, 11))
    + _j(date(2026, 9, 1), "FUTURE", ("1101", 9999, 0), ("4101", 0, 9999))  # sesudah "hari ini"
)


def _buku2(mapping=None):
    return mapped.Buku(BARIS2, mapped.susun_peta_akun(COA2, mapping or {}, ATURAN))


def test_laba_rugi_sama_dengan_halaman_profit_loss():
    b = _buku2()
    h = rc.susun_laporan_bulanan(b, 2026, HARI_INI)
    assert h["bulan_terakhir"] == 3
    lr = h["laba_rugi_bulanan"]
    for i, akhir in enumerate((date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31))):
        resmi = mapped.susun_laba_rugi(b, date(2026, 1, 1), akhir)
        revenue = next(r["total"] for r in resmi["rows"] if r.get("key") == "revenue")
        assert lr["total_pendapatan_ytd"][i] == revenue
        assert lr["laba_bersih_ytd"][i] == resmi["summary"]["net_profit"]["amount"]
        assert round(lr["total_pendapatan_ytd"][i] - lr["total_beban_ytd"][i], 2) == lr["laba_bersih_ytd"][i]
    assert lr["laba_bersih_ytd"][3:] == [0.0] * 9  # bulan tanpa data -> 0, bukan membawa angka Maret


def test_neraca_sama_dan_seimbang_termasuk_laba_tahun_lalu():
    b = _buku2()
    h = rc.susun_laporan_bulanan(b, 2026, HARI_INI)
    n = mapped.susun_neraca(b, date(2026, 3, 31))["totals"]
    bs = h["balance_sheet_bulanan"]
    assert (bs["total_aset"][2], bs["total_liabilitas"][2], bs["total_ekuitas"][2]) == (n["assets"], n["liabilities"], n["equity"])
    assert all(bs["balance"])
    assert h["trial_balance_bulanan"][rc.KODE_LABA_LALU]["per_bulan"][2] == 300
    # Kontrak frontend: ekuitas = jumlah akun EKUITAS + laba YTD.
    akun_ekuitas = sum(a["per_bulan"][2] for a in h["trial_balance_bulanan"].values() if a["kategori"] == "EKUITAS")
    assert round(akun_ekuitas + h["laba_rugi_bulanan"]["laba_bersih_ytd"][2], 2) == n["equity"]


def test_arus_kas_sama_dengan_metode_langsung():
    b = _buku2()
    ak = rc.susun_laporan_bulanan(b, 2026, HARI_INI)["arus_kas_bulanan"]
    resmi = mapped.susun_arus_kas_langsung(b, date(2026, 1, 1), date(2026, 3, 31))
    for kunci, seksi in (("operating_cf", "operating"), ("investing_cf", "investing"), ("financing_cf", "financing")):
        assert round(sum(m[kunci] for m in ak["per_bulan"]), 2) == resmi[seksi]["total"]
    assert ak["per_bulan"][2]["end_cash"] == resmi["ending_cash"]
    for m in ak["per_bulan"]:
        assert round(m["operating_cf"] + m["investing_cf"] + m["financing_cf"], 2) == m["net_change"]


def test_kpi_overview():
    k = {x["label"]: x for x in rc.susun_kpi(_buku2(), hari_ini=HARI_INI)["kartu"]}
    assert k["Total Revenue"]["nilai"] == 600  # Januari s.d. Maret
    assert k["Net Profit"]["nilai"] == mapped.susun_laba_rugi(_buku2(), date(2026, 1, 1), date(2026, 3, 31))["summary"]["net_profit"]["amount"]
    assert k["EBITDA"]["nilai"] == 300  # sebelum penyusutan 40
    assert k["Accounts Receivable"]["nilai"] == 611
    assert k["Accounts Payable"]["nilai"] == 200
    assert k["Tax Payable"]["nilai"] == 11
    assert k["Cash & Bank"]["nilai"] == mapped.susun_arus_kas(_buku2(), date(2026, 1, 1), date(2026, 3, 31))["ending_cash"]
    assert len(k) == 8


def test_kpi_laba_rugi_ytd_sama_dengan_profit_loss():
    """Jan + Feb + Mar, bukan bulan terakhir saja; pembandingnya tanggal yang sama tahun lalu."""
    b = mapped.Buku(
        BARIS2 + _j(date(2026, 1, 9), "Y1", ("1102", 700, 0), ("4101", 0, 700)) + _j(date(2026, 3, 31), "Y3", ("1102", 50, 0), ("4101", 0, 50))
        + _j(date(2025, 3, 15), "L1", ("1102", 400, 0), ("4101", 0, 400)) + _j(date(2025, 6, 1), "L2", ("1102", 9000, 0), ("4101", 0, 9000)),
        mapped.susun_peta_akun(COA2, {}, ATURAN))
    for hari_ini, sampai in ((HARI_INI, date(2026, 3, 31)), (date(2026, 3, 20), date(2026, 3, 20))):
        h = rc.susun_kpi(b, hari_ini=hari_ini)
        k = {x["label"]: x for x in h["kartu"]}
        kini = mapped.susun_laba_rugi(b, date(2026, 1, 1), sampai)
        lalu = mapped.susun_laba_rugi(b, date(2025, 1, 1), sampai.replace(year=2025))
        rev = lambda l: next(r["total"] for r in l["rows"] if r.get("key") == "revenue")  # noqa: E731
        assert h["sampai"] == sampai.isoformat()
        assert k["Total Revenue"]["nilai"] == rev(kini) >= 700
        assert k["Total Revenue"]["perubahan_persen"] == round((rev(kini) - rev(lalu)) / rev(lalu) * 100, 1)
        assert k["Net Profit"]["nilai"] == kini["summary"]["net_profit"]["amount"]
        assert k["Cash & Bank"]["nilai"] == mapped.susun_arus_kas(b, date(2026, 1, 1), sampai)["ending_cash"]
        assert (k["Total Revenue"]["pembanding"], k["Cash & Bank"]["pembanding"]) == ("last_year", "last_month_end")


def test_kpi_tanpa_pembanding_bukan_nol_persen():
    k = {x["label"]: x for x in rc.susun_kpi(_buku2(), hari_ini=HARI_INI)["kartu"]}
    assert k["Tax Payable"]["perubahan_persen"] is None
    assert rc._tahun_lalu(date(2028, 2, 29)) == date(2027, 2, 28) and rc._tahun_lalu(date(2025, 2, 28)) == date(2024, 2, 29)


def test_penggolongan_ikut_mapping_bukan_nama():
    coa = COA + [_c("6301", "Biaya Aneka", "EXPENSE", "OPERATING EXPENSE", "X", "std_expense_operating_depreciation"),
                 _c("6302", "Beban Renovation Interest Free", "EXPENSE", "OPERATING EXPENSE", "X", "std_other_expense_interest")]
    peta = mapped.susun_peta_akun(coa, {}, ATURAN)
    assert rc.ember_beban(peta["6301"]) == "da"
    assert rc.ember_beban(peta["6302"]) == "interest"
    assert mapped.peran_akun({**peta["2101"], "name": "Renovation Taxi"}) == "payable"  # standard code mengalahkan nama
    tanpa_kode = {**peta["2901"], "standard_account_code": None}
    assert mapped.peran_akun({**tanpa_kode, "name": "Renovation"}) is None  # "vat" di tengah kata bukan pajak
    assert mapped.peran_akun({**tanpa_kode, "name": "Hutang PPN"}) == "tax_payable"


def test_tahun_kosong_dan_awal_tahun_tanpa_transaksi():
    b = _buku2()
    assert rc.susun_laporan_bulanan(b, 2020, HARI_INI)["trial_balance_bulanan"] == {}
    assert rc.susun_laporan_bulanan(mapped.Buku([], {}), 2026, HARI_INI)["bulan_terakhir"] == 0
    assert rc.susun_kpi(mapped.Buku([], {}), hari_ini=HARI_INI)["kartu"][0]["nilai"] == 0
    awal_2027 = rc.susun_laporan_bulanan(b, 2027, date(2027, 1, 15))
    assert awal_2027["bulan_terakhir"] == 1 and awal_2027["balance_sheet_bulanan"]["total_aset"][0] != 0


def test_arus_kas_tanpa_akun_kas_tidak_dilaporkan_cocok():
    tanpa_kas = [a for a in ATURAN if a.get("cash_flow_category") != "CASH"]
    b = mapped.Buku(BARIS, mapped.susun_peta_akun(COA, {}, tanpa_kas))
    for fn in (mapped.susun_arus_kas, mapped.susun_arus_kas_langsung):
        c = fn(b, date(2026, 1, 1), date(2026, 3, 31))["check"]
        assert c["cash_accounts_mapped"] is False and c["reconciled"] is False
    c = mapped.susun_arus_kas(_buku(), date(2026, 1, 1), date(2026, 3, 31))["check"]
    assert c["cash_accounts_mapped"] and c["reconciled"]
    assert mapped.susun_arus_kas(mapped.Buku([], {}), date(2026, 1, 1), date(2026, 3, 31))["check"]["reconciled"]


def test_cakupan_segmen():
    c = mapped.cakupan_segmen(_buku(), date(2026, 1, 1), date(2026, 3, 31), "branch")
    assert not c["complete"]
    assert c["untagged_expense"] == 200 + 40 - 10 and c["untagged_income"] == 0
    # Semua yang tidak bertag + jumlah per cabang = laba perusahaan.
    b = _buku()
    d, s = date(2026, 1, 1), date(2026, 3, 31)
    per_cabang = sum(b.laba(d, s, ("branch", v)) for v in ("JKT", "BDG"))
    assert round(per_cabang + c["untagged_income"] - c["untagged_expense"], 2) == b.laba(d, s)


@pytest.fixture
def klien_http(monkeypatch):
    app = FastAPI()
    app.include_router(ringkasan_v1.router)
    app.dependency_overrides[ringkasan_v1.get_current_user_v1] = lambda: {"id": "u1", "role": "tahap_1"}
    monkeypatch.setattr(ringkasan_v1.fs_store, "buat_buku", lambda kid, pakai_cache=False: _buku2())
    return TestClient(app), monkeypatch


URL = "/api/v1/reports/financial-statements"
KID = "11111111-1111-1111-1111-111111111111"


def test_endpoint_bentuk_dan_akses(klien_http):
    http, mp = klien_http
    from modules.financial_statements import statements_v1
    mp.setattr(statements_v1.dbc, "user_has_client_access", lambda *a: True)
    mp.setattr(statements_v1.dbc, "get_management_client_by_id", lambda k: {"id": k})
    r = http.get(f"{URL}/monthly-summary", params={"management_client_id": KID, "year": 2026})
    assert r.status_code == 200 and "trial_balance_bulanan" in r.json()["data"]
    assert len(http.get(f"{URL}/overview-kpi", params={"management_client_id": KID}).json()["data"]["kartu"]) == 8
    mp.setattr(statements_v1.dbc, "user_has_client_access", lambda *a: False)
    for jalur in ("monthly-summary", "overview-kpi"):
        assert http.get(f"{URL}/{jalur}", params={"management_client_id": KID}).status_code == 403
