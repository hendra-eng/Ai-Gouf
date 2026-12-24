"""Cocokkan AR / AP dengan buku besar (modules/finance/control_check.py). Bagian DB: lihat test_gl_ledger.py."""

from datetime import date
from decimal import Decimal

import pytest

import db_client as d
from modules.finance import control_check as cc, receivables_payables_v1 as rp
from modules.financial_statements import gl_ledger as gl
from modules.transactions import integrity_models, settlement_models  # noqa: F401  (tabelnya ikut dibuat fixture skema)
from test_gl_ledger import Klien, U, butuh_pg, skema, ubah  # noqa: F401

PER = date(2026, 6, 30)


def _dok(i="1", total=100, **kw):
    dasar = dict(id=i, no=f"INV-{i}", ref_no=None, pihak="PT A", npwp=None, tanggal=date(2026, 5, 1), jatuh_tempo=date(2026, 5, 31),
                 tempo_perkiraan=False, total=Decimal(total), akun_kode="1201", akun_nama="Piutang", keterangan=None)
    return rp.Dok(**{**dasar, **kw})


def _j(net, **kw):
    return {"net": Decimal(net), "date": date(2026, 5, 1), "document_no": "X", "party": None, "description": None, **kw}


def _pasang(docs, jurnal, asal=None, sisi="ar"):
    baris = cc.pasangkan(docs, PER, sisi, jurnal, asal or {}, "Opening Balance")
    besar = sum((j["net"] for j in jurnal.values()), Decimal(0)) * (1 if sisi == "ar" else -1)
    assert round(sum(b["difference"] for b in baris), 2) == float(besar - sum((x.sisa(PER) for x in docs), Decimal(0)))
    return [(b["source_kind"], b["reason"], b["difference"]) for b in baris]


def test_cocok_dan_sebab_selisih():
    lunas = _dok()
    lunas.pelunasan.append(rp.Pelunasan(date(2026, 5, 9), Decimal(40), "t1", "RCV-1", "posted", None))
    normal = {("sales", "1"): _j(100), ("cash_bank", "t1"): _j(-40)}
    assert _pasang([lunas], normal) == []
    assert _pasang([lunas], {**normal, ("journal_entry", "j"): _j(500)}, {"j": ("Manual", None)}) == [("journal_entry", "direct_journal", 500.0)]
    assert _pasang([lunas], {**normal, ("journal_entry", "j"): _j(7)}, {"j": ("Revaluation", None)}) == [("journal_entry", "fx_revaluation", 7.0)]
    assert _pasang([lunas], {**normal, ("cash_bank", "t9"): _j(-25)}) == [("cash_bank", "not_linked", -25.0)]
    assert _pasang([_dok(lain=Decimal(100))], {("sales", "1"): _j(100)}) == [("sales", "settled_without_cash", 100.0)]
    assert _pasang([_dok(tanggal=date(2026, 7, 2))], {("sales", "1"): _j(100)}) == [("sales", "date_differs", 100.0)]


def test_saldo_awal_settlement_reversal_dan_lebih_bayar():
    awal = [_dok("a", 60, is_opening_balance=True), _dok("b", 40, is_opening_balance=True)]
    asal = {"ob": ("Opening Balance", "x"), "st": ("Settlement", "e1")}
    assert _pasang(awal, {("journal_entry", "ob"): _j(100)}, asal) == []
    assert _pasang(awal, {("journal_entry", "ob"): _j(130)}, asal) == [("opening", "opening_balance", 30.0)]
    kredit = _dok(adjustments=[(date(2026, 5, 3), Decimal(-30), "e1", "credit_note")])
    assert _pasang([kredit], {("sales", "1"): _j(100), ("journal_entry", "st"): _j(-30)}, asal) == []
    balik = _dok()
    balik.pelunasan.append(rp.Pelunasan(date(2026, 5, 9), Decimal(40), "t1", "R", "reversed", date(2026, 5, 20)))
    assert _pasang([balik], {("sales", "1"): _j(100), ("cash_bank", "t1"): _j(0)}) == []
    lebih = _dok()
    lebih.pelunasan.append(rp.Pelunasan(date(2026, 5, 9), Decimal(120), "t1", "R", "posted", None))
    assert _pasang([lebih], {("sales", "1"): _j(100), ("cash_bank", "t1"): _j(-120)}) == [("overpaid", "overpaid", -20.0)]


def test_ap_memakai_sisi_kredit():
    assert _pasang([_dok()], {("purchase", "1"): _j(-100)}, sisi="ap") == []
    assert _pasang([_dok()], {("purchase", "1"): _j(-100), ("journal_entry", "j"): _j(-5)}, {"j": ("Manual", None)}, "ap") == [("journal_entry", "direct_journal", 5.0)]


def _cek(k, sisi, rinci=True):
    s = d.SessionLocal()
    try:
        return cc.periksa(s, k.id, sisi.kode, rp._muat_dokumen(s, k.id, sisi), PER, rinci)
    finally:
        s.close()


@butuh_pg
@pytest.mark.parametrize("mode", ["shadow", "active"])
def test_db_buku_permanen_sama_dengan_modul(skema, mode, monkeypatch):
    k = Klien()
    if mode == "active":
        gl.ubah_mode(k.id, "active", U)
    k.sales(Decimal(100)); k.purchase(Decimal(60))
    assert _cek(k, rp.AR)["matched"] and _cek(k, rp.AP)["matched"]
    k.je(nilai=Decimal(1000), debit="1201"); k.kas(Decimal(50))
    i = k.je(nilai=Decimal(33), debit="1201"); ubah(d.JournalEntryDraft, i, status="draft")  # dibatalkan: tidak boleh terhitung
    h = _cek(k, rp.AR)
    assert (h["difference"], h["items_total"], h["matched"]) == (950.0, 950.0, False)
    assert {b["reason"] for b in h["items"]} == {"direct_journal", "not_linked"}
    assert _cek(k, rp.AP)["matched"]
    monkeypatch.setattr(cc, "_dari_buku_permanen", lambda *a: None)
    lama = _cek(k, rp.AR)
    kunci = lambda x: [(b["source_kind"], b["source_id"], b["difference"], b["document_no"]) for b in x["items"]]  # noqa: E731
    assert kunci(lama) == kunci(h)


@butuh_pg
def test_db_jurnal_langsung_ketahuan_tanpa_invoice(skema):
    k = Klien()
    k.je(nilai=Decimal(2064), debit="1201")
    h = _cek(k, rp.AR, rinci=False)
    assert h["difference"] == 2064.0 and "items" not in h


@butuh_pg
def test_db_skrip_aktivasi(skema, monkeypatch, capsys):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("aktivasi", Path(__file__).parent.parent / "migrations" / "activate_ledger.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    bersih, timpang = Klien(), Klien()
    bersih.je(); timpang.je(kredit_nilai=Decimal(1))
    monkeypatch.setattr(gl, "daftar_klien", lambda: [(bersih.id, "Bersih"), (timpang.id, "Timpang")])
    mode = lambda: (gl.ringkasan(bersih.id)["mode"], gl.ringkasan(timpang.id)["mode"])  # noqa: E731
    monkeypatch.setattr("sys.argv", ["x"]); assert m.main() == 0 and mode() == ("shadow", "shadow")
    monkeypatch.setattr("sys.argv", ["x", "--yes"]); assert m.main() == 0 and mode() == ("active", "shadow")
    assert "1 dilewati" in capsys.readouterr().out
