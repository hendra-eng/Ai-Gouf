"""Akun kontrol, rincian AR / AP dari jurnal, dan pencocokan dengan Trial Balance (modules/finance/control_*, journal_*). Murni Python."""

import random
from datetime import date
from decimal import Decimal as D

import pytest

from modules.finance import control_accounts as ca, control_check as cc, journal_items as ji, journal_names as jn, receivables_payables_v1 as rp
from modules.financial_statements import ringkasan_core as rc


def akun(nama, klas="ASSET", std=None, head=None, sub=None):
    return {"account_name": nama, "account_classification": klas, "standard_account_code": std, "account_head": head, "account_sub": sub}


@pytest.mark.parametrize("a, peran", [
    (akun("Vendor Payable", "LIABILITY"), "ap"), (akun("Utang Usaha", "LIABILITY"), "ap"), (akun("Accounts Payable", "LIABILITY"), "ap"),
    (akun("Vendor Payable", "LIABILITY", "std_liability_current_payable_other"), "ap"),
    (akun("Dividend Payable", "LIABILITY"), None), (akun("Tax Payable - Art.21", "LIABILITY"), None), (akun("BPJS Payable", "LIABILITY"), None),
    (akun("Apa saja", "LIABILITY", "std_liability_current_payable_trade"), "ap"),
    (akun("Customer Receivable"), "ar"), (akun("Shareholder Receivable"), None), (akun("Piutang Karyawan"), None), (akun("Piutang Usaha"), "ar"),
    (akun("Piutang Pajak", std="std_asset_current_tax_vat_receivable"), None),
    (akun("Persediaan Barang Dagang"), "inventory"), (akun("Office Equipment"), "fa_cost"), (akun("Accumulated Depreciation"), "fa_accum"),
    (akun("Akum. Peny. Kendaraan", std="std_asset_noncurrent_ppe_accum_depreciation"), "fa_accum"), (akun("Kendaraan", std="std_asset_noncurrent_ppe_vehicle"), "fa_cost"),
    (akun("Persediaan Barang Makanan", std="ind_i_inventory_food_beverage"), "inventory"), (akun("Goods in Transit", std="ind_g_inventory_transit"), "inventory"),
    (akun("Guest / OTA Receivables", std="ind_i_receivable_guest_ota"), "ar"), (akun("Guest Deposits", "LIABILITY", "ind_i_liability_guest_deposit"), None),
    (akun("Akumulasi Amortisasi Intangible"), None), (akun("Bank - BCA"), None), (akun("Prepaid Expense"), None), (akun("Biaya Vendor Payable", "EXPENSE"), None),
])
def test_usul_akun(a, peran):
    assert ca.usul(a) == peran


def item(id, tgl, nilai, pihak="FLYBALI", **k):
    return ji.Item(ji.JE, id, f"d{id}", f"JE-{id}", None, tgl, pihak, D(str(nilai)), "2101", "Vendor Payable", None, **k)


def pasang(i):
    return sorted((lawan.id, float(n)) for lawan, n, _, _ in i.pasangan)


def test_nominal_sama_didahulukan_lalu_paling_lama():
    a, b, c = item("a", date(2026, 1, 1), 100), item("b", date(2026, 1, 5), 70), item("c", date(2026, 1, 9), -70)
    d = item("d", date(2026, 2, 1), -60)
    ji.pasangkan([d, c, b, a])
    assert pasang(c) == [("b", 70.0)] and pasang(d) == [("a", 60.0)] and a.sisa == 40 and b.sisa == 0


def test_pilihan_orang_menang_dan_tanpa_otomatis_dihormati():
    a, b = item("a", date(2026, 1, 1), 100), item("b", date(2026, 1, 2), 100)
    c, d = item("c", date(2026, 1, 3), -100, pilihan="b"), item("d", date(2026, 1, 3), -100, tanpa_otomatis=True)
    ji.pasangkan([a, b, c, d])
    assert pasang(c) == [("b", 100.0)] and c.pasangan[0][3] is True and d.pasangan == [] and a.sisa == 100


def test_tanpa_nama_dan_beda_pihak_tidak_dipasangkan():
    a, b = item("a", date(2026, 1, 1), 100, ji.TANPA_NAMA), item("b", date(2026, 1, 2), -100, ji.TANPA_NAMA)
    c, d = item("c", date(2026, 1, 1), 100, "X"), item("d", date(2026, 1, 2), -100, "Y")
    ji.pasangkan([a, b, c, d])
    assert not any(i.pasangan for i in (a, b, c, d))


