"""Upload invoice / bill saldo awal (opening_list), pencocokannya dengan pembayaran, dan daftar stok (stock_list). Murni Python."""

from datetime import date, datetime
from decimal import Decimal as D

import pytest

from modules.assets_and_equity import stock_list as sl
from modules.assets_and_equity.asset_list import TidakTerbaca
from modules.finance import control_check as cc, journal_items as ji, opening_list as ol
from test_asset_list import buku

T = date(2025, 12, 31)


def test_daftar_invoice_satu_baris_per_invoice():
    r = ol.baca(buku(("GL", [["Tanggal", "Nomor", "Keterangan", "Nilai"], [datetime(2026, 1, 1), "A1", "x", 5]]), ("Piutang", [
        ["PT CONTOH"], ["No", "Nama Pelanggan", "No Invoice", "Tanggal Invoice", "Jatuh Tempo", "Total", "Sisa Tagihan"],
        [1, "Toko  A", "INV/1/XII/2025", datetime(2025, 12, 5), datetime(2026, 1, 5), 500, 300], [2, "Toko A", "INV/1/XII/2025", datetime(2025, 12, 5), None, 100, 100],
        [3, "Toko B", "INV/2", "31/12/2025", None, 70, 0], [4, "Toko C", None, datetime(2025, 12, 1), None, 10, 10], [5, "Toko D", 1021.0, datetime(2026, 1, 2), None, 9, 9], [None, "Total", None, None, None, 680, 410]])), "ar")
    assert r["sheet"] == "Piutang" and [(p["row"], p["reason"]) for p in r["problems"]] == []
    ok, telat = ol.lewat_tanggal(ol.gabung(r["items"]), T)
    assert [(i["party"], i["number"], i["amount"], i["due_date"]) for i in ok] == [("Toko A", "INV/1/XII/2025", D("400.00"), date(2026, 1, 5)), ("Toko C", "", D("10.00"), None)]      # tanpa nomor tetap diterima
    assert [t["name"] for t in telat] == ["1021"]


def test_daftar_bill_dikelompokkan_per_vendor():
    r = ol.baca(buku(("Hutang Usaha", [["Tanggal", "Transaksi", "Nomor", "Jatuh Tempo", "Jumlah", "Sisa Tagihan"], ["CV Maju"], [datetime(2025, 11, 3), "Purchase Invoice", "AP11/7", None, "1.500.000", "1.500.000"],
                                       ["Total CV Maju", None, None, None, None, 1500000], ["UD Dua"], [datetime(2025, 12, 3), "Purchase Invoice", "AP12/8", None, 20, 20]])), "ap")
    assert [(i["party"], i["number"], i["amount"]) for i in r["items"]] == [("CV Maju", "AP11/7", D("1500000.00")), ("UD Dua", "AP12/8", D("20.00"))]
    with pytest.raises(TidakTerbaca):      # buku besar bukan daftar tagihan
        ol.baca(buku(("GL", [["Tanggal", "Nomor", "Keterangan", "Nilai"], [datetime(2026, 1, 1), "A1", "x", 5]])), "ap")


def test_pembayaran_terpasang_ke_tagihan_saldo_awal():
    awal = ji.Item(ji.AWAL, "o", "imp", "AP 12-39", None, date(2025, 12, 9), "CV MAJU", D(100), "2101", "", None, ref="AP 12-39")
    bayar = ji.Item(ji.JE, "b", "d", "JE-1", None, date(2026, 1, 15), ji.TANPA_NAMA, D(-100), "2101", "", "Purchase Payment #AP12/39")
    ji.pasangkan([bayar, awal])
    assert awal.sisa == bayar.sisa == 0 and bayar.pihak == "CV MAJU"
    docs = ji.ke_dokumen([awal, bayar])
    jurnal = {("journal_entry", "ob"): {"net": D(-100), "date": T, "document_no": "OB", "party": None, "description": None},
              ("journal_entry", "d"): {"net": D(100), "date": bayar.tanggal, "document_no": "JE-1", "party": None, "description": None}}
    assert cc.pasangkan(docs, date(2026, 12, 31), "ap", jurnal, {"ob": ("Opening Balance", None), "d": ("Import", None)}, "Opening Balance") == []


def test_daftar_stok():
    r = sl.baca(buku(("Ending Stock Sep", [["Inventory valuation 30/09/2026"], ["No", "Kode Barang", "Barang", "Stok di Tangan", "Unit", "Harga Rata-Rata", "Nilai", "Mapping Category"],
                                           [1, "BAR-1", "Teh", 12.5, "Kg", 100, 1250, "Bar"], [2, "BAR-1", "Teh", 0.5, "Kg", 100, 50, "Bar"], [3, "X", "Air", -5, "l", 0, None, None], [4, "Y", "Kosong", 0, "l", 9, None, 0], [None, None, "Total", None, None, None, 1300, None]])))
    assert r["as_of"] == date(2026, 9, 30) and [(i["code"], i["qty"], i["value"], i["unit"], i["category"]) for i in r["items"]] == [("BAR-1", D("13.0000"), D("1300.00"), "Kg", "Bar")]
    assert [p["name"] for p in r["problems"]] == ["Air"]
    r = sl.baca(buku(("Stock", [["Item Name", "Quantity", "Unit Cost", "Date"], ["Cup", 200, 1500, datetime(2026, 11, 30)]])))
    assert (r["items"][0]["value"], r["as_of"]) == (D("300000.00"), date(2026, 11, 30))


def test_nama_pihak_dari_akun_per_pelanggan():
    akun = {"1": "Piutang - ASF", "2": "Piutang - CSDI", "3": "Piutang - Lain-lain", "4": "Piutang Usaha - USD", "5": "Piutang Karyawan", "6": "Hutang Pajak - Pph 21", "7": "Hutang Usaha: PT Maju"}
    assert ji.pihak_dari_akun(akun) == {"1": "ASF", "2": "CSDI", "7": "PT MAJU"}
    assert ji.pihak_dari_akun({"1": "Piutang - Tokopedia", "4": "Piutang Usaha"}) == {}      # satu akun saja: bisa jadi hanya nama golongan
    from modules.finance import opening_items_v1 as oi
    h = oi._saldo_per_pihak(akun, {k: D(100) for k in akun}, [{"account_code": "1", "amount": D(100)}], [{"account": "2", "amount": D(30)}], T)
    assert [(x["party"], x["amount"], x["account"]) for x in h] == [("CSDI", D(70), "2"), ("PT MAJU", D(100), "7")]
