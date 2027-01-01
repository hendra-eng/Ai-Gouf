"""Mengenali jurnal yang sama pada upload berikutnya (journal_versions). Murni Python, tanpa database."""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules" / "transactions"))
import journal_versions as jv  # noqa: E402

AKUN = {"000.11005101": "140008", "000.31001101": "710004", "000.62001101": "620011"}
OKT = date(2026, 10, 31)


def akun(l):
    return AKUN.get(l["account_code"], l["account_code"])


def j(uraian, debit, kredit, n, tgl=OKT, **lain):
    lines = [dict(account_code=debit, description=uraian, debit=n, credit=0), dict(account_code=kredit, description=uraian, debit=0, credit=n)]
    return jv.buat(uraian, tgl, lines, akun, **lain)


def tersimpan(*isi, terkunci=True):
    """Jurnal tersimpan memakai acc_no; lima jurnal tetap membuat bulannya terbaca dimuat ulang."""
    return [j(u, d, k, n, berkas="f1", nomor=f"JE-{i}", terkunci=terkunci, **(x[0] if x else {})) for i, (u, d, k, n, *x) in enumerate([*TETAP, *isi])]


TETAP = [(f"Belanja {c}", "610001", "110001", 100 + i) for i, c in enumerate("abcde")]


def di_file(*isi):
    return [j(u, d, k, n, **(x[0] if x else {})) for u, d, k, n, *x in [*TETAP, *isi]]


@pytest.mark.parametrize("lama, baru", [      # kasus AADL November 2026: lolos sebagai jurnal baru karena kode akunnya dibandingkan apa adanya
    (("Pencairan Bunga Deposito", "620011", "140008", 1701353), ("Pencairan Bunga Deposito", "000.62001101", "000.11005101", 1701370.2)),
    (("ACCRUE BUNGA KE-1 Oktober", "140008", "710004", 2212329), ("ACCRUE BUNGA 1M KE-1 Oktober", "000.11005101", "000.31001101", 2212329)),
    (("Virtual Office 1 Th Oktober 2026", "810004", "140009", 493950), ("Virtual Office - 2Tahun", "810004", "140009", 493950)),
])
def test_versi_berubah_dari_jurnal_posted_ditahan_dan_draft_diganti(lama, baru):
    h = jv.cocokkan(di_file(baru), tersimpan(lama))
    assert [(b.asal, l.nomor) for b, l in h.tahan] == [(baru[0], "JE-5")] and len(h.sama) == 5 and not h.ganti and not h.hilang
    h = jv.cocokkan(di_file(baru), tersimpan(lama, terkunci=False))
    assert [(b.asal, l.nomor) for b, l in h.ganti] == [(baru[0], "JE-5")] and not h.tahan


def test_isi_sama_dengan_kode_akun_lain_atau_voucher_bergeser_dilewati():
    lama = tersimpan(("Bunga", "140008", "710004", 50, dict(voucher="GL-7")))
    h = jv.cocokkan(di_file(("Bunga", "000.11005101", "000.31001101", 50, dict(voucher="GL-8"))), lama)
    assert len(h.sama) == 6 and not (h.tahan or h.ganti or h.hilang)


def test_transaksi_kembar_dan_file_lain_tidak_tertahan():
    satu = ("Biaya Transfer", "810001", "110001", 2500)
    h = jv.cocokkan(di_file(satu, satu, satu), tersimpan(satu, satu))
    assert len(h.sama) == 7 and not h.tahan                                                        # yang ketiga memang baru
    lain = [j(f"Listrik unit {i}", "610001", "110001", 900 + i) for i in range(5)]                # cabang lain, akun dan tanggal sama
    h = jv.cocokkan(lain, tersimpan())
    assert not (h.sama or h.tahan or h.ganti or h.hilang)


def test_jurnal_hilang_hanya_dilaporkan_di_bulan_yang_dimuat_ulang():
    lama = tersimpan(("Sewa", "610009", "210001", 70))
    assert [l.nomor for l in jv.cocokkan(di_file(), lama).hilang] == ["JE-5"]
    assert not jv.cocokkan(di_file(), lama, terjawab=["JE-5"]).hilang
    assert not jv.cocokkan([j("November", "610001", "110001", 5, date(2026, 11, 2))], lama).hilang


def test_dikeluarkan_disunting_dan_dipecah():
    sewa = ("Sewa", "610009", "210001", 100)
    for tanda in ("dikeluarkan", "disunting", "punya_aset"):
        h = jv.cocokkan(di_file(("Sewa", "610009", "210001", 90)), tersimpan((*sewa, {tanda: True}), terkunci=False))
        assert len(h.tahan) == 1 and not h.ganti, tanda
    h = jv.cocokkan(di_file(("Sewa pagi", "610009", "210001", 60), ("Sewa sore", "610009", "210001", 40)), tersimpan(sewa))
    assert len(h.tahan) >= 1 and not h.ganti and not h.hilang


