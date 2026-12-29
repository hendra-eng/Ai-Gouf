"""Upload Journal Entry tanpa template: buku kerja Excel -> jurnal (tanpa database)."""
import sys
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules" / "transactions"))
import je_workbook as w  # noqa: E402

H = ["No", "COA", "AKUN", "MONTH", "Tanggal Transaksi", "Keterangan", "Supplier/Customer", "Debit", "Kredit", "Voucher Bantu", "Order ID"]
A, B = date(2026, 1, 2), date(2026, 1, 3)


def baris(akun, tgl, ket, d, c, pihak=None, v=None, ref=None, no=None):
    return [no, akun, "x", 1, tgl, ket, pihak, d, c, v, ref]


def baca(sembunyi=(), **sheets):
    b = Workbook()
    b.remove(b.active)
    for nama, rows in sheets.items():
        s = b.create_sheet(nama.replace("_", " "))
        if nama in sembunyi:
            s.sheet_state = "hidden"
        for r in rows:
            s.append(r)
    f = BytesIO()
    b.save(f)
    return w.baca(f.getvalue(), "uji.xlsx")


def isi(h):
    return [([l["account_code"] for l in g["lines"]], g["total_debit"], g["errors"]) for g in h["groups"]]


def test_debit_satu_blok_kredit_blok_lain_dipasangkan():
    h = baca(GL=[H, ["CASH - JOURNAL"], baris(5235, A, "Driver", 100, 0, "Yana"), baris(5235, A, "Driver", 100, 0, "Agus"), baris(5235, B, "Tour", 70, 0),
                 [None], baris(1101, B, "Tour", 0, 70), baris(1101, A, "Driver", 0, 100, "Agus"), baris(1101, A, "Driver", 0, 100, "Yana")])
    assert isi(h) == [(["5235", "1101"], 100, []), (["5235", "1101"], 100, []), (["5235", "1101"], 70, [])]
    assert [{l["description"] for l in g["lines"]} for g in h["groups"][:2]] == [{"Driver - Yana"}, {"Driver - Agus"}]


def test_voucher_menang_dan_jurnal_banyak_baris():
    h = baca(GL=[H, baris(6204, A, "BPJS", 60, None, v="B/1"), baris(6204, A, "Pajak", 40, None, v="B/1"), baris(6301, A, "Fee", 5, None, v="B/2"), [None],
                 baris(1102, A, "BPJS", None, 100, v="B/1"), baris(1102, A, "Fee", None, 5, v="B/2")])
    assert isi(h) == [(["6204", "6204", "1102"], 100, []), (["6301", "1102"], 5, [])]
    assert [g["reference"] for g in h["groups"]] == ["B/1", "B/2"] and "row 2-3, 6" in h["groups"][0]["notes"]


def test_kolom_no_urut_bukan_nomor_jurnal():
    h = baca(GL=[H, baris(6301, A, "Fee", 5, None, no=1), baris(1102, A, "Fee", None, 5, no=2), baris(6301, B, "Fee", 5, None, no=3), baris(1102, B, "Fee", None, 5, no=4)])
    assert len(h["groups"]) == 2 and not any(g["errors"] for g in h["groups"])


def test_jurnal_penyesuaian_satu_blok_satu_jurnal():
    h = baca(ADJ=[H, ["Adjustment Journal Tax"], baris(5235, A, "PPh 23", 1.005, 0, "A"), baris(6101, A, "PPh 23", 2.005, 0, "B"), baris(2309, A, "PPh 23", 0, 1.005, "A"), baris(2309, A, "PPh 23", 0, 2.005, "B"),
                  [None], ["JURNAL ACCRUE VENDOR"], baris(6101, B, "Tiket", 9, 0), baris(2101, B, "Tiket", 0, 9)])
    assert [(g["is_adjustment"], g["adjustment_category"], len(g["lines"]), g["errors"]) for g in h["groups"]] == [(True, "Tax", 4, []), (True, "Accrual", 2, [])]


def test_tanpa_akun_dan_tidak_seimbang_tidak_dibuang():
    h = baca(GL=[H, baris(6101, A, "a", 9, 0), baris(None, A, "a", 0, 9), [None], baris(6101, B, "tanpa lawan", 7, 0), [None], baris(6102, A, "ok", 3, 0), baris(1101, A, "ok", 0, 3)])
    galat = {g["description"]: g["errors"] for g in h["groups"]}
    assert "row 3" in galat["a"][0] and "Not balanced" in galat["tanpa lawan"][0] and not galat["ok"]
    assert sum(g["total_debit"] for g in h["groups"]) == 19


