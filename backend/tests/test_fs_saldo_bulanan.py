"""Test saldo bulanan (saldo_bulanan.py, migration 85): hasilnya WAJIB sama dengan mapped.Buku yang membaca semua jurnal.
Butuh PostgreSQL lokal, lihat petunjuk di test_gl_ledger.py."""

import random
from datetime import date, timedelta
from decimal import Decimal

import pytest

import db_client as d
from modules.financial_statements import fs_snapshot, fs_store, gl_ledger as gl, mapped, ringkasan_core, saldo_bulanan as sb
from test_gl_ledger import COA, Klien, U, bisa_edit, butuh_pg, skema, sql, ubah  # noqa: F401

CABANG = [None, None, "JKT", "Bandung"]
AWAL = date(2024, 9, 10)


def _acak_tanggal(r):
    t = AWAL + timedelta(days=r.randrange(0, 620))
    if r.random() < 0.3:  # tepi bulan paling rawan
        t = t.replace(day=1) - timedelta(days=r.randrange(0, 2))
    return max(t, AWAL)


def _acak_je(r, k, s):
    n = r.randrange(2, 6)
    nilai = [Decimal(r.randrange(1, 10_000_000)) / 100 for _ in range(n - 1)]
    h = d.JournalEntryDraft(je_number=f"JE-{r.random()}", entry_date=_acak_tanggal(r), period_label="x", status="posted", source_type="Manual", management_client_id=k.id,
                            total_debit=sum(nilai), total_credit=sum(nilai), description="uji")
    s.add(h); s.flush()
    kode = [c[0] for c in COA] + ["9999"]  # 9999 = tidak ada di COA
    for i, v in enumerate([*nilai, -sum(nilai)], 1):
        if r.random() < 0.2:
            v = -v
            nilai_lawan = -2 * v
            s.add(d.JournalEntryDraftLine(draft_id=h.id, line_no=100 + i, account_code=r.choice(kode), account_name="Lawan", debit=max(nilai_lawan, 0), credit=max(-nilai_lawan, 0)))
        s.add(d.JournalEntryDraftLine(draft_id=h.id, line_no=i, account_code=r.choice(kode), account_name="Akun", debit=max(v, 0), credit=max(-v, 0),
                                      branch=r.choice(CABANG), project=r.choice([None, "P1"]), description=f"b{i}"))
    return str(h.id)


def _isi_acak(r, k, n, ubah_posted):
    ids = []
    for _ in range(n):
        s = d.SessionLocal()
        ids.append(_acak_je(r, k, s))
        s.commit(); s.close()
        if ubah_posted and ids and r.random() < 0.35:
            i = r.choice(ids)
            aksi = r.random()
            if aksi < 0.5:
                ubah(d.JournalEntryDraft, i, entry_date=_acak_tanggal(r))
            elif aksi < 0.75:
                ubah(d.JournalEntryDraft, i, status="draft")
                if r.random() < 0.5:
                    ubah(d.JournalEntryDraft, i, status="posted")
            else:
                sql("UPDATE financial_transaction_journal_entry_draft_lines SET branch = 'JKT', account_code = '6101' WHERE draft_id = :i AND line_no = 1", i=i)
                gl.bereskan_antrean(k.id)
    return ids


def _penuh(k):
    b = mapped.Buku(d.ambil_baris_jurnal_posted_transaksi(management_client_id=k.id, ringkas=True), fs_store.peta_akun_klien(k.id))
    b.peta_beku = fs_snapshot.peta_beku(k.id)
    return b


def _sama(x, y, jalur=""):
    """Persis sama; angka boleh beda 1 sen (kumulatif float di Buku vs Decimal). Return jalur yang beda, atau None."""
    if isinstance(x, float) or isinstance(y, float):
        return None if x is not None and y is not None and abs(x - y) < 0.011 else f"{jalur}: {x} != {y}"
    if isinstance(x, dict) and isinstance(y, dict):
        if x.keys() != y.keys():
            return f"{jalur}: {sorted(map(str, x.keys() ^ y.keys()))}"
        return next((b for k in x if (b := _sama(x[k], y[k], f"{jalur}.{k}"))), None)
    if isinstance(x, (list, tuple)) and isinstance(y, (list, tuple)):
        if x and isinstance(x[0], dict) and "akun_lawan" in x[0]:  # rincian harian: urutannya tidak ditentukan
            x, y = (sorted(z, key=lambda d_: (d_["tanggal"], d_["akun_lawan"], d_["arah"], str(d_["keterangan"]), d_["nominal"])) for z in (x, y))
        if len(x) != len(y):
            return f"{jalur}: {len(x)} != {len(y)} baris"
        return next((b for i, (p, q) in enumerate(zip(x, y)) if (b := _sama(p, q, f"{jalur}[{i}]"))), None)
    return None if x == y else f"{jalur}: {x} != {y}"


