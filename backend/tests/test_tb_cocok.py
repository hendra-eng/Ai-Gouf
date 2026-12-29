"""Trial Balance sebagai sumber laporan keuangan: tb_sumber.py, tb_cocok.py, dan kolom ringkas trial_balance_core.py.
Bagian pertama tanpa DB; sisanya butuh PostgreSQL lokal, lihat petunjuk di test_gl_ledger.py."""

import random
from datetime import date

import pytest

import db_client as d
from modules.financial_statements import fs_store, gl_ledger as gl, mapped, tb_cocok, tb_sumber, trial_balance_core as tbc
from test_fs_saldo_bulanan import _acak_tanggal, _isi_acak, _sama
from test_gl_ledger import Klien, U, butuh_pg, skema, sql  # noqa: F401

COA = [
    {"id": n, "acc_no": n, "account_name": nama, "account_classification": k, "account_head": h, "normal_balance": s}
    for n, nama, k, h, s in (("1101", "Kas", "ASSET", "CURRENT ASSET", "DEBIT"), ("3101", "Modal", "EQUITY", "EQUITY", "CREDIT"),
                             ("4101", "Jual", "REVENUE", "OPERATING REVENUE", "CREDIT"), ("6101", "Beban", "EXPENSE", "OPERATING EXPENSE", "DEBIT"))
]


def b(tgl, kode, debit=0, kredit=0, **lain):
    return {"sumber": "journal_entry", "jurnal_id": f"{tgl}", "tanggal": tgl, "account_code": kode, "debit": debit, "kredit": kredit, "status": "posted", **lain}


BARIS = [b(date(2025, 12, 1), "1101", 100), b(date(2025, 12, 1), "3101", 0, 100),
         b(date(2026, 1, 20), "1101", 50), b(date(2026, 1, 20), "4101", 0, 50),
         b(date(2026, 3, 10), "6101", 30, is_adjustment=True), b(date(2026, 3, 10), "1101", 0, 30, is_adjustment=True),
         b(date(2026, 3, 25), "1101", 7), b(date(2026, 3, 25), "4101", 0, 7)]


def _tb(mulai, sampai, baris=BARIS):
    return tbc.susun_trial_balance(baris, COA, sampai.year, sampai.month, mulai=mulai, sampai=sampai, penyesuaian=tb_sumber.penyesuaian_dari_baris(baris, mulai, sampai))


def _akun(tb):
    return {a["account_code"]: a["range"] for g in tb["groups"] for a in g["accounts"]}


def test_kolom_ringkas_berhenti_di_tengah_bulan():
    tb = _tb(date(2026, 2, 1), date(2026, 3, 15))
    a = _akun(tb)
    assert (a["1101"]["opening"], a["1101"]["debit"], a["1101"]["kredit"], a["1101"]["ending"]) == (150, 0, 30, 120)
    assert a["4101"]["opening"] == 50 and a["4101"]["ending"] == 50  # laba rugi sejak 1 Januari
    assert tb["range"]["debit"] == tb["range"]["kredit"] == 30 and tb["range"]["difference"] == 0
    assert tb["periode"]["end_date"] == "2026-03-15"


def test_penyesuaian_dipisah():
    r = _tb(date(2026, 1, 1), date(2026, 3, 31))
    a = _akun(r)
    assert (a["6101"]["before_adjustment"], a["6101"]["adj_debit"], a["6101"]["ending"]) == (0, 30, 30)
    assert (a["1101"]["before_adjustment"], a["1101"]["adj_kredit"], a["1101"]["ending"]) == (157, 30, 127)
    assert r["range"]["profit_before_adjustment"] - r["range"]["profit_ending"] == 30


