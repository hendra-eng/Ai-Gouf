"""Data kosong diterima dan ditandai, yang lebih lengkap menggantikan (data_versions) di tiap upload. Murni Python."""

from datetime import date, datetime
from decimal import Decimal as D
from types import SimpleNamespace as N

import pytest

from modules.assets_and_equity import asset_import_v1 as ai, asset_list as al, stock_list as sl
from modules.data_versions import kosong, pilih_versi
from modules.finance import ledger_items as li, opening_list as ol
from modules.transactions import newer_version as nv
from test_asset_list import buku
from test_ledger_items import ada, baru

T = date(2025, 12, 31)


def test_kosong_berbeda_dari_nol():
    assert all(kosong(v) for v in (None, "", " - ", "–", "N/A", float("nan"))) and not any(kosong(v) for v in (0, 0.0, "0", D(0), "A", date(2026, 1, 1)))


@pytest.mark.parametrize("lama, baru_, hasil, tindakan", [
    ({"qty": None, "value": None}, {"qty": 5, "value": 10}, {"qty": 5, "value": 10}, "update"),         # dilengkapi
    ({"qty": 5, "value": None}, {"qty": 7, "value": 10}, {"qty": 7, "value": 10}, "update"),            # versi terbaru
    ({"qty": 5, "value": 10}, {"qty": 7, "value": None}, {"qty": 5, "value": 10}, "keep"),              # lebih kosong: gagal mengganti
    ({"qty": 5, "value": None}, {"qty": None, "value": 9}, {"qty": 5, "value": 9}, "update"),           # saling melengkapi
    ({"qty": 5, "value": 10}, {"qty": 5, "value": 10}, {"qty": 5, "value": 10}, "same"),
    ({"qty": 5, "value": 10}, {"qty": 0, "value": 0}, {"qty": 0, "value": 0}, "update"),                # 0 adalah data
])
def test_pilih_versi(lama, baru_, hasil, tindakan):
    assert pilih_versi(lama, baru_, ("qty", "value")) == (hasil, tindakan)


def test_pelengkap_tidak_menghalangi_dan_tidak_dikosongkan():
    assert pilih_versi({"qty": 5, "unit": "Kg"}, {"qty": 6, "unit": "-"}, ("qty",), ("unit",)) == ({"qty": 6, "unit": "Kg"}, "update")


def test_daftar_stok_dengan_sel_kosong():
    raw = buku(("Stok", [["Kode Barang", "Nama Barang", "Kategori", "Stok", "Satuan", "Nilai"], [None, "MAKANAN", None, None, None, None], ["A1", "Teh", "Bar", None, "Kg", None], ["A2", "Gula", None, 5, "Kg", None],
                         ["A3", "Kopi", "Bar", None, None, 700], ["A4", "Habis", "Bar", 0, "Kg", 0], ["A2", "Gula", "Food", 2, "Kg", "-"]]))
    r = sl.baca(raw)
    assert [(i["code"], i["qty"], i["value"], i["category"]) for i in r["items"]] == [("A1", None, None, "Bar"), ("A2", D("7.0000"), None, "Food"), ("A3", None, D("700.00"), "Bar")] and not r["problems"]
    tanpa = buku(("Daftar", [["Kode Barang", "Nama Barang", "Satuan"], ["A1", "Teh", "Kg"]]))
    with pytest.raises(al.TidakTerbaca):
        sl.baca(tanpa)
    assert [(i["code"], i["qty"]) for i in sl.baca(tanpa, longgar=True)["items"]] == [("A1", None)]
    for bukan in ([["Tanggal", "Keterangan", "Jumlah"], [datetime(2026, 1, 1), "Transfer", 5]], [["Nama", "Alamat"], ["Budi", "Ubud"]]):
        with pytest.raises(al.TidakTerbaca):
            sl.baca(buku(("Mutasi", bukan)), longgar=True)


