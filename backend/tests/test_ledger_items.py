"""Rincian AR / AP dari buku besar dan jurnal, penggantian tanpa dobel, dan pemeriksaan jawaban AI (ledger_items, data_ai). Murni Python."""

from datetime import date, datetime
from decimal import Decimal as D

import pytest

from modules.finance import data_ai, journal_items as ji, ledger_items as li, opening_list as ol
from modules.assets_and_equity import stock_list as sl
from modules.assets_and_equity.asset_list import TidakTerbaca
from test_asset_list import buku

T = date(2025, 12, 31)
JUDUL = ["NO", "MONTH", "TANGGAL", "NO INVOICE", "NO AKUN", "AKUN", "DESKRIPSI", "DEBIT", "KREDIT", "D/C", "Kode Desc"]


def baris(tgl, no, ket, debit=0, kredit=0, akun="2-20100", acuan=None):
    return [None, tgl.month, datetime(tgl.year, tgl.month, tgl.day), no, akun, "Hutang Usaha", ket, debit, kredit, debit - kredit, acuan]


BUKU = [["", "", "", "", "", "", "", 1, 1], JUDUL,
        baris(date(2025, 11, 1), "AP 11-1", "Sayur", kredit=100), baris(date(2025, 12, 5), "10881", "Faktur Pembelian #AP 11-1", debit=100),
        baris(date(2025, 12, 6), "AP 12-2", "Vendor: CV Maju. Kopi", kredit=300), baris(date(2025, 12, 20), "10882", "Faktur Pembelian #AP 12-2. Memo: cicil", debit=120),
        # 3 pembayaran untuk satu nomor yang tidak dikenal = jumlah 2 tagihan di tanggal yang sama
        baris(date(2024, 5, 31), "29", "(10029) Oven", kredit=1280), baris(date(2024, 5, 31), "31", "(10031) Mixer", kredit=410),
        baris(date(2024, 5, 31), "10071", "Faktur Pembelian #001/P/KB/X/23. Memo: a", debit=1000), baris(date(2024, 5, 31), "10072", "Faktur Pembelian #001/P/KB/X/23. Memo: b", debit=500), baris(date(2024, 5, 31), "10073", "Faktur Pembelian #001/P/KB/X/23", debit=190),
        baris(date(2025, 12, 9), "2896", "Bayar parkir", debit=15), baris(date(2026, 1, 3), "10883", "Purchase Invoice #AP 12-2", debit=180), baris(date(2026, 1, 4), "AP1/1", "Baru", kredit=77),
        baris(date(2025, 12, 1), "X", "akun lain", debit=9, akun="1-10001")]


def test_buku_besar_menjadi_tagihan_terbuka():
    s = li.baca_buku(buku(("Ringkas", [["a"]]), ("2-20100-Hutang Usaha", BUKU), ("Salinan", BUKU[:4])), ["2-20100"])
    assert [(x["sheet"], len(x["lines"]["220100"])) for x in s] == [("2-20100-Hutang Usaha", 12), ("Salinan", 2)]
    pilih = li.pilih_sheet(s, {"220100": "2101"}, {"2101": D(165)}, T, -1)
    assert (pilih["sheet"], pilih["saldo"], pilih["accounts"], pilih["terakhir"]) == ("2-20100-Hutang Usaha", D(165), ["2101"], date(2025, 12, 20))
    h = li.susun(pilih["baris"], T, -1)
    assert [(i["number"], i["amount"], i["review"], i["party"]) for i in h.items] == [("AP 12-2", D(180), None, "CV Maju. Kopi".split(".")[0]), ("2896", D(-15), "no_bill", "")]
    assert (h.tagihan, h.lunas, h.cara["number"], h.cara["group"]) == (4, 3, 2, 1) and sum(i["amount"] for i in h.items) == pilih["saldo"]


def test_buku_besar_tanpa_kolom_akun_dan_kelebihan_bayar():
    isi = [["PT X"], ["Date", "Number", "Description", "Debit", "Credit"], [datetime(2025, 12, 1), "AP/7", "Teh", 0, 50], [datetime(2025, 12, 2), "PAY-1", "Purchase Payment #AP/7", 80, 0], [datetime(2025, 12, 2), "PAY-2", "Purchase Payment #AP/7", 5, 0]]
    s = li.baca_buku(buku(("2-20100 Hutang", isi), ("Lain", isi)), ["2-20100"])
    assert [x["sheet"] for x in s] == ["2-20100 Hutang"]      # sheet tanpa kode akun tidak ditebak
    h = li.susun(s[0]["lines"]["220100"], T, -1)
    assert [(i["number"], i["amount"], i["review"]) for i in h.items] == [("AP/7", D(-35), "overpaid")]


def test_buku_besar_bukan_daftar_tagihan_atau_stok():
    raw = buku(("Hutang Usaha", BUKU))
    with pytest.raises(TidakTerbaca):
        ol.baca(raw, "ap")
    with pytest.raises(TidakTerbaca):
        sl.baca(buku(("Persediaan", BUKU)))


