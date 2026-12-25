"""Import Center: laporan keuangan umum dan tabel dengan bentuk bebas (tanpa database)."""
import json
import sys
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import Workbook

MODUL = Path(__file__).resolve().parents[1] / "modules" / "transactions"
sys.path.insert(0, str(MODUL))
import import_package_policy as k  # noqa: E402
import import_reports as lap  # noqa: E402


def baca(nama="uji.xlsx", **sheets):
    w = Workbook()
    w.remove(w.active)
    for n, rows in sheets.items():
        s = w.create_sheet(n.replace("_", " "))
        for r in rows:
            s.append(r)
    f = BytesIO()
    w.save(f)
    sh = k.baca_file(f.getvalue(), nama)
    return lap.baca_laporan(sh, k.kenali(sh), nama)


def dok(b, bawaan=None):
    return k.susun_dokumen(b["module"], b, b["mapping"], bawaan or {})[0]


def saldo(b):
    return {r["cells"][3]: Decimal(r["cells"][5] or 0) - Decimal(r["cells"][6] or 0) for r in b["rows"]}


def test_buku_besar_menjadi_jurnal_seimbang():
    b = baca(Buku_Besar=[["PT X"], ["Tanggal", "No Bukti", "Keterangan", "Debit", "Kredit", "Saldo"], ["1101 - Kas"], [None, None, "Saldo Awal", None, None, 9], [date(2026, 3, 2), "B1", "jual", 500, None, 509], ["Total", None, None, 500, 0],
                         ["4101 - Penjualan"], [date(2026, 3, 2), "B1", "jual", None, 500, 500]])[0]
    d = dok(b)
    assert b["split"] == "General ledger" and len(d) == 1 and not d[0]["errors"]
    assert [(r["values"]["account"], r["values"]["debit"], r["values"]["credit"]) for r in d[0]["rows"]] == [("1101", "500.00", "0.00"), ("4101", "0.00", "500.00")]


def test_neraca_saldo_memakai_saldo_akhir():
    b = baca(TB=[["Neraca Saldo"], ["Per 31 Maret 2026"], [None, None, "Saldo Awal", None, "Mutasi", None, "Saldo Akhir"], ["Kode", "Nama", "Debit", "Kredit", "Debit", "Kredit", "Debit", "Kredit"],
                 ["1101", "Kas", 100, 0, 500, 200, 400, 0], ["4101", "Jual", 0, 0, 0, 500, 0, 500], ["3101", "Modal", 0, 100, 0, 0, 0, 100], ["6101", "Listrik", 0, 0, 200, 0, 200, 0], ["", "Total", 100, 100, 700, 700, 600, 600]])[0]
    assert saldo(b) == {"Kas": 400, "Jual": -500, "Modal": -100, "Listrik": 200} and b["rows"][0]["cells"][0] == "2026-03-31"


LR = [["Laba Rugi"], ["Januari - Desember 2025"], [], ["PENDAPATAN"], ["Penjualan", None, 1000], ["Total Pendapatan", None, None, 1000], ["BEBAN"], ["Gaji", None, 300], ["Total Beban", None, None, 300], ["Laba Bersih", None, None, 700]]
NR = [["Neraca"], ["Per 31 Desember 2025"], [], ["ASET"], ["Kas", None, 1200], ["Akumulasi Penyusutan", None, -100], ["Total Aset", None, None, 1100], ["EKUITAS"], ["Modal", None, 400], ["Laba Tahun Berjalan", None, 700], ["Total", None, None, 1100]]


def test_neraca_dan_laba_rugi_digabung_dan_seimbang():
    b = [x for x in baca(Laba_Rugi=LR, Neraca=NR) if x["module"]]
    assert len(b) == 1 and saldo(b[0]) == {"Penjualan": -1000, "Gaji": 300, "Kas": 1200, "Akumulasi Penyusutan": -100, "Modal": -400}
    assert not dok(b[0])[0]["errors"]


def test_neraca_saja_memakai_laba_berjalan():
    b = baca(Neraca=NR)[0]
    assert saldo(b)["Laba Tahun Berjalan"] == -700 and sum(saldo(b).values()) == 0


def test_laba_rugi_saja_selisihnya_dipilih_pengguna():
    b = baca(Laba_Rugi=LR)[0]
    assert saldo(b)[lap.SELISIH] == 700


def test_laba_rugi_bulanan_satu_jurnal_per_bulan():
    b = baca(PL_2026=[["Profit and Loss 2026"], ["Account", "Jan", "Feb", "Total"], ["Revenue"], ["Room", 100, 120, 220], ["Expenses"], ["Salary", 40, 50, 90], ["Rent", 1, 1, 2]])[0]
    assert sorted({r["cells"][0] for r in b["rows"]}) == ["2026-01-31", "2026-02-28"]