def test_penyesuaian_per_bulan_untuk_kolom_worksheet():
    sampai = date(2026, 3, 31)
    lain = BARIS + [b(date(2026, 2, 5), "6101", 4, is_adjustment=True), b(date(2026, 2, 5), "1101", 0, 4, is_adjustment=True),
                    b(date(2025, 12, 5), "6101", 9, is_adjustment=True), b(date(2025, 12, 5), "1101", 0, 9, is_adjustment=True)]
    per_bulan = tb_sumber.penyesuaian_per_bulan(lain, sampai)
    assert per_bulan == {"6101": {2: (4, 0), 3: (30, 0)}, "1101": {2: (0, 4), 3: (0, 30)}}  # tahun lalu tidak ikut
    r = tbc.susun_trial_balance(lain, COA, 2026, 3, penyesuaian_bulanan=per_bulan)
    kas = next(a for a in r["groups"][0]["accounts"] if a["account_code"] == "1101")["months"]
    assert [(m["debit"], m["kredit"], m["adj_debit"], m["adj_kredit"]) for m in kas] == [(50, 0, 0, 0), (0, 4, 0, 4), (7, 30, 0, 30)]
    assert r["groups"][0]["total"]["months"][2]["adj_kredit"] == 30
    # berhenti di tengah bulan: penyesuaian sesudah tanggal akhir tidak ikut
    assert tb_sumber.penyesuaian_per_bulan(lain, date(2026, 3, 9)) == {"6101": {2: (4, 0)}, "1101": {2: (0, 4)}}


def test_tanpa_parameter_baru_hasil_bulanan_tetap():
    r = tbc.susun_trial_balance(BARIS, COA, 2026, 3)
    kas = next(a for a in r["groups"][0]["accounts"] if a["account_code"] == "1101")
    assert [m["balance"] for m in kas["months"]] == [150, 150, 127] and kas["opening_balance"] == 100


def _buku(baris=BARIS):
    peta = mapped.susun_peta_akun(COA, {"1101": {"cash_flow_category": "CASH"}}, [])
    return mapped.Buku([x for x in baris if x["sumber"] != "year_end_closing"], peta)


def test_laporan_cocok_dan_selisih_ketahuan():
    dari, sampai = date(2026, 1, 1), date(2026, 3, 31)
    hasil = tb_cocok.cocokkan(BARIS, _buku(), dari, sampai)
    assert [h["key"] for h in hasil if h["matched"]] == ["balance_sheet", "profit_loss", "cash_flow", "changes_in_equity"]
    # Laporan kehilangan jurnal 25 Maret -> semua laporan berselisih 7.
    rusak = tb_cocok.cocokkan(BARIS, _buku(BARIS[:-2]), dari, sampai)
    assert all(not h["matched"] and h["difference"] == -7 for h in rusak)


def test_jurnal_tutup_buku_tidak_membuat_selisih():
    tutup = [b(date(2025, 6, 1), "1101", 40), b(date(2025, 6, 1), "4101", 0, 40),
             b(date(2025, 12, 31), "4101", 40, sumber="year_end_closing"), b(date(2025, 12, 31), "3101", 0, 40, sumber="year_end_closing")]
    for dari, sampai in ((date(2026, 1, 1), date(2026, 3, 31)), (date(2025, 1, 1), date(2025, 12, 31)), (date(2025, 6, 1), date(2026, 2, 10))):
        assert all(h["matched"] for h in tb_cocok.cocokkan(BARIS + tutup, _buku(BARIS + tutup), dari, sampai))


def test_tanpa_akun_kas_arus_kas_tidak_disebut_cocok():
    buku = mapped.Buku(BARIS, mapped.susun_peta_akun(COA, {}, []))
    h = {x["key"]: x for x in tb_cocok.cocokkan(BARIS, buku, date(2026, 1, 1), date(2026, 3, 31))}
    assert not h["cash_flow"]["matched"] and h["cash_flow"]["needs_mapping"] and h["balance_sheet"]["matched"]


def _isi_klien(benih):
    r = random.Random(benih)
    k = Klien()
    s = d.SessionLocal(); bank = str(s.query(d.ManagementClientCoa.id).filter_by(client_id=k.id, acc_no="1102").scalar()); s.close()
    fs_store.simpan_mapping(k.id, bank, {"cash_flow_category": "CASH"}, U)
    k.semua_modul()
    _isi_acak(r, k, 40, not sql("SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_tx_v5_guard')"))
    s = d.SessionLocal()  # sebagian ditandai penyesuaian
    for i, h in enumerate(s.query(d.JournalEntryDraft).filter_by(management_client_id=k.id, status="posted").limit(8)):
        h.is_adjustment = i % 2 == 0
    s.commit(); s.close()
    return k