def test_saldo_per_tanggal_selalu_sama_dengan_buku_besar():
    r = random.Random(7)
    for _ in range(60):
        items = [item(str(n), date(2026, r.randint(1, 12), r.randint(1, 28)), r.choice([-1, 1]) * r.randint(1, 500), r.choice(["A", "B", ji.TANPA_NAMA]),
                      tanpa_otomatis=r.random() < .1, pilihan=str(r.randint(0, 25))) for n in range(25)]
        ji.pasangkan(items)
        docs = ji.ke_dokumen(items)
        for bulan in (1, 4, 6, 9, 12):
            per = date(2026, bulan, 15)
            assert sum(d.sisa(per) for d in docs) == sum(i.nilai for i in items if i.tanggal <= per)
            for d in docs:      # tagihan tidak pernah negatif, pembayaran tidak pernah positif
                assert d.sisa(per) <= 0 if d.kredit else d.sisa(per) >= 0


def test_rekap_dan_kpi_memuat_pembayaran_tanpa_tagihan():
    items = [item("a", date(2026, 1, 1), 100, "A"), item("b", date(2026, 2, 1), -30, "B")]
    ji.pasangkan(items)
    docs, per = ji.ke_dokumen(items), date(2026, 3, 1)
    rek = rp._rekap_pihak(docs, per, False, True)
    assert rek["totals"]["total"] == 70 and rek["totals"]["unapplied"] == -30 and {x["party"]: x["total"] for x in rek["rows"]} == {"A": 100, "B": -30}
    assert rp._total_sisa(docs, per) == 70 and rp._jumlah_pihak(docs, per) == 2
    assert rp._terkumpul(docs, date(2026, 2, 1), per) == 30 and rp._total_telat(docs, per) == 0
    d = rp._dok_dict(docs[0], per)
    assert d["no_due_date"] and d["status"] == "open" and d["available"] == 0 and d["source"] == "journal_entry"
    assert rp._dok_dict(docs[1], per)["status"] == "unapplied"


def test_jatuh_tempo_yang_diisi_dihitung_terlambat():
    a = item("a", date(2026, 1, 1), 100, tempo=date(2026, 1, 31))
    ji.pasangkan([a])
    d = ji.ke_dokumen([a])[0]
    assert d.telat(date(2026, 3, 2)) == 30 and rp._status(d, date(2026, 3, 2)) == "overdue"


@pytest.mark.parametrize("a, b, sama", [
    ("FLYBALI", "FLY BALI HELI", True), ("I NYOMAN MURTAWAN", "WAHANA (I NYOMAN MURTAWAN)", True), ("PT BILA PENIDA MAJ", "BILA PENIDA RESORT & FARM", True),
    ("PT MAJU JAYA", "CV MAJU JAYA", True), ("I GEDE KARIYANA", "I GEDE TAMPAYANA", False), ("WAYAN SUDIRSA", "WAYAN SUKERTA", False), ("PT A", "PT B", False), ("PT", "CV", False),
])
def test_nama_mirip(a, b, sama):
    assert ji.mirip(a, b) is sama and ji.mirip(b, a) is sama


def test_usulan_gabung_memakai_nama_tersering_dan_menghormati_penolakan():
    nama = {"FLYBALI": 40, "FLY BALI HELI": 9, ji.TANPA_NAMA: 3}
    assert ji.usul_gabung(nama, set()) == [{"names": ["FLY BALI HELI", "FLYBALI"], "suggested": "FLYBALI"}]
    assert ji.usul_gabung(nama, {("FLY BALI HELI", "FLYBALI")}) == []


def test_nama_dari_file_dipasangkan_dari_urutan_dan_nominal():
    f = [{"debit": 0, "credit": 100.0, "party": "Fly Bali"}, {"debit": 100.0, "credit": 0, "party": ""}]
    assert jn.nama_per_baris(f, [("x", "2101", D(0), D("100.00")), ("y", "5237", D("100.00"), D(0))]) == {"x": "FLY BALI"}
    # Jurnalnya diedit: hanya nominal yang menunjuk ke satu nama.
    assert jn.nama_per_baris(f, [("y", "5237", D("100.00"), D(0)), ("x", "2101", D(0), D("100.00")), ("z", "2101", D(0), D(5))]) == {"x": "FLY BALI"}
    kembar = [{"credit": 5, "party": "A"}, {"credit": 5, "party": "B"}]
    assert jn.nama_per_baris(kembar, [("x", "2101", D(0), D(5))]) == {}