def test_laporan_tidak_dipakai_bila_ada_transaksi():
    b = baca(Neraca=NR, Sales=[["Date", "Reference", "Customer", "Amount"], [date(2026, 1, 1), "A", "B", 5]])
    assert [x["module"] for x in b] == [None, "sales"] and "transactions" in b[0]["reason"]


def test_rekap_harian_dari_baris_total():
    b = baca(Maret_2026=[["Omzet"], ["Ket", *range(1, 32)], ["Tunai", *[1] * 31], ["TOTAL", *[5] * 30, 0]])[0]
    assert b["module"] == "sales" and len(b["rows"]) == 30 and b["rows"][0]["cells"][0] == "2026-03-01" and b["rows"][0]["cells"][4] == "5"


def test_jurnal_dk_dan_jurnal_satu_baris():
    a = dok(baca(J=[["Tanggal", "No Jurnal", "Kode Akun", "D/K", "Jumlah"], [date(2026, 3, 1), "J1", "6101", "D", 9], [date(2026, 3, 1), "J1", "1101", "K", 9]])[0])
    c = dok(baca(J=[["Date", "Akun Debit", "Akun Kredit", "Amount"], ["1 Maret 2026", "6101", "1101", "1.250.000"]])[0])
    assert not a[0]["errors"] and not c[0]["errors"] and len(c[0]["rows"]) == 2 and c[0]["rows"][1]["values"]["credit"] == "1250000.00"


def test_struk_kasir_total_termasuk_pajak():
    d = dok(baca(R=[["Date", "Receipt Number", "Item", "Qty", "Price", "Discount", "Tax", "Total"], ["2026-03-01 10:22:05", "R1", "Kopi", 2, 20000, 0, 4000, 44000]])[0])
    v = d[0]["rows"][0]["values"]
    assert (v["amount"], v["tax_amount"], v["date"], v["tax_code"]) == ("40000.00", "4000.00", "2026-03-01", "non_ppn")


def test_pengeluaran_tanpa_nomor_vendor_dan_akun():
    d = dok(baca(Pengeluaran=[["Tanggal", "Uraian", "Jumlah"], [date(2026, 3, 1), "Gas", 5], ["Total", None, 5]])[0])
    v = d[0]["rows"][0]["values"]
    assert len(d) == 1 and not d[0]["errors"] and v["vendor"] == "Various Vendors" and v["expense_account"] == k.TANPA_AKUN.format("Expense")


def test_satu_nilai_untuk_semua_baris():
    b = baca(Kas_Maret=[["Tanggal", "Keterangan", "Akun", "Jumlah"], [date(2026, 3, 1), "Parkir", "6101", -5], [date(2026, 3, 2), "Jual", "4101", 7]])[0]
    d, _ = k.susun_dokumen("bank-cash", b, {**b["mapping"], "bank_account": "=1101"}, {})
    assert [(x["rows"][0]["values"]["direction"], x["rows"][0]["values"]["bank_account"]) for x in d] == [("payment", "1101"), ("receipt", "1101")]


@pytest.mark.parametrize("teks,hasil", [("Per 31 Desember 2025", "2025-12-31"), ("Januari - Maret 2026", "2026-03-31"), ("Periode 01/03/2026 - 31/03/2026", "2026-03-31"), ("KODE_202608", "2026-08-31"), ("PT Maju", None)])
def test_periode_dari_judul(teks, hasil):
    t = lap.periode_teks(teks)
    assert (t.isoformat() if t else None) == hasil


def test_file_excel_berisi_html_dan_teks():
    h = k.kenali(k.baca_file(b"<table><tr><th>Date</th><th>Invoice No</th><th>Customer</th><th>Amount</th></tr><tr><td>05/03/2026</td><td>H1</td><td>A</td><td>1.500,00</td></tr></table>", "a.xls"))[0]
    t = k.kenali(k.baca_file(b"Tanggal|No Voucher|Kode Akun|Debit|Kredit\n03-03-2026|T1|6101|5|0\n", "a.txt"))[0]
    assert (h["module"], t["module"]) == ("sales", "journal-entry")


def test_pustaka_tidak_memuat_akun_klien():
    lib = json.loads((MODUL / "import_format_library.json").read_text(encoding="utf-8"))
    teks = json.dumps(lib)
    assert len(lib) > 30 and '"account_code"' not in teks and '"account_number' not in teks