@butuh_pg
@pytest.mark.parametrize("benih", range(4))
def test_tabel_saldo_sama_dengan_membaca_semua_jurnal(skema, benih):
    k = _isi_klien(benih)
    coa = d.list_management_client_coa(k.id)
    dikenal = {c["acc_no"] for c in coa}
    lama = tb_sumber.baca(k.id, None, date(2026, 12, 31), dikenal)
    assert lama["sumber"] == "modules"
    gl.ubah_mode(k.id, "active", U)
    semua = d.ambil_baris_jurnal_posted_transaksi(management_client_id=k.id, termasuk_penutup=True, ringkas=True)
    r = random.Random(benih)
    for _ in range(25):
        dari, sampai = sorted((_acak_tanggal(r), _acak_tanggal(r)))
        dari = max(dari, date(sampai.year, 1, 1))
        t = tb_sumber.baca(k.id, dari, sampai, dikenal)
        assert t["sumber"] == "ledger"
        arg = dict(mulai=dari, sampai=sampai)
        baru = tbc.susun_trial_balance(t["baris"], coa, sampai.year, sampai.month, penyesuaian=t["penyesuaian"], penyesuaian_bulanan=t["penyesuaian_bulanan"], jumlah_jurnal=t["jurnal"], **arg)
        harap = tbc.susun_trial_balance(semua, coa, sampai.year, sampai.month, penyesuaian=tb_sumber.penyesuaian_dari_baris(semua, dari, sampai), penyesuaian_bulanan=tb_sumber.penyesuaian_per_bulan(semua, sampai), **arg)
        for x in (baru, harap):  # baris gabungan: rincian status hanya jumlahnya yang dibandingkan
            x["status_summary"] = [(z["status"], z["journals"], z["lines"], round(z["debit"], 2)) for z in x["status_summary"]]
        assert _sama(baru, harap) is None
        cek = tb_cocok.periksa(k.id, dari, sampai, True)
        assert cek["matched"] and cek["ledger"]["matched"], cek
    assert tb_sumber.periode_terisi(k.id).keys() == {x["tanggal"].year for x in semua}


@butuh_pg
def test_tabel_rusak_ketahuan(skema):
    k = _isi_klien(9)
    gl.ubah_mode(k.id, "active", U)
    sql("UPDATE gl_monthly_balances SET debit = debit + 5 WHERE client_id = :c AND account_code = '6101'", c=k.id)
    cek = tb_cocok.periksa(k.id, date(2026, 1, 1), date(2026, 12, 31), True)
    assert cek["ledger"]["matched"] is False and cek["ledger"]["different"] >= 1


@butuh_pg
def test_daftar_yang_perlu_dibereskan(skema):
    k = Klien()
    k.je(nilai=100, debit="3101", kredit="1102")          # kas menjadi minus
    k.je(nilai=5, debit="9999", kredit="3101")            # akun di luar COA
    k.je(status="draft"); k.je(status="void"); k.je(status="draft", tgl=date(2027, 1, 1))
    s = d.SessionLocal(); bank = str(s.query(d.ManagementClientCoa.id).filter_by(client_id=k.id, acc_no="1102").scalar()); s.close()
    fs_store.simpan_mapping(k.id, bank, {"cash_flow_category": "CASH"}, U)
    gl.ubah_mode(k.id, "active", U)
    i = tb_cocok.periksa(k.id, date(2026, 1, 1), date(2026, 12, 31), True)["issues"]
    assert [(x["module"], x["count"]) for x in i["unposted"]] == [("journal-entry", 1)]
    assert [x["code"] for x in i["not_in_coa"]] == ["9999"] and [x["code"] for x in i["negative_cash"]] == ["1102"] and i["unbalanced_journals"] == []


def test_saldo_di_sisi_berlawanan():
    coa = COA + [{"id": n, "acc_no": n, "account_name": nama, "account_classification": k, "normal_balance": s} for n, nama, k, s in (
        ("2101", "Utang Biaya", "LIABILITY", "CREDIT"), ("1502", "Akumulasi Penyusutan", "ASSET", "DEBIT"), ("3201", "Rugi Ditahan", "EQUITY", "CREDIT"), ("1201", "Piutang", "ASSET", "DEBIT"))]
    t = date(2026, 1, 5)
    baris = [b(t, "2101", 100), b(t, "1502", 0, 40), b(t, "3201", 30), b(t, "1201", 0, 0.4), b(t, "1101", 0, 89.6)]
    r = tbc.susun_trial_balance(baris, coa, 2026, 1, tujuan={"1101": {"is_cash": True}})
    assert [a["account_code"] for g in r["groups"] for a in g["accounts"] if a["unusual"]] == ["2101"]
