"""Aturan data ganda untuk upload dan input manual (tanpa database)."""
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules" / "transactions"))
import duplicate_policy as p  # noqa: E402

T = date(2026, 9, 15)
KELAS = {"1102": ("ASSET", "std_asset_current_cash_bank", True), "1201": ("ASSET", "std_asset_current_receivable_trade", False), "2101": ("LIABILITY", "std_liability_current_payable_trade", False),
         "4101": ("REVENUE", "", False), "6101": ("EXPENSE", "", False)}


def jurnal(uraian, d, k, n=100, no="JE-2026-09-00001", ref=(), modul="journal-entry", pihak="", tgl=T):
    sig, dampak = p.baris([(d, n, 0), (k, 0, n)], KELAS)
    return p.Dok(modul, no, tgl, no, frozenset(map(p.nomor, ref)), pihak, uraian, sig=sig, effects=dampak)


def jual(no, pihak, n=100, refs=None, uraian="", tgl=T):
    n = Decimal(n)
    return p.Dok("sales", no, tgl, no, frozenset({p.nomor(no)}) if refs is None else refs, pihak, uraian, sig=frozenset({("dpp", n)}), effects=frozenset({("revenue", n), ("receivable", n)}))


def beli(no, pihak, faktur, n=100):
    n = Decimal(n)
    return p.Dok("purchase", no, T, no, frozenset({p.nomor(faktur)} - {""}), pihak, "", sig=frozenset({("total", n)}), effects=frozenset({("expense", n), ("payable", n)}))


def test_jurnal_sama_walau_nomor_dan_huruf_beda():
    a = jurnal("Gaji Staf  September", "6101", "1102")
    assert p.sama(a, jurnal("gaji staf september", "6101", "1102", no="JE-2026-09-00009"))
    for b in (jurnal("Gaji gudang", "6101", "1102"), jurnal("Gaji Staf September", "6101", "1102", 101), jurnal("Gaji Staf September", "6101", "2101"),
              jurnal("Gaji Staf September", "6101", "1102", tgl=date(2026, 9, 16))):
        assert not p.sama(a, b)


def test_nomor_dokumen_luar_berbeda_bukan_ganda():
    a = jurnal("Listrik", "6101", "1102", ref=["TRX-991"], modul="bank-cash", no="CP-2609-0001", pihak="PLN")
    assert not p.sama(a, jurnal("Listrik", "6101", "1102", ref=["TRX-992"], modul="bank-cash", no="CP-2609-0002", pihak="PLN"))
    assert p.sama(a, jurnal("Listrik", "6101", "1102", ref=["trx 991"], modul="bank-cash", no="CP-2609-0002", pihak="PLN"))
    assert not p.sama(jual("INV-1", "PT A"), jual("INV-2", "PT A")) and p.sama(jual("INV-1", "PT A"), jual("inv 1", "PT A"))
    assert p.sama(jual("INV/2026/0009", "pt a", refs=frozenset()), jual("INV-1", "PT A"))  # input manual: nomor bawaan form diabaikan


def test_lintas_halaman_dilihat_dari_dampaknya():
    inv = jual("INV-77", "PT Maju")
    assert p.sama(jurnal("Penjualan PT Maju", "1201", "4101"), inv) and p.sama(inv, jurnal("INV-77", "1201", "4101"))
    assert p.sama(jurnal("Terima dari PT Maju", "1102", "4101"), inv)           # pendapatannya tercatat dua kali
    assert not p.sama(jurnal("Pelunasan PT Maju INV-77", "1102", "1201"), inv)  # pelunasan, bukan penjualan
    assert not p.sama(jurnal("Penjualan", "1201", "4101"), inv)                 # tidak ada petunjuk yang sama
    assert p.sama(jurnal("Tagihan F-1001", "6101", "2101"), beli("PO-1", "CV S", "F-1001"))
    assert p.sama(jurnal("Biaya admin bank", "6101", "1102"), jurnal("Biaya admin bank", "6101", "1102", modul="bank-cash", no="CP-2609-0001"))


def test_transaksi_kembar_dihitung_jumlahnya():
    satu = lambda i: jurnal("Biaya admin", "6101", "1102", no=f"JE-2026-09-0000{i}")
    assert set(p.cocokkan([satu(i) for i in range(3)], [satu(i) for i in range(5, 7)])) == {0, 1}
    assert p.cocokkan([satu(1)], []) == {} and p.cocokkan([jual("A1", "x", tgl=None)], [jual("A1", "x")]) == {}


def test_nomor_dan_catatan():
    assert [p.nomor(x) for x in ("INV-001/A", "OPEX", "laporan 2026.xlsx", None, "12", "O-46024-01")] == ["inv001a", "", "", "", "", "o4602401"]
    assert p.kalimat([jual("INV-1", "PT A")], 3).startswith(p.PESAN + " All 3 transactions") and "15 Sep 2026" in p.kalimat([jual("INV-1", "x")])