@pytest.mark.parametrize("nomor, bayar, hasil", [
    ("INV/WS399/XII/2025", date(2026, 1, 16), T), ("INV/WS/652/XI/2025", date(2026, 1, 16), date(2025, 11, 30)), ("AP 12-216", date(2026, 1, 3), T), ("AP 12-40", date(2026, 4, 3), T), ("AP 11/7", date(2026, 2, 1), date(2025, 11, 30)),
    ("002/P/KB/I/24", date(2026, 1, 1), date(2024, 1, 31)), ("INV/WS/530/I/2026", date(2026, 2, 1), None), ("AP5/149", date(2026, 6, 1), None), ("AP 12-3", date(2026, 12, 20), None), ("10032", date(2026, 1, 5), None), ("MANUAL", date(2026, 1, 5), None)])
def test_tanggal_dari_nomor(nomor, bayar, hasil):
    assert li.perkiraan_tanggal(nomor, bayar, T) == hasil


def item(id_, tgl, nilai, ket="", ref=None, pihak=ji.TANPA_NAMA):
    return ji.Item(ji.JE, id_, "d" + id_, "JE-" + id_, None, tgl, pihak, D(nilai), "2101", "", ket, ref=ref)


def test_invoice_lama_dari_pembayaran_di_jurnal():
    a = [item("1", date(2026, 1, 3), -100, "Purchase Invoice #AP 12-216"), item("2", date(2026, 1, 9), -50, "Purchase Payment #AP 12-216. Memo: sisa", pihak="CV A"),
         item("3", date(2026, 1, 9), 70, "Kopi", ref="AP1/5"), item("4", date(2026, 1, 12), -70, "Purchase Invoice #AP1/5"),
         item("5", date(2026, 1, 9), -30, "Credit Memo #10087 Sales Invoice #INV/WS/317/XI/2025"), item("6", date(2026, 1, 9), -20, "Purchase Invoice #AP 12-1; Purchase Invoice #AP 12-2")]
    ji.pasangkan(a)
    h = li.dari_jurnal(a, T, "ap")
    assert [(i["number"], i["amount"], i["party"], i["date"], i["estimated"]) for i in h["items"]] == [("AP 12-216", D(150), "CV A", T, True)] and h["unclear"] == 1


def ada(id_, no, nilai, sumber="journal", tgl=T, pihak="", kira=True):
    return {"id": id_, "document_no": no, "amount": D(nilai), "source": sumber, "document_date": tgl, "due_date": None, "party": pihak, "date_estimated": kira}


def baru(no, nilai, tgl=date(2025, 12, 9), pihak="CV MAJU"):
    return {"party": pihak, "number": no, "date": tgl, "due_date": None, "amount": D(nilai), "account": "2101", "notes": "", "estimated": False}


def test_data_lebih_lengkap_mengganti_tanpa_dobel():
    lama = [ada("a", "AP 12-216", 100), ada("b", "AP 12-9", 40), ada("c", "AP 12-20", 55)]
    b = [baru("AP12/216", 130), baru("AP 12-30", 70), baru("AP 12-2O", 55)]       # huruf O, bukan nol
    buang = li.rencana(lama, b, "file", True)
    assert [(i["action"], i["target"]) for i in b] == [("update", "a"), ("new", None), ("ask", None)] and b[2]["maybe"]["id"] == "c" and [x["id"] for x in buang] == ["b"]
    assert li.rencana(lama, b, "file", True, {2: "c"}) and (b[2]["action"], b[2]["target"]) == ("update", "c")
    assert [x["id"] for x in li.rencana(lama, b, "file", True, {2: None})] == ["b", "c"] and b[2]["action"] == "new"
    assert li.rencana(lama, b, "file", False) == []                                # belum lengkap: yang lama tetap ada


def test_data_yang_lebih_lemah_hanya_melengkapi_nama():
    lama = [ada("a", "AP 12-216", 100, "file", date(2025, 12, 9), kira=False)]
    b = [baru("AP 12-216", 90)]
    assert li.rencana(lama, b, "ledger", True) == [] and (b[0]["action"], b[0]["target"]) == ("keep", "a")
    b = [baru("AP 12-216", 100, pihak="PT LAIN SEKALI")]                             # nomor sama milik vendor lain bukan dobel
    li.rencana([{**lama[0], "party": "CV MAJU"}], b, "file", False)
    assert b[0]["action"] == "new"
    lama = [ada("a", "10001", 100, "ledger", date(2025, 12, 9), "MOKAPOS OUTLET", False)]     # nama dari teks keterangan kalah dari daftar asli
    b = [baru("10001", 100)]
    li.rencana(lama, b, "file", False)
    assert (b[0]["action"], b[0]["target"], b[0]["party"]) == ("update", "a", "CV MAJU")


def test_usul_nilai_sama_mendahulukan_tagihan_sebelum_pembayaran():
    bayar = [item("des", date(2026, 1, 11), -9), item("jan", date(2026, 2, 10), -9), item("lain", date(2026, 3, 1), -5), item("jauh", date(2025, 12, 21), -7)]
    tagih = [item("2903", date(2025, 11, 30), 9), item("2905", date(2026, 1, 31), 9), item("nanti", date(2026, 4, 1), 5), item("x", date(2026, 3, 6), 7)]
    assert {k: t.id for k, t in li.usul_nilai_sama(bayar, tagih).items()} == {"des": "2903", "jan": "2905", "lain": "nanti"}


