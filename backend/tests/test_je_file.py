"""Berbagai jenis file harus menghasilkan jurnal yang sama persis (modules/transactions/je_file.py)."""
import csv
import gzip
import io
import json
import zipfile
from datetime import date

import pytest
from openpyxl import Workbook

from modules.transactions import je_companion as jc, je_file, je_workbook

JUDUL = ["Date", "Voucher", "Account Code", "Account Name", "Description", "Debit", "Credit"]
BARIS = [r for i in range(1, 31) for r in ([date(2026, 1 + i % 6, 1 + i % 27), f"JV-{i:03}", "6-1001", "Beban, Gaji", f"Gaji {i}", 1250000.5 + i, 0],
                                            [date(2026, 1 + i % 6, 1 + i % 27), f"JV-{i:03}", "1-1001", "Kas Kecil", f"Gaji {i}", 0, 1250000.5 + i])]
t = lambda x: x.isoformat() if isinstance(x, date) else x  # noqa: E731
TEKS = [[t(c) for c in r] for r in [JUDUL, *BARIS]]


def _xlsx():
    wb = Workbook()
    for r in [JUDUL, *BARIS]:
        wb.active.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _csv(pemisah=","):
    s = io.StringIO()
    csv.writer(s, delimiter=pemisah).writerows(TEKS)
    return s.getvalue()


def _html():
    return "<html><table>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in TEKS) + "</table></html>"


def _zip(*isi):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in isi:
            z.writestr(n, d)
    return b.getvalue()


KASUS = {
    "j.xlsx": _xlsx, "salah_nama.csv": _xlsx, "j.csv": lambda: _csv().encode(), "j.tsv": lambda: _csv("\t").encode(), "j.txt": lambda: _csv("|").encode("utf-16"),
    "ekspor.xls": lambda: _html().encode(), "j.json": lambda: json.dumps({"data": [dict(zip(JUDUL, r)) for r in TEKS[1:]]}).encode(),
    "j.prn": lambda: "\n".join(f"{str(r[0]):<12}{r[1]:<10}{r[2]:<14}{r[3]:<16}{r[4]:<12}{str(r[5]):>14}  {str(r[6]):>14}" for r in TEKS).encode(),
    "j.csv.gz": lambda: gzip.compress(_csv().encode()), "j.zip": lambda: _zip(("folder/j.xlsx", _xlsx()), ("__MACOSX/x.csv", b"")),
    "j.xml": lambda: ("<E>" + "".join("<Row>" + "".join(f"<{h.replace(' ', '_')}>{c}</{h.replace(' ', '_')}>" for h, c in zip(JUDUL, r)) + "</Row>" for r in TEKS[1:]) + "</E>").encode(),
}


@pytest.mark.parametrize("nama", list(KASUS))
def test_semua_jenis_file_sama_isinya(nama):
    g = je_workbook.baca(*je_file.ke_xlsx(KASUS[nama](), nama))["groups"]
    assert len(g) == 30 and not any(x["errors"] for x in g)
    assert round(sum(x["total_debit"] for x in g), 2) == round(sum(r[5] for r in BARIS), 2)
    assert {l["account_code"] for x in g for l in x["lines"]} == {"6-1001", "1-1001"}


@pytest.mark.parametrize("nama,isi,kata", [("foto.jpg", b"\xff\xd8\xff\xe0" + b"0" * 50, "picture"), ("a.exe", bytes(range(256)) * 20, "file type"),
                                            ("dua.zip", None, "one by one"), ("kosong.xlsx", b"", "empty")])
def test_yang_tidak_bisa_dijelaskan(nama, isi, kata):
    with pytest.raises(ValueError, match=kata):
        je_file.ke_xlsx(_zip(("a.csv", _csv()), ("b.csv", _csv())) if isi is None else isi, nama)


# ------------------------------------------------------------------ susunan file MNG, YM, WSI, NPI
def _buku(**sheets):
    wb = Workbook()
    wb.remove(wb.active)
    for n, rows in sheets.items():
        ws = wb.create_sheet(n.replace("_", " "))
        for r in rows:
            ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_buku_besar_cetakan_dan_jurnal_penutup():
    """MNG: judul "D E B I T", nomor akun di kolom NO, baris sub total, pindah gudang di satu baris, dan jurnal penutup tiap bulan."""
    j = ["MONTH", "NO", "DESC", "D A T E", "R E F F .#", None, "D E S C R I P T I O N", None, None, None, "D E B I T   ", "C R E D I T   "]
    baris = [["COMPANY"], j]
    for i in range(1, 16):
        baris += [[1, "11.01.00.01", "House Bank", date(2026, 1, i), f"GL-{i}", None, f"Jual {i}", None, None, None, 1000 * i, 0],
                  [1, "41.01.00.02", "Room Revenue", date(2026, 1, i), f"GL-{i}", None, f"Jual {i}", None, None, None, 0, 1000 * i],
                  [1, "41.01.00.02", "Room Revenue", None, None, None, "SUB TOTAL TRANSACTIONS", None, None, None, 0, 1000 * i]]
    baris += [[1, "11.04.00.01", "Inventory Food", date(2026, 1, 5), "CC-1", None, "Pindah gudang", None, None, None, 500, 500],
              [1, "31.02.00.03", "WGR - Profit & Loss Current Period", date(2026, 1, 31), "GL-99", None, "Post P/L As Per 2026/01", None, None, None, 0, 700],
              [1, "91.01.01.99", "Dummy For PL Account", date(2026, 1, 31), "GL-99", None, "Post P/L As Per 2026/01", None, None, None, 700, 0]]
    g = je_workbook.baca(_buku(GL=baris), "x.xlsx")["groups"]
    assert len(g) == 17 and not any(x["errors"] for x in g)
    assert [x["reference"] for x in g if x.get("closing_entry")] == ["GL-99"]
    pindah = next(x for x in g if x["reference"] == "CC-1")
    assert [(l["debit"], l["credit"]) for l in pindah["lines"]] == [(500, 0), (0, 500)]
    assert g[0]["lines"][0]["account_code"] == "11.01.00.01" and g[0]["lines"][0]["account_name"] == "House Bank"


