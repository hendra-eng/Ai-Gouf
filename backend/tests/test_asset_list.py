"""Upload daftar aset: pembaca Excel (asset_list) dan akumulasi awal per tanggal (fixed_assets_v1.Aset). Murni Python."""

from datetime import date, datetime
from decimal import Decimal as D
from io import BytesIO
from types import SimpleNamespace

import pytest
from openpyxl import Workbook

from modules.assets_and_equity import asset_list as al, fixed_assets_v1 as fa

J26 = ["NO ACCOUNT", "TYPE", "DESCRIPTION", "CODE", "PURCHASE DATE", "MONTH", "DEPRECIATION DATE", "ESTIMATE LIFE", "DEP. RATE", "PRICE", "DEP/MONTH",
       "AKUM. PENY. 2025", "JAN", "FEB", "MAR", "AKM. PENY. 2026", "NB. 2026"]


def buku(*sheets):
    w = Workbook()
    w.remove(w.active)
    for nama, baris in sheets:
        s = w.create_sheet(nama)
        for r in baris:
            s.append(r)
    f = BytesIO()
    w.save(f)
    return f.getvalue()


def aset(nama="Kursi", kode=10003, harga=1200, akum=600, beli=datetime(2025, 7, 31), feb=20, mar=0, akun="1-10708"):
    return [akun, "Furniture", nama, kode, beli, 7, beli, 5, 0.2, harga, 20, akum - 40, 20, feb, mar, akum, harga - akum]


def daftar(*baris):
    return [["total"], ["FIX ASSETS"] + [None] * 11 + [2026, 2026, 2026], J26, *baris, [None, None, "TOTAL", None, None, None, None, None, None, 9999], ["LIST FA", 1, 2]]


def test_baca_daftar_aset_dan_bulan_akumulasi():
    r = al.baca(buku(("COA", [["Account", "Name"]]), ("LIST FA", daftar(aset(feb=0, akum=580))), ("LIST FIX ASSETS 2026", daftar(aset(), aset("Meja", None)))))
    assert r["sheet"] == "LIST FIX ASSETS 2026" and r["sheets"] == ["LIST FA", "LIST FIX ASSETS 2026"] and r["accumulated_to"] == date(2026, 2, 28)
    a = r["assets"][0]
    assert (a["name"], a["code"], a["group"], a["life_months"], a["cost"], a["accumulated"], a["purchase_date"]) == ("Kursi", "10003", "1-10708", 60, D("1200.00"), D("600.00"), date(2025, 7, 31))
    assert len(r["assets"]) == 2 and not r["problems"]


def test_baris_bermasalah_dilaporkan_dan_file_lain_ditolak():
    r = al.baca(buku(("Aset", daftar(aset(), aset("Tanpa tanggal", beli=None), aset("Lebih", harga=100), aset("Gratis", harga=0)))))
    assert [p["reason"] for p in r["problems"]] == ["accumulated depreciation is higher than the price", "price is zero or below"]
    assert [(a["name"], a["purchase_date"] is None) for a in r["assets"]][1] == ("Tanpa tanggal", True) and len(r["assets"]) == 2      # tanpa tanggal: diterima, masuk Draft
    for isi in (b"bukan excel", buku(("Sheet1", [["Tanggal", "Keterangan"], ["x", "y"]]))):
        with pytest.raises(al.TidakTerbaca):
            al.baca(isi)


def test_judul_indonesia_tanpa_kolom_bulan():
    r = al.baca(buku(("Daftar Aset", [["Nama Aset", "Tanggal Perolehan", "Harga Perolehan", "Umur (bulan)", "Kategori", "Akumulasi Penyusutan"], ["Laptop", "05/01/2026", "12.000.000", 48, "Komputer", 500000]])))
    a = r["assets"][0]
    assert (a["purchase_date"], a["cost"], a["life_months"], a["group"], a["accumulated"]) == (date(2026, 1, 5), D("12000000.00"), 48, "Komputer", D("500000.00")) and r["accumulated_to"] is None


def test_kode_unik_dan_kunci():
    assert al.kode_unik(["10003", "10003", "", "10003", "A1", ""], {"FA-0007", "a1"}) == ["10003", "10003-2", "FA-0008", "10003-3", "A1-2", "FA-0009"]
    assert al.kunci(" Kursi  A", date(2026, 1, 1), D("10")) == al.kunci("kursi a", date(2026, 1, 1), "10.00")


def _aset(sampai, akum="600", mulai=date(2025, 7, 31), harga="1200", **k):
    r = SimpleNamespace(id="a", cost=D(harga), residual_value=D(0), opening_accumulated_depreciation=D(akum), opening_accumulated_date=sampai, purchase_date=mulai, depreciation_start_date=mulai,
                        useful_life_months=60, useful_life_years=5, depreciation_method="straight_line", status="active", **k)
    return fa.Aset(row=r, kategori=None)


def test_akumulasi_awal_mundur_per_bulan():
    a = _aset(date(2026, 11, 30), akum="340")                     # 17 bulan x 20
    assert [a.akumulasi(t) for t in (date(2027, 1, 5), date(2026, 11, 30), date(2026, 11, 29), date(2026, 10, 31), date(2025, 7, 31), date(2025, 6, 30))] == [340, 340, 320, 320, 20, 0]
    assert a.susut_awal(date(2026, 1, 1), date(2026, 12, 31)) == 220 and a.susut_awal(date(2026, 12, 1), date(2026, 12, 31)) == 0
    assert _aset(date(2026, 11, 30), akum="60").akumulasi(date(2026, 10, 31)) == 40 and _aset(date(2026, 11, 30), akum="60").akumulasi(date(2026, 6, 30)) == 0   # baru dibukukan 3 bulan terakhir
    assert _aset(None).akumulasi(date(2026, 1, 1)) == 600 and _aset(None).susut_awal(date(2026, 1, 1), date(2026, 12, 31)) == 0                              # aturan lama tidak berubah


def test_judul_dua_tingkat_dan_umur_ue():
    judul = ["No", "COA", "Keterangan Akun", "Tanggal Transaksi", "Tanggal Penyusutan", "Keterangan", "PRICE", "UE", "PENYUSUTAN 2025", None, "AKUM PENYU 2025", "PENYUSUTAN 2026", None, None, "AKUM PENYU 2026"]
    bulan = [None] * 8 + ["NOV", "DES", None, "JAN", "FEB", "MAR", None]
    beli = datetime(2025, 11, 1)
    r = al.baca(buku(("FA FIX", [["DAFTAR FIXED ASSETS"], judul, bulan, [1, 181001, "Aktiva tetap", beli, beli, "Laptop", 4800, 4, 100, 100, 200, 100, 100, None, 400]])))
    assert r["accumulated_to"] == date(2026, 2, 28) and r["assets"][0]["life_months"] == 48 and r["assets"][0]["accumulated"] == D(400) and r["assets"][0]["name"] == "Laptop"


def test_nama_akun_dan_uraian_aset_menang_dari_kelompok():
    k = al._kolom(("No.", "KELOMPOK", "ACCOUNT NAME", "CODE", "DESCRIPTION OF ASSETS", "PURCHASE DATE", "PRICE"))
    assert (k["type"], k["name"], k["code"], k["cost"]) == (2, 4, 3, 6)
    assert al._kolom(("KELOMPOK", "NAMA ASET"))["type"] == 0