def test_tagihan_dengan_sel_kosong():
    r = ol.baca(buku(("Hutang", [["Nama Vendor", "No Invoice", "Tanggal", "Sisa"], ["CV A", "B-1", datetime(2025, 12, 1), None], ["CV A", "B-2", None, 50], ["CV A", None, datetime(2025, 12, 3), 20], ["CV A", None, datetime(2025, 12, 3), 20],
                                                   ["CV A", "B-3", datetime(2025, 12, 1), 0], [None, 7, None, None]])), "ap")
    isi = ol.gabung(r["items"])
    assert [(i["number"], i["date"], i["amount"]) for i in isi] == [("B-1", date(2025, 12, 1), None), ("B-2", None, D("50.00")), ("", date(2025, 12, 3), D("20.00")), ("", date(2025, 12, 3), D("20.00"))]


def kurang(a, *isian):
    return {**a, "missing": list(isian), "account_code": "2101"}


def test_tagihan_dilengkapi_lalu_tidak_dimundurkan():
    tgl = date(2025, 12, 9)
    lama = [kurang(ada("a", "B-101", 0, "file", tgl, "CV MAJU", False), "amount"), kurang(ada("b", "-", 40, "file", tgl, "CV MAJU", False), "number"), kurang(ada("c", "B-103", 70, "file", T, "CV MAJU", False), "date")]
    b = [baru("B-101", 100), baru("B-102", 40), {**baru("B-103", 0), "amount": None, "date": tgl}]
    li.rencana(lama, b, "file", False)
    assert [(i["action"], i["target"], i["number"], i["date"], i["amount"]) for i in b] == [("update", "a", "B-101", tgl, D(100)), ("update", "b", "B-102", tgl, D(40)), ("update", "c", "B-103", tgl, D(70))]
    lengkap = [kurang(ada("a", "B-101", 100, "file", tgl, "CV MAJU", False))]
    b = [{**baru("B-101", 0), "amount": None}]
    li.rencana(lengkap, b, "file", False)
    assert (b[0]["action"], b[0]["target"]) == ("keep", "a")
    b = [baru("B-101", 100)]
    li.rencana(lengkap, b, "file", False)
    assert b[0]["action"] == "same"
    b = [baru("B-101", 90)]
    li.rencana(lengkap, b, "ledger", False)                        # sumber yang lebih lemah tidak mengganti, hanya mengisi yang kosong
    assert b[0]["action"] == "keep"
    b = [baru("B-101", 90)]
    li.rencana([lama[0]], b, "ledger", False)
    assert (b[0]["action"], b[0]["amount"], b[0]["source"]) == ("update", D(90), "file")


def test_dua_tagihan_tanpa_nomor_tidak_salah_pasang():
    tgl = date(2025, 12, 9)
    lama = [kurang(ada("a", "-", 40, "file", tgl, "CV MAJU", False), "number"), kurang(ada("b", "-", 55, "file", tgl, "CV MAJU", False), "number")]
    b = [baru("B-9", 55), baru("B-8", 40), baru("B-7", 99)]
    li.rencana(lama, b, "file", False)
    assert [(i["action"], i["target"]) for i in b] == [("update", "b"), ("update", "a"), ("new", None)]
    b = [{**baru("B-6", 0), "amount": None}]                       # tanggalnya sama saja tidak cukup
    li.rencana(lama, b, "file", False)
    assert b[0]["action"] == "new"
    b = [{**baru("", 40)}, {**baru("", 55)}]
    li.rencana(lama, b, "file", False)
    assert [(i["action"], i["target"]) for i in b] == [("same", "a"), ("same", "b")]


def aset(id_, nama, beli=None, harga=None, kode="", **lain):
    return N(id=id_, name=nama, purchase_date=beli, cost=harga, asset_code=kode, **{**dict(status="active", is_draft=not (beli and harga), import_id="x", category_id=None, location=None, useful_life_months=None, residual_value=0,
                                                                                   opening_accumulated_depreciation=0, opening_accumulated_date=None), **lain})


def baris_aset(nama, beli=None, harga=None, kode="", akum=None):
    return {"name": nama, "purchase_date": beli, "cost": harga, "code": kode, "accumulated": akum, "location": "", "life_months": None, "residual": D(0)}


