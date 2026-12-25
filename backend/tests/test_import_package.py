"""Impor satu file untuk semua modul: membaca file, mengenali sheet, merapikan isi (tanpa database)."""
import sys
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules" / "transactions"))
import import_package_policy as k  # noqa: E402

BAWAAN = {"accounts": {"account_receivable": "1201", "sales_revenue": "4101", "sales_tax_payable": "2201", "account_payable": "2101", "purchase_cogs": "5101"}, "customers": {"toko maju": {"terms": "14 days"}}, "branch": None}


def xlsx(**sheets):
    w = Workbook()
    w.remove(w.active)
    for nama, rows in sheets.items():
        s = w.create_sheet(nama.replace("_", " "))
        for r in rows:
            s.append(r)
    f = BytesIO()
    w.save(f)
    return f.getvalue()


def bagian(nama="uji.xlsx", **sheets):
    return k.kenali(k.baca_file(xlsx(**sheets), nama))


def dokumen(b, mapping=None):
    return k.susun_dokumen(b["module"], b, mapping or b["mapping"], BAWAAN)


JURNAL = ["No", "Tanggal", "No Voucher", "Kode Akun #", "Nama Perkiraan", "Keterangan", "DR", "CR"]


def test_tiap_sheet_ke_modulnya_dan_laporan_dilewati():
    b = bagian(Laba_Rugi=[["PT X"], ["Pendapatan", 5]], Penjualan=[["No Invoice", "Tanggal", "Customer", "Nominal"], ["A", date(2026, 1, 2), "B", 1]],
               Pembelian_Jan=[["No Bukti", "Tgl", "Supplier", "Jumlah"], ["A", date(2026, 1, 2), "B", 1]], Kas_Bank=[["Reference", "Date", "Bank Account", "Offset Account", "Masuk", "Keluar"], ["A", date(2026, 1, 2), "1", "2", 1, None]],
               Jurnal_Umum=[JURNAL, [1, date(2026, 1, 2), "J1", "6101", "x", "y", 1, 0]], Kosong=[])
    assert [x["module"] for x in b] == [None, "sales", "purchase", "bank-cash", "journal-entry", None]
    assert "totals" in b[0]["reason"]


def test_judul_kolom_di_bawah_kop_dan_no_voucher_menang_atas_no():
    b = bagian(Sheet1=[["PT X"], ["Periode Jan"], [None], JURNAL, [1, date(2026, 1, 2), "J1", "6101", "x", "y", 1, 0]])[0]
    assert (b["header_row"], b["module"], b["mapping"]["reference"], b["mapping"]["account"]) == (4, "journal-entry", "No Voucher", "Kode Akun #")


def test_sheet_kas_berisi_debit_kredit_tetap_jurnal():
    assert bagian(Kas=[JURNAL, [1, date(2026, 1, 2), "J1", "6101", "x", "y", 1, 0]])[0]["module"] == "journal-entry"


def test_sheet_campuran_dipecah_menurut_kolom_module():
    h = ["Module", "Reference", "Date", "Customer Name", "Vendor", "Amount"]
    b = bagian(Transaksi=[h, ["Sales", "S1", date(2026, 1, 2), "B", None, 1], ["Pembelian", "P1", date(2026, 1, 2), None, "C", 1], ["Payroll", "Y1", date(2026, 1, 2)]])
    assert [(x["module"], len(x["rows"])) for x in b] == [("sales", 1), ("purchase", 1), (None, 1)]


def test_jurnal_diisi_dari_baris_atas_dan_baris_judul_total_dilewati():
    b = bagian(Jurnal=[JURNAL, ["JURNAL A"], [None, date(2026, 1, 2), "J1", "6101", "x", "y", 100, 0], [None, None, None, "1101", "x", None, 0, 100], ["TOTAL", None, None, None, None, None, 100, 100]])[0]
    d, lewat = dokumen(b)
    assert len(d) == 1 and not d[0]["errors"] and [r["row"] for r in d[0]["rows"]] == [3, 4] and lewat == [2, 5]


def test_jurnal_tidak_seimbang_ditolak_dengan_kalimat_jelas():
    d, _ = dokumen(bagian(Jurnal=[JURNAL, [None, date(2026, 1, 2), "J1", "6101", "x", "y", 100, 0], [None, date(2026, 1, 2), "J1", "1101", "x", "y", 0, 90]])[0])
    assert d[0]["errors"] == ["Debit and credit are not equal."]


def test_nomor_urut_jurnal_diberi_periode():
    d, _ = dokumen(bagian(Jurnal=[["No", "Tanggal", "Kode Akun", "Debit", "Kredit"], [7, date(2026, 8, 1), "6101", 1, 0], [7, date(2026, 8, 1), "1101", 0, 1]])[0])
    assert d[0]["reference"] == "JV-202608-0007"


def test_sales_lengkap_dari_pengaturan_dan_pajak_diwarisi():
    h = ["No Invoice", "Tanggal", "Customer", "Barang", "Nominal", "PPN"]
    d, lewat = dokumen(bagian(Penjualan=[h, ["A1", "15/11/2026", "Toko Maju", "Motor", "Rp 1.500.000", "ppn 11"], [None, None, None, "Helm", 250000, None], ["TOTAL", None, None, None, 1750000]])[0])
    v = [r["values"] for r in d[0]["rows"]]
    assert not d[0]["errors"] and lewat == [4]
    assert [x["amount"] for x in v] == ["1500000.00", "250000.00"] and {x["tax_code"] for x in v} == {"ppn_11"} and v[0]["date"] == "2026-11-15"
    assert (v[0]["ar_account"], v[0]["tax_account"], v[0]["payment_terms"], v[0]["customer_name"]) == ("1201", "2201", "14 days", "Toko Maju")
    assert any("1201" in x for x in d[0]["notes"])