@pytest.mark.parametrize("besar, bantu, ada_akun, rinci, status", [
    (0, 0, False, False, "not_set"), (0, 0, True, False, "empty"), (0, 0, True, True, "matched"), (100, 0, True, False, "no_details"),
    (100, 100, True, False, "no_details"), (100, 100, True, True, "matched"), (100, 90, True, True, "difference"), (D("100.4"), 100, True, True, "matched"),
])
def test_status(besar, bantu, ada_akun, rinci, status):
    assert cc.tentukan_status(D(besar), D(bantu), ada_akun, rinci) == status


def test_buang_yang_sama_memakai_nominal_bagian_dan_tanggal_terdekat():
    k = lambda no, tgl, n, part="cost": {"part": part, "document_no": no, "date": tgl, "amount": n}  # noqa: E731
    a, b = cc.buang_yang_sama([k("1", "2026-01-05", 100), k("2", "2026-03-01", 50), k("3", "2026-01-01", 7)],
                              [k("x", "2026-06-01", 100), k("y", "2026-01-06", 100), k("z", "2026-01-01", 7, "accum")])
    assert [x["document_no"] for x in a] == ["2", "3"] and [x["document_no"] for x in b] == ["x", "z"]


def test_ringkasan_mengikuti_akun_kontrol():
    info = {"section": "current_liabilities", "name": "Vendor Payable", "cash_flow_category": None, "standard_account_code": None}
    assert rc._kata_kunci(info, "2101") == "kewajiban lancar lainnya"
    assert rc._kata_kunci(info, "2101", {"2101": "ap"}) == "hutang usaha"
    piutang = {**info, "section": "current_assets", "name": "Shareholder Receivable"}
    assert rc._kata_kunci(piutang, "1305") == "lancar piutang usaha" and rc._kata_kunci(piutang, "1305", {}) == "lancar"


def test_pembayaran_dipasangkan_lewat_nomor_yang_disebut():
    from datetime import date as T
    from decimal import Decimal as N

    def i(id_, tgl, nilai, ket, ref=None, pihak=ji.TANPA_NAMA, **lain):
        return ji.Item("journal_entry", id_, id_, id_, None, tgl, pihak, N(nilai), "2101", "Hutang", ket, ref=ref, **lain)
    t1, t2 = i("t1", T(2026, 1, 5), 100, "Beli", "AP1/118"), i("t2", T(2026, 1, 6), 100, "Beli", "INV/WS494/I/2026", "TOKO A")
    lama, baru = i("l", T(2026, 8, 1), 70, "x", "AP8/84"), i("b", T(2027, 8, 1), 70, "x", "AP8/84")
    b1 = i("b1", T(2026, 1, 20), -60, "Purchase Payment #AP 1-118. Memo: cicil")
    b2 = i("b2", T(2026, 1, 21), -100, "Sales Invoice #INV/WS/494/I/2026")
    b3 = i("b3", T(2026, 1, 7), -40, "Purchase Invoice #AP 11-18")            # nomor lain yang angkanya kebetulan berurutan sama
    b4 = i("b4", T(2027, 8, 9), -70, "Purchase Payment #AP8/84")              # nomor dipakai lagi tahun berikutnya
    b5 = i("b5", T(2026, 1, 22), -500, "Purchase Payment #AP1/118")           # lebih besar dari tagihannya
    b6 = i("b6", T(2026, 1, 23), -10, "Purchase Payment #AP1/118", tanpa_otomatis=True)
    ji.pasangkan([b6, b5, b4, b3, b2, b1, baru, lama, t2, t1])
    assert [(x[0].id, x[1]) for x in t1.pasangan] == [("b1", 60)] and t1.sisa == 40
    assert b2.pasangan[0][0] is t2 and b2.pihak == "TOKO A" and t2.sisa == 0
    assert b4.pasangan[0][0] is baru and not lama.pasangan and not (b3.pasangan or b5.pasangan or b6.pasangan)
    assert ji.nomor_dokumen("Sheet GL, row 1-2 | Ref INV/1/2026", "Import", "file.xlsx") == "INV/1/2026" and ji.nomor_dokumen("Sheet GL, row 1", "Import", "file.xlsx") is None
    assert ji.nomor_dokumen(None, "Manual", "AP11/212") == "AP11/212"
