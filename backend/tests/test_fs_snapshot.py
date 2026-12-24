"""Test mapping berversi & laporan beku (fs_snapshot.py, migration 84). Bagian PostgreSQL: lihat petunjuk di test_gl_ledger.py."""

import copy
from datetime import date

import pytest

import db_client as d
from modules.financial_statements import fs_snapshot as snap, fs_store, gl_ledger as gl, mapped
from modules.management import year_end_closing_v1 as yec
from test_gl_ledger import Klien, U, butuh_pg, skema, sql  # noqa: F401

FY25, FY26 = date(2025, 12, 31), date(2026, 12, 31)


def _info(kode, seksi, **lain):
    return {"coa_id": None, "code": kode, "name": kode, "classification": None, "standard_account_code": None, "in_coa": True, "is_active": True, "jenis": mapped.jenis_seksi(seksi),
            "section": seksi, "line": seksi, "equity_component": None, "cash_flow_category": None, "cash_flow_line": None, "cash_flow_direct": None, "note_key": None, "mapping_source": "none", "warnings": [], **lain}


def _buku():
    peta = {"6": _info("6", "operating_expenses"), "1": _info("1", "current_assets", cash_flow_category="CASH"), "7": _info("7", "operating_expenses")}
    baris = [{"tanggal": t, "account_code": a, "debit": x, "kredit": y, "jurnal_id": str(t), "nomor": "1"} for t in (date(2025, 6, 1), date(2026, 6, 1))
             for a, x, y in (("6", 10, 0), ("7", 5, 0), ("1", 0, 15))]
    b = mapped.Buku(baris, peta)
    beku = copy.deepcopy(peta)
    beku["6"]["section"] = "cost_of_sales"
    del beku["7"]  # akun dibuat setelah tutup buku
    b.peta_beku = [(FY25, {"fiscal_year": 2025}, beku)]
    return b


def test_mapping_dipilih_dari_akhir_periode():
    b = _buku()
    assert b.untuk(date(2025, 3, 31)).peta["6"]["section"] == "cost_of_sales" == b.untuk(FY25).peta["6"]["section"]
    assert b.untuk(date(2024, 12, 31)).versi_mapping == {"fiscal_year": 2025}  # tahun sebelum tahun tertutup ikut terkunci
    assert b.untuk(date(2026, 1, 1)) is b and b.versi_mapping is None
    assert b.untuk(FY25).peta["7"]["section"] == "operating_expenses" and b.peta["6"]["section"] == "operating_expenses"
    assert b.untuk(FY25) is b.untuk(date(2025, 1, 1)) and b.untuk(FY25).baris is b.baris
    lama, baru = mapped.susun_laba_rugi(b.untuk(FY25), date(2025, 1, 1), FY25), mapped.susun_laba_rugi(b, date(2026, 1, 1), FY26, (date(2025, 1, 1), FY25))
    seksi = lambda r, k: next(x for x in r["rows"] if x["key"] == k)  # noqa: E731
    assert seksi(lama, "cost_of_sales")["total"] == 10 and seksi(baru, "cost_of_sales")["compare_total"] == 0  # pembanding ikut mapping periode utama
    assert lama["summary"]["net_profit"]["amount"] == baru["summary"]["net_profit"]["compare_amount"] == -15
    assert snap.info_versi(b, FY25, "profit_loss")["regrouped_years"] == [2025] and snap.info_versi(b, FY25, "balance_sheet")["regrouped_years"] == [] and snap.info_versi(b, date(2026, 1, 1))["regrouped_years"] == []


def test_baris_langsung_otomatis_dibekukan():
    b = mapped.Buku([], {"6": {**_info("6", "operating_expenses"), "name": "Beban bunga"}, "9": _info("9", "non_current_assets", cash_flow_category="INVESTING")})
    p = snap.peta_efektif(b)
    assert p["6"]["cash_flow_direct"] == "paid_interest" and p["9"]["cash_flow_direct"] is None
    assert snap.akun_beda(p, b.peta) == []  # tertulis vs otomatis, hasilnya sama