def test_sheet_saringan_laporan_dan_tersembunyi_dilewati():
    gl = [H, baris(5237, A, "a", 9, 0), baris(5237, A, "b", 8, 0), [None], baris(1101, A, "a", 0, 9), baris(1101, A, "b", 0, 8)]
    h = baca(("LAMA",), GL=gl, GL_COGS=[H, baris(5237, A, "a", 9, 0), baris(5237, A, "b", 8, 0)], LAMA=gl, TB=[["NO ACCOUNT", "ACCOUNT", "DEBET", "KREDIT"], [5237, "x", 17, 0]])
    s = {x["sheet"]: x for x in h["sheets"]}
    assert len(h["groups"]) == 2 and [n for n, x in s.items() if x["used"]] == ["GL"]
    assert "Only the GL and ADJ" in s["GL COGS"]["reason"] and "Hidden" in s["LAMA"]["reason"]


def test_sidik_tetap_untuk_file_kumulatif():
    satu = [H, baris(5237, A, "a", 9, 0), baris(5237, A, "a", 9, 0), [None], baris(1101, A, "a", 0, 9), baris(1101, A, "a", 0, 9)]
    dua = [H, ["judul baru"], *satu[1:], [None], baris(5237, B, "a", 9, 0), baris(1101, B, "a", 0, 9)]
    a, b = ([g["fingerprint"] for g in baca(GL=x)["groups"]] for x in (satu, dua))
    assert len(set(a)) == 2 and set(a) < set(b) and len(b) == 3


def test_nominal_minus_dan_akun_debit_kredit_satu_baris():
    h = baca(GL=[H, baris(4100, A, "retur", 0, -5), baris(1101, A, "retur", -5, 0)])
    assert [(l["debit"], l["credit"]) for l in h["groups"][0]["lines"]] == [(5, 0), (0, 5)] and not h["groups"][0]["errors"]
    h = baca(Jurnal=[["Tanggal", "Keterangan", "Akun Debit", "Akun Kredit", "Jumlah"], [A, "x", 6101, 1101, 50], [A, "y", 6102, 1101, 50]])
    assert isi(h) == [(["6101", "1101"], 50, []), (["6102", "1101"], 50, [])] and h["groups"][0]["reference"] is None


def test_tidak_ada_jurnal():
    with pytest.raises(ValueError):
        baca(Catatan=[["Nama", "Alamat"], ["a", "b"]])


def test_kolom_month_kosong_ditandai_tetapi_bukan_kesalahan():
    def isi_bulan(bulan, i):
        return [[None, "1102", "x", bulan, A, f"Sewa {i}", "P", 100 + i, 0], [None, "4101", "x", bulan, A, f"Sewa {i}", "P", 0, 100 + i], [None]]
    rows = [r for i in range(9) for r in isi_bulan(1, i)] + isi_bulan(None, 9)
    h = baca(GL=[H, *rows])
    tanda = [g for g in h["groups"] if g["month_blank"]]
    assert len(h["groups"]) == 10 and [g["total_debit"] for g in tanda] == [109] and tanda[0]["month_blank"] == "29-30" and not tanda[0]["errors"]
    # Kolom Month yang memang jarang diisi tidak dipakai sebagai tanda.
    assert not any(g["month_blank"] for g in baca(GL=[H, *[r for i in range(9) for r in isi_bulan(None, i)], *isi_bulan(1, 9)])["groups"])


def test_hanya_gl_dan_adj_walau_sheet_lain_berisi_jurnal():
    a = [H, baris(6101, A, "a", 9, 0), baris(1101, A, "a", 0, 9)]
    b = [H, baris(6102, B, "b", 7, 0), baris(1102, B, "b", 0, 7)]
    c = [H, baris(6103, B, "c", 5, 0), baris(1102, B, "c", 0, 5)]
    h = baca(GL_2026=a, Adjustment=b, Jurnal_Kas_Kecil=c)
    assert [x["sheet"] for x in h["sheets"] if x["used"]] == ["GL 2026", "Adjustment"] and len(h["groups"]) == 2
    with pytest.raises(w.PilihSheet) as e:   # tidak ada GL / ADJ: pengguna yang memilih
        baca(Kas=b, Bank=c)
    assert [x["sheet"] for x in e.value.sheets] == ["Kas", "Bank"]
    assert len(baca(Sheet1=b)["groups"]) == 1   # satu sheet jurnal saja tidak perlu dipilih