def test_bank_satu_sisi_dengan_total_dua_sisi_dan_bulan_tanpa_tanggal():
    """YM: total bank per bulan ditulis di satu baris (debit dan kredit), dan jurnal BPJS tanpa tanggal."""
    j = ["NO", "MONTH", "P.CASH/BANK", "ACCOUNT", "ACCOUNT NAME", "DATE", "DESCRIPTION", "DEBIT", "KREDIT"]
    baris = [j, ["JURNAL BPJS"], [None, 2, None, "50031", "BPJS", None, "BPJS TK", 65, None], [None, 2, None, "20002", "Utang Biaya", None, "BPJS TK", None, 65], ["BANK BNI 2026"],
             [None, 1, "BANK BNI", "20002", "Utang Biaya", date(2026, 1, 4), "bayar", 300, 0], [None, 1, "BANK BNI", "50027", "Biaya Bank", date(2026, 1, 9), "adm", 20, 0],
             [None, 1, "BANK BNI", "10004", "Piutang", date(2026, 1, 20), "terima", 0, 900], [None, 1, "BANK BNI", "10002", "Bank BNI", date(2026, 1, 31), "ADJ BANK BNI", 900, 320]]
    g = je_workbook.baca(_buku(GL_2026=baris), "x.xlsx")["groups"]
    assert len(g) == 4 and not any(x["errors"] for x in g)
    assert next(x for x in g if x["total_debit"] == 65)["entry_date"] == date(2026, 2, 28)
    assert sum(l["debit"] - l["credit"] for x in g for l in x["lines"] if l["account_code"] == "10002") == 580


def test_file_banyak_tahun_hanya_tahun_terakhir():
    b = lambda th: [["Date", "Journal ID", "No Akun", "Akun", "Debet", "Kredit"], [date(th, 1, 2), "A1", "1-1001", "Kas", 50, 0], [date(th, 1, 2), "A1", "4-1001", "Jual", 0, 50]]  # noqa: E731
    r = je_workbook.baca(_buku(GL_2026=b(2026), GL_2025=b(2025), ADJ_2024=b(2024)), "x.xlsx")
    assert [g["entry_date"].year for g in r["groups"]] == [2026]
    assert "earlier year" in next(s["reason"] for s in r["sheets"] if s["sheet"] == "GL 2025")


def test_tb_judul_no_bulan_tanpa_tahun_dan_dua_saldo_awal():
    rows = [("TRIAL BALANCE 2026",), (None, None, "BEGINNING BALANCE", 1, 1, "JAN", 2, 2, "FEB", 3, 3, "MAR"), ("No.", "Description", None, *["DEBIT", "CREDIT", "ENDING BALANCE"] * 3)]
    rows += [(str(10001 + i), f"Akun {i}", 10, 1, 2, 9, 0, 0, 9, 0, 0, 9) for i in range(12)]
    tb = jc.baca_tb(rows)
    assert tb["months"] == ["2026-01", "2026-02", "2026-03"] and tb["rows"][0]["opening"] == 10 and tb["rows"][0]["closing"] == [9, 9, 9]
    # Saldo awal sebelum / sesudah penyesuaian: dipakai yang diteruskan ke Februari.
    h = [("", "ACC NO", "ACC NAME", "JAN 2025", None, None, None, None, "FEB 2026"), (None, "ACC NO", "ACC NAME", "OPENING BALANCE", "OPENING BALANCE ADJ", "MUTASI", None, "ENDING BALANCE", "OPENING BALANCE", "MUTASI", None, "ENDING BALANCE"),
         (None, None, None, None, None, "D", "C", None, None, "D", "C", None)]
    isi = [("ASSET", "11.01", "Kas", 100, 260, 5, 0, 265, 105, 0, 0, 105), ("ASSET", "11.02", "Akum", 0, -40, 0, 5, -45, -45, 0, 0, -45), ("LIABILITIES", "21.01", "Utang", -60, -220, 0, 0, -220, -60, 0, 0, -60), ("EQUITIES", "31.01", "Modal", 0, 0, 0, 0, 0, 0, 0, 0, 0)]
    tb = jc.baca_tb(h + isi)
    assert [r["opening"] for r in tb["rows"]] == [100, -40, -60, 0] and [r["kind"] for r in tb["rows"]] == ["ASSET", "ASSET", "LIABILITY", "EQUITY"]


def test_cocokkan_laba_rugi_tanda_terbalik_dan_laba_dipindah_tiap_bulan():
    from decimal import Decimal as D
    akun = {k: dict(acc_no=k, name=k, klas=v) for k, v in {"1": "ASSET", "2": "LIABILITY", "3": "EQUITY", "39": "EQUITY", "4": "REVENUE", "5": "EXPENSE", "6": "EXPENSE", "7": "EXPENSE"}.items()}
    app = {"1": D(100), "2": D(-50), "3": D(-20), "4": D(-60), "5": D(10), "6": D(10), "7": D(10)}
    tb = dict(months=["2026-02"], rows=[dict(code=k, name=k, opening=0, closing=[v]) for k, v in {"1": 100, "2": -50, "3": -40, "39": -10, "4": 60, "5": -10, "6": -10, "7": -10}.items()])
    h = jc.cocokkan_saldo(tb, date(2026, 2, 28), akun, app, ["39"])
    assert h["differences"] == [] and h["matched"] == 7