def _semua_laporan(b, r):
    a, z = sorted((_acak_tanggal(r), _acak_tanggal(r)))
    p, q = sorted((_acak_tanggal(r), _acak_tanggal(r)))
    seg = r.choice([None, ("branch", "jkt"), ("branch", "Bandung"), ("project", "P1"), ("branch", "tidak ada"), ("business_unit", "x")])
    b = b.untuk(z)
    return {
        "bs": mapped.susun_neraca(b, z, p), "pl": mapped.susun_laba_rugi(b, a, z, (p, q), seg, True), "sce": mapped.susun_perubahan_ekuitas(b, a, z),
        "cf": mapped.susun_arus_kas(b, a, z), "cfd": mapped.susun_arus_kas_langsung(b, a, z), "seg": b.segmen_tersedia(),
        "cakupan": [mapped.cakupan_segmen(b, a, z, t) for t in ("branch", "project", "cost_center", "business_unit")], "awal": b.awal_pembukuan, "ada": b.ada_data,
        "bulanan": ringkasan_core.susun_laporan_bulanan(b, z.year, z), "kpi": ringkasan_core.susun_kpi(b, z.year, r.choice([None, "JKT"]), z),
        "timpang": b.jurnal_tidak_seimbang(z), "notes": fs_store.susun_notes(b.client_id, b, a, z) if isinstance(b, sb.BukuBulanan) else None,
    }


@butuh_pg
@pytest.mark.parametrize("benih", range(6))
def test_semua_laporan_sama_dengan_membaca_semua_jurnal(skema, benih):
    r = random.Random(benih)
    k = Klien()
    s = d.SessionLocal(); bank = str(s.query(d.ManagementClientCoa.id).filter_by(client_id=k.id, acc_no="1102").scalar()); s.close()
    fs_store.simpan_mapping(k.id, bank, {"cash_flow_category": "CASH"}, U)
    k.semua_modul()
    bebas = not sql("SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_tx_v5_guard')")
    _isi_acak(r, k, 45, bebas)
    gl.ubah_mode(k.id, "active", U)
    b = fs_store.buat_buku(k.id)
    assert isinstance(b, sb.BukuBulanan)
    penuh = _penuh(k)
    # Utang dividen dan jurnal saldo awal ikut diuji: keduanya membaca jurnal, bukan hanya saldo.
    pembuka = {}
    for kode, daftar in penuh.baris.items():
        for x in daftar:
            if x["jurnal_id"].startswith("je:"):
                isi = pembuka.setdefault((x["tanggal"], x["jurnal_id"]), {})
                isi[kode] = isi.get(kode, 0.0) + x["debit"] - x["kredit"]
    pembuka = [(t, j, isi) for (t, j), isi in sorted(pembuka.items())[:3]]
    for buku in (b, penuh):
        buku.peta["2101"].update(name="Dividend Payable", cash_flow_category="FINANCING", cash_flow_line="x")
        buku.peta["3101"].update(equity_component="retained_earnings", cash_flow_category="NON_CASH", cash_flow_line="y")
        buku.saldo_pembuka = pembuka
    for i in range(25):
        x, y = _semua_laporan(b, random.Random(i)), _semua_laporan(penuh, random.Random(i))
        x.pop("notes"); y.pop("notes")
        for bagian in x:
            assert _sama(x[bagian], y[bagian], f"{i}.{bagian}") is None
    assert k.cocok()["different_months"] == 0
    # Halaman Chart of Accounts.
    for t in (None, date(2025, 3, 31), date(2025, 7, 14), date(2020, 1, 1)):
        harap = {}
        for x in d.ambil_baris_jurnal_posted_transaksi(management_client_id=k.id, sampai_tanggal=t, ringkas=True):
            h = harap.setdefault(x["account_code"], [0.0, 0.0]); h[0] += x["debit"]; h[1] += x["kredit"]
        assert _sama({a: [p, q] for a, p, q in sb.total_per_akun(k.id, t)}, harap) is None