def test_tanpa_kode_pajak_diberi_peringatan():
    d, _ = dokumen(bagian(Purchase=[["Reference", "Date", "Vendor", "Amount"], ["P1", date(2026, 1, 2), "V", 5]])[0])
    assert not d[0]["errors"] and "without VAT" in d[0]["warnings"][0]


def test_kas_dari_kolom_masuk_dan_keluar():
    d, _ = dokumen(bagian(Bank=[["Reference", "Date", "Bank Account", "Offset Account", "Uang Masuk", "Uang Keluar"], ["A", date(2026, 1, 2), 1102, "4101", 10, None], ["B", date(2026, 1, 2), 1102, "6101", 0, 20]])[0])
    assert [(x["rows"][0]["values"]["direction"], x["rows"][0]["values"]["amount"], x["rows"][0]["values"]["bank_account"]) for x in d] == [("receipt", "10.00", "1102"), ("payment", "20.00", "1102")]


def test_kolom_wajib_belum_dipilih():
    b = bagian(Sales=[["Reference", "Date", "Customer", "Barang"], ["A", date(2026, 1, 2), "B", "C"]])[0]
    with pytest.raises(ValueError, match="amount"):
        dokumen(b)


@pytest.mark.parametrize("asal,hasil", [("Rp 1.500.000,50", "1500000.50"), ("1,500,000.50", "1500000.50"), ("1.500", "1500"), ("1500,5", "1500.5"), ("-", ""), (k.Angka("1.234"), "1.23"), (k.Angka("0.1"), "0.10"), ("(500)", "(500)"), ("-5", "-5")])
def test_nominal(asal, hasil):
    assert k.rapikan_uang(asal) == hasil


@pytest.mark.parametrize("asal,hasil", [("31/01/2026", "2026-01-31"), ("1-2-26", "2026-02-01"), ("5 Agustus 2026", "2026-08-05"), ("2026/3/4", "2026-03-04"), (k.Angka("46023"), "2026-01-01"), ("31/02/2026", "31/02/2026"), ("besok", "besok")])
def test_tanggal(asal, hasil):
    assert k.rapikan_tanggal(asal) == hasil


def test_rumus_tanpa_hasil_tersimpan_tidak_dibaca_nol():
    b = bagian(Sales=[["Reference", "Date", "Customer", "Amount"], ["A", date(2026, 1, 2), "B", "=1+2"]])[0]
    assert b["module"] is None and "Formulas" in b["reason"]


def test_csv_titik_koma_dan_tanggal_jam():
    b = k.kenali(k.baca_file("Reference;Date;Customer;Amount\nA;2026-01-02;B;1.000,00\n".encode(), "Sales Jan.csv"))[0]
    d, _ = dokumen(b)
    assert b["module"] == "sales" and d[0]["rows"][0]["values"]["amount"] == "1000.00"
    assert k._sel(datetime(2026, 1, 2, 10, 30)) == "2026-01-02"


def test_file_bukan_excel():
    for raw, nama in ((b"bukan", "a.xlsx"), (b"x", "a.pdf"), (b"", "a.csv")):
        with pytest.raises(ValueError):
            k.baca_file(raw, nama)


def test_jurnal_tanpa_nomor_dikelompokkan_dan_nomornya_tetap():
    h = ["Tanggal", "Kode Akun", "Keterangan", "Debit", "Kredit"]
    a, b_ = date(2026, 6, 30), date(2026, 6, 12)
    rows = [h, ["JURNAL RECLASS"], [a, "1", "x", 5, 0], [b_, "1", "y", 5, 0], [a, "2", "x", 0, 5], [b_, "2", "y", 0, 5], [None], [a, "3", "z", 7, 0], [None, "4", "z", 0, 7], [a, "3", "z", 7, 0], [None, "4", "z", 0, 7]]
    d, _ = dokumen(bagian(Jurnal=rows)[0])
    assert [[r["row"] for r in g["rows"]] for g in d] == [[3, 5], [4, 6], [8, 9], [10, 11]] and not any(g["errors"] for g in d)
    assert d[3]["reference"] == d[2]["reference"] + "-2"
    lagi, _ = dokumen(bagian(Jurnal=[h, *rows[7:]])[0])  # file lain dengan jurnal yang sama: nomornya sama, jadi ketahuan dobel
    assert [g["reference"] for g in lagi] == [g["reference"] for g in d[2:]]


def test_judul_kolom_bergeser_dan_kolom_kosong_tidak_dipakai():
    b = bagian(Sheet1=[["COA", "Nama Akun", "Tanggal", "Keterangan", "Debit", "Kredit", "No Voucher"], [None, "000.11", "Bank", date(2026, 6, 1), "x", 5, 0], [None, "AUD-2", "Utang", date(2026, 6, 1), "x", 0, 5]])[0]
    d, _ = dokumen(b)
    assert b["headers"][:2] == ["Column 1", "COA"] and "reference" not in b["mapping"]
    assert not d[0]["errors"] and [r["values"]["account_name"] for r in d[0]["rows"]] == ["Bank", "Utang"]


def test_kas_tanpa_nomor():
    d, _ = dokumen(bagian(Kas=[["Date", "Bank Account", "Offset Account", "Masuk", "Keluar"], [date(2026, 1, 2), "1101", "6101", None, 5], [date(2026, 1, 2), "1101", "6101", None, 5]])[0])
    assert d[0]["reference"].startswith("CB-202601-") and d[1]["reference"] == d[0]["reference"] + "-2"