def test_lama_belum_valid_jurnal_manual_dan_bulan_yang_banyak_direvisi():
    h = jv.cocokkan(di_file(("Sewa kantor", "610009", "210001", 105)), tersimpan(("Sewa kantor Oktober", "9.9", "210001", 100, dict(dipakai=False)), terkunci=False))
    assert len(h.tahan) == 1                                                                       # kalau lolos, keduanya bisa menjadi jurnal
    manual = j("Servis AC", "610009", "110001", 850, nomor="JE-M", luar=True, disunting=True)
    h = jv.cocokkan(di_file(("Servis AC", "610009", "110001", 875)), [*tersimpan(), manual])
    assert [l.nomor for _, l in h.tahan] == ["JE-M"] and not jv.cocokkan(di_file(), [*tersimpan(), manual]).hilang
    sep = date(2026, 9, 30)
    a = [j(f"September {i}", "610001", "110001", 500 + i, sep, berkas="f1", terkunci=True) for i in range(9)]
    b = [j(f"September {i}", "610001", "110001", 500 + i, sep) for i in range(9)]
    h = jv.cocokkan([*b, j("Koreksi", "610009", "110001", 9)], [*a, j("Asli", "610009", "110001", 7, berkas="f1", terkunci=True)])
    assert len(h.tahan) == 1                                                                       # Oktober berubah seluruhnya, September utuh


def test_versi_lebih_kosong_tidak_mengganti():
    h = jv.cocokkan(di_file(("Sewa kantor", "", "210001", 100, dict(seimbang=False))), tersimpan(("Sewa kantor", "610009", "210001", 100), terkunci=False))
    assert len(h.simpan) == 1 and not h.ganti


def test_catatan_perubahan():
    a, b = j("Bunga", "1", "2", 10), j("Bunga", "1", "2", 12.5, date(2026, 10, 30))
    assert jv.perubahan(b, a) == "date 31 Oct 2026 to 30 Oct 2026, amount 10 to 12,50"


# ------------------------------------------------------------------ satu jurnal dipecah, atau beberapa digabung
def _j(asal, baris, tgl=date(2026, 5, 7), **k):
    return jv.buat(asal, tgl, [dict(account_code=a, debit=d, credit=c, description=u) for a, d, c, u in baris], lambda l: l["account_code"], **k)


def _isi_bulan(n=6, **k):
    """Jurnal lain di bulan yang sama yang tidak berubah, supaya bulannya dikenali sebagai dimuat ulang."""
    return [_j(f"X{i}", [("6", 100.0 + i, 0, f"biaya {i}"), ("1", 0, 100.0 + i, f"biaya {i}")], date(2026, 5, 20), nomor=f"X{i}", berkas="lama", **k) for i in range(n)]


PECAHAN = [[("242", 102041.0, 0, f"PAY BILLING {k}"), ("241", 0, 102041.0, f"PAY BILLING {k}")] for k in ("0420473467", "0420176721", "0420239063")]


@pytest.mark.parametrize("utuh", [
    [b for p in PECAHAN for b in p],                                                     # baris lamanya sudah terpisah, hanya jurnalnya satu
    [("242", 306123.0, 0, "PAY BILLING 0420473467"), ("241", 0, 306123.0, "PAY BILLING 0420473467")],   # lamanya satu baris berisi jumlahnya
])
def test_posted_dipecah_semua_pecahannya_ditahan(utuh):
    lama = [_j("JE-1", utuh, nomor="JE-1", berkas="lama", terkunci=True), *_isi_bulan(terkunci=True)]
    baru = [_j(f"N{i}", p) for i, p in enumerate(PECAHAN)] + _isi_bulan() + [_j("LAIN", [("242", 102041.0, 0, "PAY BILLING 0421735642"), ("241", 0, 102041.0, "PAY BILLING 0421735642")], date(2026, 6, 11))]
    h = jv.cocokkan(baru, lama)
    assert sorted(b.asal for b, _ in h.tahan) == ["N0", "N1", "N2"] and {l.nomor for _, l in h.tahan} == {"JE-1"}
    assert set(h.susunan.values()) <= {"split into 3 journals"} and not h.hilang


def test_draft_dipecah_diganti_tanpa_bertanya():
    lama = [_j("JE-1", [b for p in PECAHAN for b in p], nomor="JE-1", berkas="lama"), *_isi_bulan()]
    h = jv.cocokkan([_j(f"N{i}", p) for i, p in enumerate(PECAHAN)] + _isi_bulan(), lama)
    lolos = {"N0", "N1", "N2"} - {b.asal for b, _ in h.tahan}
    assert not h.tahan or len(h.tahan) == 3                                               # tidak pernah sebagian saja
    assert len(h.ganti) == 1 if lolos else not h.ganti


def test_beberapa_jurnal_posted_digabung_ditahan():
    lama = [_j(f"JE-{i}", p, nomor=f"JE-{i}", berkas="lama", terkunci=True) for i, p in enumerate(PECAHAN)] + _isi_bulan(terkunci=True)
    h = jv.cocokkan([_j("N", [("242", 306123.0, 0, "Pajak Mei"), ("241", 0, 306123.0, "Pajak Mei")])] + _isi_bulan(), lama)
    assert [b.asal for b, _ in h.tahan] == ["N"] and h.susunan and "JE-0" in next(iter(h.susunan.values())) and not h.hilang


def test_jurnal_baru_di_hari_yang_sama_tidak_dianggap_pecahan():
    lama = [_j("JE-1", [("242", 306123.0, 0, "Pajak"), ("241", 0, 306123.0, "Pajak")], nomor="JE-1", berkas="lama", terkunci=True), *_isi_bulan(terkunci=True)]
    baru = [_j("SAMA", [("242", 306123.0, 0, "Pajak"), ("241", 0, 306123.0, "Pajak")])] + [_j(f"N{i}", p) for i, p in enumerate(PECAHAN)] + _isi_bulan()
    h = jv.cocokkan(baru, lama)
    assert not h.tahan and not h.ganti                                                    # jurnal lamanya masih ada di file, jadi ketiganya memang tambahan