@butuh_pg
def test_potret_tetap_walau_ada_posting_dan_pembatalan_sesudahnya(skema, bisa_edit):
    """Objek yang sudah dibuat menjawab dari keadaan saat dibuat, termasuk bagian yang baru diambil belakangan."""
    r = random.Random(99)
    k = Klien()
    k.semua_modul()
    ids = _isi_acak(r, k, 20, True)
    gl.ubah_mode(k.id, "active", U)
    b, penuh = fs_store.buat_buku(k.id), _penuh(k)
    for i in ids[:8]:
        ubah(d.JournalEntryDraft, i, status="draft")
    _isi_acak(r, k, 5, False)
    for i in range(10):
        x, y = _semua_laporan(b, random.Random(i)), _semua_laporan(penuh, random.Random(i))
        x.pop("notes"); y.pop("notes")
        for bagian in x:
            assert _sama(x[bagian], y[bagian], f"{i}.{bagian}") is None
    kini, penuh = fs_store.buat_buku(k.id), _penuh(k)
    assert _sama(mapped.susun_neraca(kini, date(2026, 5, 31)), mapped.susun_neraca(penuh, date(2026, 5, 31))) is None


@butuh_pg
def test_kapan_saldo_bulanan_dipakai(skema):
    k = Klien()
    k.semua_modul()
    assert type(fs_store.buat_buku(k.id)) is mapped.Buku and sb.total_per_akun(k.id, None) is None  # shadow
    gl.ubah_mode(k.id, "active", U)
    assert isinstance(fs_store.buat_buku(k.id), sb.BukuBulanan)
    kosong = Klien()
    gl.ubah_mode(kosong.id, "active", U)
    b = fs_store.buat_buku(kosong.id)
    assert isinstance(b, sb.BukuBulanan) and not b.ada_data and b.awal_pembukuan is None
    assert mapped.susun_neraca(b, date(2026, 1, 31))["check"]["balanced"]


@butuh_pg
def test_saldo_rusak_ketahuan_menahan_aktivasi_lalu_diperbaiki_sync(skema):
    k = Klien()
    k.semua_modul()
    sql("UPDATE gl_monthly_balances SET debit = debit + 1 WHERE client_id = :c AND account_code = '6101'", c=k.id)
    c = k.cocok()
    assert not c["matched"] and c["different_months"] >= 1 and c["different_documents"] == 0
    with pytest.raises(gl.JurnalDitolak, match="monthly balances differ"):
        gl.ubah_mode(k.id, "active", U)
    gl.sinkronkan(k.id)
    assert k.cocok()["matched"]
    gl.ubah_mode(k.id, "active", U)


@butuh_pg
def test_mapping_beku_berlaku_di_saldo_bulanan(skema):
    from test_fs_snapshot import _coa, _isi, _tutup
    k = Klien()
    _isi(k)
    gl.ubah_mode(k.id, "active", U)
    _tutup(k)
    fs_store.simpan_mapping(k.id, _coa(k, "6101"), {"fs_section": "cost_of_sales"}, U)
    b = fs_store.buat_buku(k.id)
    assert isinstance(b.untuk(date(2025, 12, 31)), sb.BukuBulanan)
    assert b.untuk(date(2025, 12, 31)).peta["6101"]["section"] == "operating_expenses" and b.peta["6101"]["section"] == "cost_of_sales"
    assert fs_snapshot.daftar_tahun(k.id, b)[0]["matches"]


@butuh_pg
def test_jurnal_timpang_bulanan(skema):
    k = Klien()
    k.je(kredit_nilai=900)
    b = mapped.Buku(d.ambil_baris_jurnal_posted_transaksi(management_client_id=k.id), fs_store.peta_akun_klien(k.id))
    sql("UPDATE gl_ledger_state SET mode = 'active' WHERE client_id = :c", c=k.id)  # dipaksa; ubah_mode akan menolaknya
    c = fs_store.buat_buku(k.id)
    t = date(2026, 12, 31)
    assert isinstance(c, sb.BukuBulanan) and c.jurnal_tidak_seimbang(t) == b.jurnal_tidak_seimbang(t) and len(c.jurnal_tidak_seimbang(t)) == 1