def test_beda_buku_besar_dan_jurnal():
    f = [("2101", date(2026, 1, 1), D("99.6"), "A", ""), ("2101", date(2026, 1, 5), D(50), "B", ""), ("2101", date(2026, 2, 1), D(7), "C", "")]
    b = [("2101", date(2026, 1, 1), D(100), "a", ""), ("2101", date(2026, 3, 9), D(50), "b", ""), ("2101", date(2026, 2, 1), D(8), "c", ""), ("2101", date(2026, 2, 2), D(8), "d", "")]
    kiri, kanan = li.beda_baris(f, b)
    assert [x[3] for x in kiri] == ["C"] and [x[3] for x in kanan] == ["c", "d"]


def test_jawaban_ai_diperiksa():
    raw = buku(("Data", [["x"], ["tgl nota", "nota", "sisa"], [datetime(2025, 12, 1), "N-1", 10]]))
    s = {c["sheet"]: 3 for c in data_ai.cuplikan(raw)}
    ok = data_ai.periksa_susunan({"kind": "list", "sheet": "Data", "header_row": 1, "columns": {"date": 0, "number": 1, "outstanding": 2, "karangan": 1}}, ["list"], s)
    assert ok["columns"] == {"date": 0, "number": 1, "outstanding": 2} and ol.baca_susunan(raw, ok)["items"][0]["amount"] == D("10.00")
    for salah in ({"kind": "none"}, {"kind": "list", "sheet": "Lain", "header_row": 1}, {"kind": "list", "sheet": "Data", "header_row": 1, "columns": {"date": 0, "number": 1}}, {"kind": "list", "sheet": "Data", "header_row": 1, "columns": {"date": 0, "number": 1, "outstanding": 9}}):
        with pytest.raises(data_ai.AiGagal):
            data_ai.periksa_susunan(salah, ["list"], s)
    baris_ = {"L1": {"id": "p1", "amount": -100.0, "party": ""}, "L2": {"id": "p2", "amount": -80.0, "party": ""}, "L3": {"id": "p3", "amount": 5.0, "party": ""}, "L4": {"id": "p4", "amount": -5.0, "party": "CV A"}}
    calon = {"B1": {"id": "t1", "number": "AP1", "date": T, "open": 150.0, "party": ""}}
    r = data_ai.periksa_saran({"suggestions": [{"line": "L1", "bill": "B1", "reason": "sama"}, {"line": "L2", "bill": "B1"}, {"line": "L3", "party": "ud tiga"}, {"line": "L4", "party": "lain"}, {"line": "L9", "bill": "B1"}, {"line": "L1", "party": "dua kali"}]}, baris_, calon)
    assert [(x["id"], x["kind"], x["party"]) for x in r] == [("p1", "match", None), ("p3", "name", "UD TIGA")]


def test_menyimpan_rincian_tidak_membuang_hitungan_buku_besar():
    import db_client as dbc
    for s in ("INSERT INTO finance_opening_items (id) VALUES (1)", "update finance_journal_items set party = 'x'"):
        assert dbc._POLA_TULIS.match(s) and dbc._BUKAN_BUKU.match(s)
    for s in ("INSERT INTO financial_transaction_journal_entry_draft_lines (id) VALUES (1)", "UPDATE management_client_coa SET acc_no = '1'", "WITH a AS (SELECT 1) INSERT INTO gl_entries SELECT 1"):
        assert dbc._POLA_TULIS.match(s) and not dbc._BUKAN_BUKU.match(s)


def test_tagihan_yang_dibayar_sesudah_saldo_awal_tetap_terbuka():
    isi = [JUDUL, baris(date(2025, 11, 9), "AP 11-54", "Foil", kredit=30), baris(date(2025, 11, 20), "2899", "Bayar lain", debit=30), baris(date(2026, 1, 7), "10899", "Faktur Pembelian #AP 11-54", debit=30),
           baris(date(2025, 8, 18), "10007", "Retur", kredit=143), baris(date(2025, 8, 19), "AP08-103", "Tepung", kredit=120), baris(date(2025, 9, 12), "10026", "Kredit Memo #10007. Faktur Pembelian #AP08-103", debit=120),
           # nomor yang sama dipakai lagi tahun berikutnya: pembayaran 2026 bukan untuk tagihan 2025
           baris(date(2025, 2, 18), "AP02-82", "Listrik", kredit=88), baris(date(2025, 2, 18), "10700", "Faktur Pembelian #AP02-83", debit=88), baris(date(2026, 2, 5), "AP2/82", "Sayur", kredit=9), baris(date(2026, 3, 5), "11000", "Purchase Invoice #AP2/82", debit=9)]
    h = li.susun(li.baca_buku(buku(("Hutang", isi)), ["2-20100"])[0]["lines"]["220100"], T, -1)
    assert {i["number"]: i["amount"] for i in h.items} == {"AP 11-54": D(30), "10007": D(143), "2899": D(-30)}