def _coa(k, no):
    s = d.SessionLocal()
    try:
        return str(s.query(d.ManagementClientCoa.id).filter_by(client_id=k.id, acc_no=no).scalar())
    finally:
        s.close()


def _tutup(k, fy=2025):
    s = d.SessionLocal()
    if not s.query(d.ManagementClientCoa).filter_by(client_id=k.id, acc_no="3201").count():
        s.add(d.ManagementClientCoa(client_id=k.id, acc_no="3201", account_name="Laba Ditahan", account_classification="EQUITY", account_head="EQUITY", standard_account_code="std_equity_retained_earnings"))
        s.commit()
    s.close()
    r = yec.tutup_buku(yec.CloseRequest(client_id=k.id, fiscal_year=fy), U)
    assert r.status_code == 200, r.body
    return r


def _isi(k):
    fs_store.simpan_mapping(k.id, _coa(k, "1102"), {"cash_flow_category": "CASH"}, U)
    k.je(date(2025, 3, 1), 1000)
    k.sales(tgl=date(2025, 5, 1))
    k.je(date(2025, 6, 1), 40, debit="6101", kredit="1102")
    k.je(date(2026, 1, 5), 25, debit="6101", kredit="1102")


@butuh_pg
@pytest.mark.parametrize("mode", ["shadow", "active"])
def test_ubah_mapping_tidak_mengubah_laporan_tahun_tertutup(skema, mode):
    k = Klien()
    _isi(k)
    if mode == "active":
        gl.ubah_mode(k.id, "active", U)
    _tutup(k)
    awal = fs_store.buat_buku(k.id)
    assert awal.untuk(FY25).versi_mapping["fiscal_year"] == 2025 and awal.versi_mapping is None
    terbit = snap.susun_laporan(awal.untuk(FY25), date(2025, 3, 1), FY25)
    fs_store.simpan_mapping(k.id, _coa(k, "6101"), {"fs_section": "cost_of_sales", "fs_line": "Biaya langsung", "cash_flow_direct": "paid_suppliers"}, U)
    s = d.SessionLocal(); s.query(d.ManagementClientCoa).filter_by(client_id=k.id, acc_no="1301").update({"account_sub": "LAIN"}); s.commit(); s.close()
    kini = fs_store.buat_buku(k.id)
    assert snap.susun_laporan(kini.untuk(FY25), date(2025, 3, 1), FY25) == terbit
    lr = mapped.susun_laba_rugi(kini.untuk(FY26), date(2026, 1, 1), FY26, (date(2025, 1, 1), FY25))
    hpp = next(r for r in lr["rows"] if r["key"] == "cost_of_sales")
    assert (hpp["total"], hpp["compare_total"]) == (25, 40)
    t = snap.daftar_tahun(k.id, kini)
    assert [(x["fiscal_year"], x["status"], x["matches"], x["remapped_accounts"], x["source"]) for x in t] == [(2025, "active", True, 1, "closing")]
    assert t[0]["totals"]["net_profit"] == 60
    det = snap.detail_tahun(k.id, t[0]["id"], kini)
    a = next(x for x in det["accounts"] if x["code"] == "6101")
    assert (a["published"], a["current"], a["mapping"]["section"], a["current_mapping"]["section"]) == (40, 40, "operating_expenses", "cost_of_sales")
    assert det["statements"]["balance_sheet"]["check"]["balanced"] and det["statements"]["cash_flow_direct"]["check"]["reconciled"]
    log = snap.riwayat_mapping(k.id)
    assert len(log) == 2 and log[0]["account_code"] == "6101" and log[0]["changes"]["fs_section"] == [None, "cost_of_sales"] and log[0]["created_by_name"] == "Uji"
    fs_store.simpan_mapping(k.id, _coa(k, "6101"), {"fs_section": "cost_of_sales", "fs_line": "Biaya langsung", "cash_flow_direct": "paid_suppliers"}, U)
    assert len(snap.riwayat_mapping(k.id)) == 2  # simpan tanpa perubahan tidak dicatat