def test_pilihan_pengguna_menggantikan_aturan_nama():
    f = BytesIO()
    b = Workbook()
    b.active.title = "Kas"
    for r in [H, baris(6102, B, "b", 7, 0), baris(1102, B, "b", 0, 7)]:
        b.active.append(r)
    s = b.create_sheet("Bank")
    for r in [H, baris(6103, B, "c", 5, 0), baris(1102, B, "c", 0, 5)]:
        s.append(r)
    b.save(f)
    h = w.baca(f.getvalue(), "uji.xlsx", ["Bank"])
    assert [x["sheet"] for x in h["sheets"] if x["used"]] == ["Bank"] and len(h["groups"]) == 1


def _baris_bank(n, tgl, akun, nama, d, k, bank="bank permata 8993", bagian=1):
    from decimal import Decimal as D
    return dict(row=n, bank=bank, date=tgl, account=akun, name=nama, desc=f"transaksi {n}", party="", debit=D(d), credit=D(k), da=D(d), ca=D(k), blok=1, bagian=bagian, judul="JURNAL BANK", galat=[], bulan="1", ref="", kunci={}, dim={})


def test_buku_bank_satu_sisi_dipecah_per_transaksi():
    from datetime import date
    susun = w.susun if "w" in globals() else __import__("je_workbook").susun
    t = lambda h: date(2026, 1, h)  # noqa: E731
    rows = [_baris_bank(1, t(2), "2210", "Hutang usaha", 700, 0), _baris_bank(2, t(15), "1400", "Piutang", 0, 1000), _baris_bank(3, t(20), "7400", "Biaya Bank", 10, 0), _baris_bank(4, t(31), "1139", "Bank Permata 8993", 290, 0)]
    j = susun([dict(r) for r in rows])
    assert [x["how"] for x in j] == ["bank"] * 3 and [x["rows"][0]["date"] for x in j] == [t(2), t(15), t(20)]
    lawan = [x["rows"][1] for x in j]
    assert all(r["account"] == "1139" for r in lawan) and sum(r["debit"] - r["credit"] for r in lawan) == 290
    # total mutasinya tidak menutup, atau akun bank dipakai di tengah: tidak disentuh
    assert not any(x["how"] == "bank" for x in susun([dict(r) for r in rows[:3]] + [_baris_bank(4, t(31), "1139", "Bank Permata 8993", 291, 0)]))
    assert not any(x["how"] == "bank" for x in susun([_baris_bank(1, t(2), "1139", "Bank Permata 8993", 0, 700)] + [dict(r) for r in rows[1:3]] + [_baris_bank(4, t(31), "1139", "Bank Permata 8993", 1690, 0)]))


def test_buku_kas_kecil_dikenali_dari_baris_mutasi():
    """Nama buku dan nama akun ditulis berbeda, baris totalnya tertanggal sebelum transaksi terakhir, dan ada tambahan dengan totalnya sendiri."""
    t = lambda h: date(2026, 5, h)  # noqa: E731
    b = lambda no, h, akun, nama, d, k, ket: dict(_baris_bank(no, t(h), akun, nama, d, k), bank="petty cash kafe kapu", desc=ket)  # noqa: E731
    rows = [b(1, 2, "011.36", "Biaya Bahan Baku", 100, 0, "Es"), b(2, 30, "000.11", "Piutang Usaha", 0, 40, "Penjualan"), b(3, 26, "011.1100", "Pety Cash - Café Kapu Soemantri", 0, 60, "Murasi Transaksi - Petty Cash"),
            b(4, 31, "000.11", "Piutang Usaha", 0, 38, "Tambahan"), b(5, 31, "011.1100", "Pety Cash - Café Kapu Soemantri", 38, 0, "Mutasi Transaksi")]
    j = w.susun([dict(r) for r in rows])
    assert [x["how"] for x in j] == ["bank"] * 3 and all(x["rows"][1]["account"] == "011.1100" for x in j)
    assert not any(x["how"] == "bank" for x in w.susun([dict(r, desc="Setoran") for r in rows]))                                   # tanpa kata mutasi dan nama berbeda: tidak ditebak
    assert not any(x["how"] == "bank" for x in w.susun([dict(r) for r in rows[:2]] + [dict(rows[2], name="Biaya Lain")]))      # bukan akun kas / bank


