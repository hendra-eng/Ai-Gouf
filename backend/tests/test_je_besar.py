"""Buku kerja besar dan General Ledger Detail dari Xero (tanpa database)."""
import sys
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules" / "transactions"))
import je_besar as b  # noqa: E402
import je_companion as c  # noqa: E402

KEPALA = ["Date", "Source", "Description", "Reference", "Debit", "Credit", "Running Balance", "Tax"]


def _buku(**sheets):
    wb = Workbook()
    wb.remove(wb.active)
    for nama, baris in sheets.items():
        ws = wb.create_sheet(nama.replace("_", " "))
        for r in baris:
            ws.append(r)
    f = BytesIO()
    wb.save(f)
    return f.getvalue()


def _saldo(h):
    s = {}
    for g in h["groups"]:
        for l in g["lines"]:
            s[l["account_code"]] = round(s.get(l["account_code"], 0) + l["debit"] - l["credit"], 2)
    return s


def _xero(**lain):
    d = date(2026, 1, 5)
    gl = [["General Ledger Detail"], ["PT Uji"], ["For the period 1 January 2026 to 31 December 2026"], [], KEPALA + [None, None],
          [d, "Payable Invoice", "Toko A", "INV-1", 0, 500, -500, 0, None, "200-00-101 - Account Payable"],
          [d, "Payable Payment", "Payment: Toko A", "1 Nota", 0, 500, 0, 0, None, "111-00-102 Cash"],
          [], [d, "Payable Invoice", "Toko A - Beras", "INV-1", 500, 0, 500, 0, None, "600-00-001 - Food"],
          [d, "Payable Payment", "Payment: Toko A", "1 Nota", 500, 0, 0, 0, None, "200-00-101 - Account Payable"]]
    tb = lambda *r: [["General Ledger Summary"], ["PT Uji"], ["For the period 1 January"], [], ["Account", "Account Code", "Debit", "Credit", "Net Movement", "Account Type"], *r, ["Total", None, 0, 0, 0, None]]  # noqa: E731
    return _buku(**{"GL_2025": gl[:5], "TB_2025": tb(["111-00-102 Cash", "111-00-102", 0, 0, 900, "Bank"], ["400-00-001 - Sales", "400-00-001", 0, 0, -900, "Revenue"]),
                    "GL_2026": gl, "TB_2026": tb(["111-00-102 Cash", "111-00-102", 0, 500, -500, "Bank"], ["200-00-101 - Account Payable", "AP-200", 500, 500, 0, "Current Liability"], ["600-00-001 - Food", "600-00-001", 500, 0, 500, "Direct Costs"]), **lain})


def test_xero_dikenali_dan_dikelompokkan_per_hari_dan_jenis():
    raw = _xero()
    assert b.kenali(raw) == "xero"
    h = b.baca_terpisah(raw, "xero")
    assert [(g["entry_date"], g["description"].split(",")[0], g["balanced"]) for g in h["groups"]] == [(date(2026, 1, 5), "Payable Invoice", True), (date(2026, 1, 5), "Payable Payment", True)]
    assert _saldo(h) == {"AP-200": 0, "111-00-102": -500, "600-00-001": 500}             # kode dari kolom Account Code di TB, bukan dari namanya
    assert h["groups"][0]["lines"][0]["description"] == "Toko A - INV-1"
    assert next(s for s in h["sheets"] if s["sheet"] == "GL 2025")["used"] is False


def test_xero_nama_akun_di_baris_judul():
    d = date(2026, 2, 1)
    raw = _buku(GL_2026=[["General Ledger Detail"], KEPALA, ["111 Cash"], [d, "Spend Money", "Kopi", "", 0, 20, -20, 0], ["Total 111 Cash", None, None, None, 0, 20], ["600 Meals"], [d, "Spend Money", "Kopi", "", 20, 0, 20, 0]])
    assert _saldo(b.baca(raw, "xero")) == {"111": -20, "600": 20}


def test_xero_saldo_awal_dari_tahun_sebelumnya():
    h = b.pendamping_xero(_xero())
    baris = {r["code"]: (r["opening"], r["closing"]) for r in h["tb"]["rows"]}
    assert h["tb"]["months"] == ["2026-01"] and baris["111-00-102"] == (900, [400]) and baris["600-00-001"] == (0, [500])
    assert baris["960"] == (-900, [-900]) and "400-00-001" not in baris                   # laba 2025 masuk ke laba ditahan
    assert sum(x[0] for x in baris.values()) == 0
    akun = {r["code"]: dict(acc_no=r["code"], name=r["name"], klas=c.klasifikasi(a["type"])) for r, a in zip(h["tb"]["rows"], h["coa"]["accounts"])}
    akun = {a["code"]: dict(acc_no=a["code"], name=a["name"], klas=c.klasifikasi(a["type"])) for a in h["coa"]["accounts"]}
    assert c.saldo_awal(h["tb"], akun, [], "960")["difference"] == 0
    cek = c.cocokkan_saldo(h["tb"], date(2026, 1, 31), akun, {"111-00-102": c.Decimal(400), "600-00-001": c.Decimal(500), "960": c.Decimal(-900)})
    assert cek["differences"] == [] and cek["matched"] == 3


def test_xero_tahun_terlewat_tidak_menebak_saldo_awal():
    raw = _xero(TB_2023=[["General Ledger Summary"], ["Account", "Account Code", "Debit", "Credit", "Net Movement", "Account Type"], ["111-00-102 Cash", "111-00-102", 5, 0, 5, "Bank"]])
    assert all(r["opening"] is None for r in b.pendamping_xero(raw)["tb"]["rows"])