@butuh_pg
def test_buka_kembali_lalu_tutup_lagi(skema):
    k = Klien()
    _isi(k)
    _tutup(k)
    assert yec.buka_kembali(yec.ReopenRequest(client_id=k.id, fiscal_year=2025, reason="koreksi beban"), U).status_code == 200
    b = fs_store.buat_buku(k.id)
    assert b.peta_beku == [] and b.untuk(FY25) is b
    k.je(date(2025, 7, 1), 10, debit="6101", kredit="1102")
    fs_store.simpan_mapping(k.id, _coa(k, "6101"), {"fs_section": "cost_of_sales"}, U)
    _tutup(k)
    t = snap.daftar_tahun(k.id, fs_store.buat_buku(k.id))
    assert [(x["status"], x["closing_revision"], x["totals"]["net_profit"]) for x in t] == [("active", 1, 50), ("superseded", 0, 60)]
    assert t[1]["superseded_reason"] == "koreksi beban" and "matches" not in t[1]
    lama = snap.detail_tahun(k.id, t[1]["id"], fs_store.buat_buku(k.id))
    assert next(a for a in lama["accounts"] if a["code"] == "6101")["current"] is None
    for q in ("DELETE FROM fs_closing_snapshots WHERE client_id = :c", "UPDATE fs_closing_snapshots SET totals = '{}' WHERE client_id = :c",
              "UPDATE fs_closing_snapshots SET status = 'active' WHERE client_id = :c AND status = 'superseded'"):
        with pytest.raises(Exception, match="permanent"):
            sql(q, c=k.id)


@butuh_pg
def test_gagal_membekukan_membatalkan_tutup_buku(skema, monkeypatch):
    k = Klien()
    _isi(k)
    monkeypatch.setattr(snap, "susun_laporan", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        _tutup(k)
    assert sql("SELECT count(*) FROM management_client_fiscal_closings WHERE client_id = :c", c=k.id) == 0
    assert sql("SELECT count(*) FROM gl_entries WHERE client_id = :c AND is_closing", c=k.id) == 0


@butuh_pg
def test_tahun_yang_sudah_tertutup_sebelum_migration(skema):
    k = Klien()
    _isi(k)
    s = d.SessionLocal()
    s.add(d.ManagementClientFiscalClosing(client_id=k.id, fiscal_year=2025, period_start=date(2025, 3, 1), period_end=FY25, status="closed", net_profit=59))
    s.commit(); s.close()
    hasil = [(fy, x) for nama, fy, x in snap.isi_tahun_lama() if not isinstance(x, Exception) and nama == d.get_management_client_by_id(k.id)["nama_client"]]
    assert hasil == [(2025, 1.0)]  # laba sekarang 60, saat ditutup tercatat 59 -> dilaporkan
    t = snap.daftar_tahun(k.id, fs_store.buat_buku(k.id))
    assert t[0]["source"] == "backfill" and t[0]["matches"]
    assert not [1 for nama, _, _ in snap.isi_tahun_lama() if nama == d.get_management_client_by_id(k.id)["nama_client"]]


@butuh_pg
def test_jurnal_tahun_tertutup_yang_berubah_ketahuan(skema):
    if sql("SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname LIKE 'trg_kunci_periode%')"):
        pytest.skip("kunci periode DB terpasang; perubahan ini memang ditolak")
    k = Klien()
    _isi(k)
    _tutup(k)
    k.je(date(2025, 8, 1), 5, debit="6101", kredit="1102")
    b = fs_store.buat_buku(k.id)
    t = snap.daftar_tahun(k.id, b)[0]
    assert t["matches"] is False and (t["totals"]["net_profit"], t["current_totals"]["net_profit"]) == (60, 55)
    a = next(x for x in snap.detail_tahun(k.id, t["id"], b)["accounts"] if x["code"] == "6101")
    assert (a["published"], a["current"], a["difference"]) == (40, 45, 5)