def test_salah_ketik_kode_tahun_pembulatan_dan_baris_tanpa_bulan():
    def b(akun, tgl, d, c, bln=1, nama="Piutang"):
        return [None, akun, nama, bln, tgl, "Sewa", None, d, c, None, None]
    isi_biasa = [x for n in range(60) for x in (b("000.110", A, 1000 + n, 0), b("000.220", A, 0, 1000 + n, nama="Utang"), [])]
    h = baca(ADJ=[H, *isi_biasa, b(0.11, A, 50000, 0), b("000.220", A, 0, 50000, nama="Utang"), [], b("000.110", date(2025, 1, 9), 70000, 0), b("000.220", date(2025, 1, 9), 0, 70000, nama="Utang"), [],
                  b("000.110", B, 266759.2, 0), b("000.220", B, 0, 266760, nama="Utang"), [],
                  b("000.110", B, 90000, 0), b("000.220", B, 0, 90000, nama="Utang"), b("000.110", B, 80000, 0, bln=None), b("000.220", B, 0, 80000, bln=None, nama="Utang")])
    g = {x["total_debit"]: x for x in h["groups"]}
    assert all(not x["errors"] and [l["account_code"] for l in x["lines"]] == ["000.110", "000.220"] for x in h["groups"])
    assert "0.11 on row" in g[50000]["notes"] and g[70000]["entry_date"] == date(2026, 1, 9) and "09 Jan 2025" in g[70000]["notes"]
    assert "differ by 0.80" in g[266759.2]["notes"] and g[90000]["month_blank"] is None and g[80000]["month_blank"]


def test_satu_daftar_semua_buku_kas_dan_bank():
    kepala = ["NO", "COA", "Tanggal", None, "Ket. COA", "KETERANGAN", "DEBET", "KREDIT", None, "BOOK"]
    t = lambda bln, h=5, th=2026: datetime(th, bln, h)  # noqa: E731
    x = lambda akun, bln, nama, ket, d, k, buku=None, th=2026: [None, akun, t(bln, th=th), bln, nama, ket, d, k, None, buku]  # noqa: E731
    jumlah = [x(100, 1, "Kas", "BHK", 500, 320, th=2025), x(100, 2, "Kas", "BHK", 0, 40, th=2025), x(110, 1, "Bank BCA", "BCA giro", 300, 0, th=2025)]
    isi = [x(400, 1, "Pendapatan", "Sewa", 0, 500, "BHK"), x(110, 1, "Bank BCA", "Setor", 300, 0, "BHK"), *[x(500, 1, "Biaya", f"B{n}", 1, 0, "BHK") for n in range(20)], x(500, 2, "Biaya", "Materai", 40, 0, "BHK", th=5626),
           x(100, 1, "Kas", "terima dari kas", 0, 300, "BCA giro")]
    h = baca(GL=[kepala, *jumlah, [], *isi, *[x(500, 1, "Biaya", "z", 0, 0, "BHK") for _ in range(4)]])
    assert len(h["groups"]) == 24 and not any(g["errors"] for g in h["groups"]) and {g["entry_date"].year for g in h["groups"]} == {2026}
    saldo = {}
    for g in h["groups"]:
        for l in g["lines"]:
            saldo[l["account_code"]] = saldo.get(l["account_code"], 0) + l["debit"] - l["credit"]
    assert saldo == {"100": 500 - 320 - 40 - 300, "110": 300 + 300, "400": -500, "500": 60}     # sama dengan menjumlah semua baris di file
    assert "1 transfers" in h["sheets"][0]["reason"] and "both books" in h["sheets"][0]["reason"]
    # jumlah satu buku tidak cocok dengan barisnya: buku itu tidak ditebak
    salah = baca(GL=[kepala, x(100, 1, "Kas", "BHK", 500, 321, th=2025), *jumlah[1:], [], *isi])
    assert any(g["errors"] for g in salah["groups"])