JUDUL = ["TANGGAL", "JENIS TRANSAKSI", "DEPARTEMEN", "KODE AKUN", "AKUN DEKSRIPSI", "KODE TRANSAKSI", "NAMA ", "DESKRIPSI TRANSAKSI", "DR", "CR", "D/C"]


def _bulan(*baris):
    return [[None, "NOTE;"], [None, None, None, None, None, None, None, None, 1, 1], JUDUL, *baris]


def test_sheet_per_bulan_tanggal_teks_dan_nomor_excel():
    raw = _buku(**{"0126": _bulan([datetime(2026, 1, 2), "Sales", "CRS", 11300003.0, "PIUTANG", "A-1", "BUDI", "jual", 100.0, 0],
                                  ["02/01/2026", "SALES", "CRS", 41110001.0, "PENJUALAN", "A-1", "BUDI", "jual", 0, 90.0],
                                  [46024, "Sales", "CRS", 21400006.0, "PPN", "A-1", "BUDI", "jual", 0, 10.0]),
                   "0226": _bulan([datetime(2026, 2, 3), "CASH", "x", 11100001.0, "KAS", "", "", "", 5.0, 0], [datetime(2026, 2, 3), "CASH", "x", 52010001.0, "GAJI", "", "", "", 0, 5.0]), "0126_lama": [["x"]]})
    assert b.bulan_sheet("0126") == (2026, 1) and b.bulan_sheet("Jan 2026") == (2026, 1) and b.bulan_sheet("2026-11") == (2026, 11) and b.bulan_sheet("1326") is None and b.bulan_sheet("Bank") is None
    h = b.baca(raw, "tabel")
    assert [(g["entry_date"], len(g["lines"]), g["balanced"]) for g in h["groups"]] == [("2026-01-02", 3, True), ("2026-02-03", 2, True)]
    assert _saldo(h) == {"11300003": 100, "41110001": -90, "21400006": -10, "11100001": 5, "52010001": -5}
    assert h["groups"][0]["lines"][0]["party"] == "BUDI"


def test_kelompok_besar_dijumlah_per_akun_dan_pembulatan_dicatat():
    isi = []
    for i in range(400):
        isi += [[datetime(2026, 1, 2), "Sales", "", 1101, "KAS", "", "", "", 10.004, 0], [datetime(2026, 1, 2), "Sales", "", 4101, "JUAL", "", "", "", 0, 10.0]]
    h = b.baca(_buku(**{"0126": _bulan(*isi)}), "tabel")
    g, = h["groups"]
    assert g["balanced"] and len(g["lines"]) == 2 and "800 rows" in g["notes"] and "differ by 1.60" in g["notes"]


def test_tidak_seimbang_tetap_ditandai():
    h = b.baca(_buku(**{"0126": _bulan([datetime(2026, 1, 2), "Sales", "", 1101, "KAS", "", "", "", 100, 0], [datetime(2026, 1, 2), "CASH", "", 4101, "JUAL", "", "", "", 0, 70])}), "tabel")
    assert not any(g["balanced"] for g in h["groups"]) and all("Not balanced" in g["errors"][-1] for g in h["groups"])
    # dua jenis yang saling menutup di hari yang sama menjadi satu jurnal
    h = b.baca(_buku(**{"0126": _bulan([datetime(2026, 1, 2), "Sales", "", 1101, "KAS", "", "", "", 100, 0], [datetime(2026, 1, 2), "CASH", "", 4101, "JUAL", "", "", "", 0, 100])}), "tabel")
    assert len(h["groups"]) == 1 and h["groups"][0]["balanced"]


def test_file_biasa_tidak_diambil_alih():
    assert b.kenali(_buku(GL_2026=[["Date", "Account", "Debit", "Credit"], [date(2026, 1, 1), "1", 1, 0]])) is None
    assert b.kenali(b"bukan excel") is None
    with pytest.raises(ValueError, match="No journals"):
        b.baca(_buku(**{"0126": [["kosong"]]}), "tabel")


def test_tb_bulan_tanpa_kata_saldo():
    baris = [("CV UJI",), ("2026",), ("CHECK", "ACC NO", "DESCRIPTION", "ENDING 2024", "ENDING 2025", "DB", "CR", "JANUARI", "DB", "CR", "FEBRUARI", "DB", "CR", "MARET", "YTD"),
             ("ASSET", 1101.0, "KAS", 1, 50, 10, 0, 60, 0, 5, 55, 0, 0, 55, 55), ("LIABILITAS", 2101.0, "UTANG", 0, 20, 0, 0, 20, 0, 0, 20, 0, 0, 20, 20), ("EKUITAS", 3101.0, "MODAL", 1, 30, 0, 0, 30, 0, 0, 30, 0, 0, 30, 30),
             ("PENJUALAN", 4101.0, "JUAL", 0, 0, 0, 10, 10, 0, 0, 0, 0, 0, 0, 10), ("ADM & UNUM", 5201.0, "BIAYA GAJI", 0, 0, 0, 0, 0, 5, 0, -5, 0, 0, 0, -5)]
    t = c.baca_tb(baris)
    assert t["months"] == ["2026-01", "2026-02", "2026-03"] and t["opening_year"] == 2025
    assert t["rows"][0]["opening"] == 50 and t["rows"][0]["closing"] == [60, 55, 55] and t["rows"][-1]["kind"] == "EXPENSE"