def test_aset_dilengkapi_tanpa_dobel():
    a, b = date(2025, 1, 5), date(2025, 2, 6)
    lama = [aset("1", "Kursi", a, D(100)), aset("2", "Kursi"), aset("3", "Meja", a), aset("4", "Laptop", a, D(900), "L-1")]
    file = [baris_aset("Kursi", b, D(120)), baris_aset("kursi", a, D(100)), baris_aset("Meja", a, D(50)), baris_aset("Laptop", b, D(950), "l-1"), baris_aset("Kursi", b, D(130))]
    c = ai.pasangkan(lama, file)
    assert {n: r.id for n, r in c.items()} == {0: "2", 1: "1", 2: "3", 3: "4"}                          # kursi ketiga memang aset baru
    assert ai._rencana(c[2], file[2], T, set(), {})[1] == "update" and ai._rencana(c[1], file[1], T, set(), {})[1] == "same"
    isi, t = ai._rencana(lama[3], baris_aset("Laptop", a), T, set(), {})
    assert t == "keep" and isi["cost"] == D(900)                                                           # harga tidak hilang
    assert ai._rencana(lama[3], file[3], T, {"4"}, {})[1] == "keep"                                         # sudah disusutkan


def versi(tgl, pihak, total, valid=True):
    return {**nv._isi(tgl, pihak, total), "valid": valid}


def test_transaksi_versi_baru():
    a = versi(date(2026, 1, 5), "PT A", 100)
    assert nv.pilih([versi(None, "PT A", 100, False)], a) == "replace"
    assert nv.pilih([a], versi(date(2026, 1, 5), "PT A", 150)) == "replace"
    assert nv.pilih([a], versi(date(2026, 1, 5), None, 150)) == "keep" and nv.pilih([a], versi(date(2026, 1, 5), "PT A", 100, False)) == "keep"
    assert nv.pilih([versi(None, "PT A", 100, False)], versi(None, "PT A", 100, False)) == "same"


def test_nomor_berganti_hanya_di_bulan_yang_dimuat_ulang():
    tr = lambda no, isi, berkas="f": dict(no=no, nomor=no, date=date(2026, 7, 5), isi=isi, berkas=berkas)  # noqa: E731
    lama = [tr(f"inv-{i}", ("pt a", 100 + i)) for i in range(4)]
    baru = [tr("inv-3b", ("pt a", 103))]
    assert [(i, l["no"], pasti) for i, l, pasti in nv.nomor_berganti(baru, lama, ["INV-0", "inv-1", "inv-2", "inv-3b"])] == [(0, "inv-3", True)]
    assert nv.nomor_berganti(baru, lama) == []                                                             # file lain: penjualan senilai sama bukan data ganda
    assert nv.nomor_berganti(baru, lama, ["inv-0", "inv-1", "inv-2", "inv-3"]) == []                       # nomor lamanya masih ada
    kembar = [*lama, tr("inv-9", ("pt a", 103))]
    assert [p for *_, p in nv.nomor_berganti(baru, kembar, ["inv-0", "inv-1", "inv-2"])] == [False]        # dua calon: ditanyakan, tidak ditebak


def test_top_item_naik_turun_hanya_kalau_ada_pembanding():
    from modules.assets_and_equity import inventory_v1 as inv
    mv = lambda t, i, qty, nilai, balik=False: N(tanggal=t, item=i, qin=max(D(qty), D(0)), qout=max(-D(qty), D(0)), vin=max(D(nilai), D(0)), vout=max(-D(nilai), D(0)), balik=balik)  # noqa: E731
    sep, okt, nov, per = date(2026, 9, 30), date(2026, 10, 31), date(2026, 11, 30), date(2026, 12, 31)
    sekali = [mv(sep, "a", 5, 50), mv(okt, "a", 2, 20), mv(okt, "a", -2, -20, True)]                 # dokumen Oktober dibatalkan: bukan perubahan
    assert inv._tanggal_berubah(sekali) == [sep] and inv._titik_banding([sep], per, "update") is None
    dua = inv._tanggal_berubah([*sekali, mv(nov, "a", 1, 10)])
    assert dua == [sep, nov] and [inv._titik_banding(dua, per, c) for c in ("update", "1m", "3m", "ytd")] == [sep, nov, sep, None]
    assert inv._perubahan(D(120), D(100), True) == (20.0, False) and inv._perubahan(D(75), D(100), True) == (-25.0, False)
    assert inv._perubahan(D(10), D(0), True) == (None, True) and inv._perubahan(D(10), D(0), False) == (None, False)
