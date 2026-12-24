"""Test buku besar permanen (gl_entries, gl_ledger.py, migration 82).

Bagian pertama tanpa DB. Sisanya butuh PostgreSQL LOKAL khusus test dan otomatis dilewati kalau tidak ada:
    createdb gltest
    DATABASE_URL=postgresql://postgres@localhost:5432/gltest JWT_SECRET_KEY=x python -m pytest tests/test_gl_ledger.py
Nama database WAJIB diawali "gltest" dan host lokal, supaya tidak pernah berjalan di database asli.
"""

import threading
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import text

import db_client as d
from modules.financial_statements import gl_ledger as gl, mapped

E = {"source_kind": "sales", "source_id": "1", "journal_key": "sales:1", "line_key": "a", "entry_date": date(2026, 1, 1), "account_code": "1", "document_no": "INV-1",
     "debit": Decimal("10.00"), "credit": Decimal("0.00"), "cost_center": None, "branch": None, "project": None, "department": None,
     "is_adjustment": False, "is_closing": False}


def test_dokumen_dari_kunci():
    assert gl.dokumen_dari_kunci("je:abc") == ("journal_entry", "abc")
    assert gl.dokumen_dari_kunci("cash_bank_rv:abc") == ("cash_bank", "abc")
    assert gl.dokumen_dari_kunci("fixed_asset_rv:x") == ("fixed_asset", "x")


def test_sama_mengabaikan_teks_tetapi_tidak_angka():
    a = gl.kelompok_dokumen([E])[("sales", "1")]
    assert gl.sama(a, {k: {**v, "description": "lain", "party": "x"} for k, v in a.items()})
    for ubah in ({"debit": Decimal("10.01")}, {"account_code": "2"}, {"entry_date": date(2026, 1, 2)}, {"branch": "JKT"}):
        assert not gl.sama(a, {k: {**v, **ubah} for k, v in a.items()})


def test_masalah_jurnal():
    lawan = {**E, "line_key": "b", "debit": Decimal("0"), "credit": Decimal("10.00")}
    assert gl.masalah_jurnal([E, lawan]) is None
    assert "differ by 10.00" in gl.masalah_jurnal([E])
    assert "no account" in gl.masalah_jurnal([{**E, "account_code": ""}, lawan])
    assert gl.masalah_jurnal([]) is None


def test_pecahan_float_dibulatkan_ke_sen():
    assert gl._uang(0.1 + 0.2) == Decimal("0.30")


_url = d.engine.url
PG = d.engine.dialect.name == "postgresql" and (_url.host or "") in ("localhost", "127.0.0.1", "") and (_url.database or "").startswith("gltest")
_GUARD = "SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_tx_v5_guard')"
butuh_pg = pytest.mark.skipif(not PG, reason="butuh PostgreSQL lokal bernama gltest*")


@pytest.fixture(scope="module")
def skema():
    d.Base.metadata.create_all(d.engine)
    raw = d.engine.raw_connection()
    for f in ("82-gl-entries.sql", "83-dimensions.sql", "84-mapping-versions.sql", "85-monthly-balances.sql"):
        raw.cursor().execute((Path(__file__).parent.parent / "migrations" / f).read_text(encoding="utf-8"))
    raw.commit()
    raw.close()
    gl._siap.update(ya=False, cek=0.0)


COA = [("1102", "Bank", "ASSET", "CURRENT ASSET", "std_asset_current_cash_bank"), ("1201", "Piutang", "ASSET", "CURRENT ASSET", "std_asset_current_receivable_trade"),
       ("1301", "Persediaan", "ASSET", "CURRENT ASSET", "std_asset_current_inventory"), ("1302", "PPN Masukan", "ASSET", "CURRENT ASSET", "std_asset_current_tax_vat"),
       ("1501", "Kendaraan", "ASSET", "NON-CURRENT ASSET", "std_asset_noncurrent_ppe"), ("1502", "Akum", "ASSET", "NON-CURRENT ASSET", "std_asset_noncurrent_ppe_accum_depreciation"),
       ("2101", "Hutang", "LIABILITY", "CURRENT LIABILITY", "std_liability_current_payable_trade"), ("2201", "PPN Keluaran", "LIABILITY", "CURRENT LIABILITY", "std_liability_current_tax_vat"),
       ("3101", "Modal", "EQUITY", "EQUITY", "std_equity_share_capital"), ("4101", "Penjualan", "REVENUE", "OPERATING REVENUE", "std_revenue"),
       ("5101", "HPP", "COST OF SALES", "COST OF REVENUE", "std_cost_of_sales"), ("6101", "Beban", "EXPENSE", "OPERATING EXPENSE", "std_expense")]


class Klien:
    def __init__(self, isi_awal=True):
        s = d.SessionLocal()
        k = d.Client(nama=f"PT {uuid.uuid4().hex[:8]}")
        s.add(k); s.flush()
        self.id = str(k.id)
        self.bank = None
        for no, nama, klas, head, std in COA:
            c = d.ManagementClientCoa(client_id=self.id, acc_no=no, account_name=nama, account_classification=klas, account_head=head, standard_account_code=std)
            s.add(c); s.flush()
            if no == "1102":
                self.bank = str(c.id)
        s.commit(); s.close()
        if isi_awal:
            gl.siapkan_status([self.id]); gl.sinkronkan(self.id, "backfill")

    # --- pembuat dokumen ---
    def je(self, tgl=date(2026, 1, 5), nilai=1000, status="posted", s=None, tipe="Manual", debit="1102", kredit="3101", kredit_nilai=None):
        ses = s or d.SessionLocal()
        h = d.JournalEntryDraft(je_number=f"JE-{uuid.uuid4().hex[:6]}", entry_date=tgl, period_label="x", status=status, source_type=tipe, management_client_id=self.id,
                                total_debit=nilai, total_credit=nilai)
        ses.add(h); ses.flush()
        ses.add(d.JournalEntryDraftLine(draft_id=h.id, line_no=1, account_code=debit, account_name="D", debit=nilai, credit=0, cost_center="HQ"))
        ses.add(d.JournalEntryDraftLine(draft_id=h.id, line_no=2, account_code=kredit, account_name="K", debit=0, credit=nilai if kredit_nilai is None else kredit_nilai))
        i = str(h.id)
        if s is None:
            ses.commit(); ses.close()
        return i

    def sales(self, dpp=100, status="Posted", mapping=True, tgl=date(2026, 1, 10)):
        s = d.SessionLocal()
        inv = d.SalesInvoice(invoice_no=f"INV-{uuid.uuid4().hex[:6]}", invoice_date=tgl, customer_name="C", dpp=dpp, ppn=dpp * Decimal("0.11"), gross_amount=dpp * Decimal("1.11"),
                             posting_status=status, management_client_id=self.id, cabang="JKT", project_name="P1")
        s.add(inv); s.flush()
        if mapping:
            s.add(d.SalesAccountMapping(invoice_id=inv.id, piutang_account_code="1201", piutang_account_name="Piutang", pendapatan_account_code="4101", pendapatan_account_name="Penjualan",
                                        ppn_account_code="2201", ppn_account_name="PPN"))
        i = str(inv.id)
        s.commit(); s.close()
        return i

    def purchase(self, nilai=60):
        s = d.SessionLocal()
        t = d.PurchaseTransaction(purchase_no=f"PUR-{uuid.uuid4().hex[:6]}", purchase_date=date(2026, 1, 12), vendor_name="V", subtotal=nilai, tax_amount=nilai * Decimal("0.11"),
                                  total=nilai * Decimal("1.11"), accounts_payable=nilai * Decimal("1.11"), status="posted", period_label="x", management_client_id=self.id,
                                  ap_account_code="2101", ap_account_name="Hutang", tax_account_code="1302", tax_account_name="PPN M")
        s.add(t); s.flush()
        for n, bagian in ((1, Decimal("0.1")), (2, Decimal("0.2")), (3, nilai - Decimal("0.3"))):
            s.add(d.PurchaseTransactionLine(transaction_id=t.id, line_no=n, description="x", quantity=1, unit_price=bagian, subtotal=bagian, total=bagian, account_code="1301", account_name="Persediaan"))
        i = str(t.id)
        s.commit(); s.close()
        return i

    def kas(self, nilai=50, status="posted", balik=None):
        s = d.SessionLocal()
        t = d.BankCashTransaction(client_id=self.id, tx_number=f"CR-{uuid.uuid4().hex[:6]}", direction="receipt", tx_date=date(2026, 1, 15), bank_coa_id=self.bank, bank_account_code="1102",
                                  bank_account_name="Bank", amount=nilai, kind="non_invoice", status=status, reversal_date=balik)
        s.add(t); s.flush()
        s.add(d.BankCashTransactionLine(transaction_id=t.id, line_no=1, line_type="account", account_code="1201", account_name="Piutang", debit=0, credit=nilai))
        i = str(t.id)
        s.commit(); s.close()
        return i

    def modul(self, header, baris, debit, kredit, nilai, **lain):
        s = d.SessionLocal()
        h = header(client_id=self.id, journal_no=f"M-{uuid.uuid4().hex[:6]}", journal_date=date(2026, 1, 20), status="posted", **lain)
        s.add(h); s.flush()
        s.add(baris(journal_id=h.id, line_no=1, account_code=debit, account_name="D", debit=nilai, credit=0))
        s.add(baris(journal_id=h.id, line_no=2, account_code=kredit, account_name="K", debit=0, credit=nilai))
        i = str(h.id)
        s.commit(); s.close()
        return i

    def semua_modul(self):
        self.je(); self.sales(); self.purchase(); self.kas()
        self.modul(d.FixedAssetJournal, d.FixedAssetJournalLine, "6101", "1502", 7, journal_type="depreciation", amount=7)
        self.modul(d.InventoryJournal, d.InventoryJournalLine, "5101", "1301", 9, journal_type="issue", amount=9)
        self.modul(d.OtherTransaction, d.OtherTransactionLine, "6101", "1102", 3, type_key="other_event", subtype="x", amount=3, total_debit=3, total_credit=3, branch="BDG", department="OPS")

    # --- pembaca ---
    def antre(self):
        return sql("SELECT count(*) FROM gl_posting_queue WHERE client_id = :c", c=self.id)

    def baris(self, jenis="post", sid=None):
        return sql("SELECT count(*) FROM gl_entries WHERE client_id = :c AND entry_type = :j AND (CAST(:s AS uuid) IS NULL OR source_id = CAST(:s AS uuid))", c=self.id, j=jenis, s=sid)

    def cocok(self):
        return gl.periksa(self.id)

    def laporan(self):
        return d.ambil_baris_jurnal_posted_transaksi(management_client_id=self.id, termasuk_penutup=True)


def sql(q, **p):
    with d.engine.begin() as c:
        r = c.execute(text(q), p)
        return r.scalar() if r.returns_rows else r.rowcount


def ubah(model, sid, **nilai):
    s = d.SessionLocal()
    o = s.get(model, sid)
    for k, v in nilai.items():
        setattr(o, k, v)
    s.commit(); s.close()


def kunci(baris):
    return sorted((b["jurnal_id"], str(b["detail_line_id"]), b["tanggal"], b["account_code"], round(b["debit"], 2), round(b["kredit"], 2), b["sumber"], b["nomor"], b["keterangan"], b["pihak"],
                   b["status"], str(sorted((k, v) for k, v in b["segmen"].items() if v)), str(b.get("tambahan")), b.get("journal_voucher_no")) for b in baris)


@pytest.fixture
def bisa_edit(skema):
    """Test ini mengubah dokumen yang sudah posted. Migration 71 melarangnya, jadi dilewati kalau 71 terpasang."""
    if sql(_GUARD):
        pytest.skip("migration 71 melarang edit dokumen posted")


U = {"id": None, "nama": "Uji"}


@butuh_pg
def test_tujuh_modul_tercatat_saat_commit_dan_laporan_sama(skema):
    k = Klien()
    k.semua_modul()
    assert k.antre() == 0  # semuanya dicatat di transaksi posting, bukan belakangan
    c = k.cocok()
    assert c["matched"] and c["module_documents"] == 7 and c["unbalanced_documents"] == 0
    lama = k.laporan()
    gl.ubah_mode(k.id, "active", U)
    assert kunci(k.laporan()) == kunci(lama)  # termasuk status, keterangan, segmen, voucher
    ringkas = d.ambil_baris_jurnal_posted_transaksi(management_client_id=k.id, ringkas=True)
    peta = mapped.susun_peta_akun(d.list_management_client_coa(k.id), {}, [])
    a, b = mapped.Buku(lama, peta), mapped.Buku(ringkas, peta)
    t = date(2026, 1, 31)
    assert mapped.susun_neraca(a, t) == mapped.susun_neraca(b, t)
    assert mapped.susun_laba_rugi(a, date(2026, 1, 1), t) == mapped.susun_laba_rugi(b, date(2026, 1, 1), t)
    # Batas tanggal ikut dihormati.
    assert {x["tanggal"] for x in d.ambil_baris_jurnal_posted_transaksi(management_client_id=k.id, sampai_tanggal=date(2026, 1, 10))} == {date(2026, 1, 5), date(2026, 1, 10)}


@butuh_pg
def test_draft_tidak_masuk_lalu_diposting(skema):
    k = Klien()
    i = k.je(status="draft")
    assert k.baris() == 0 and k.antre() == 0
    ubah(d.JournalEntryDraft, i, status="posted")
    assert k.baris() == 2


@butuh_pg
def test_koreksi_menambah_baris_tidak_mengubah_yang_lama(skema, bisa_edit):
    k = Klien()
    i = k.sales(100)
    asli = sql("SELECT string_agg(id || ':' || debit || ':' || credit, ',' ORDER BY id) FROM gl_entries WHERE source_id = :i", i=i)
    ubah(d.SalesInvoice, i, dpp=200, ppn=22, gross_amount=222)
    assert (k.baris("post", i), k.baris("cancel", i)) == (6, 3)
    assert sql("SELECT string_agg(id || ':' || debit || ':' || credit, ',' ORDER BY id) FROM (SELECT * FROM gl_entries WHERE source_id = :i ORDER BY id LIMIT 3) x", i=i) == asli
    assert k.cocok()["matched"]
    # Jumlah SEMUA baris (post + cancel) = jumlah baris berlaku.
    assert sql("SELECT sum(debit - credit) FROM gl_entries WHERE source_id = :i AND account_code = '1201'", i=i) == Decimal("222.00")
    kor = gl.koreksi_terbaru(k.id)[0]
    assert (kor["old_amount"], kor["new_amount"], kor["reason"]) == (111.0, 222.0, "correction")
    # Perubahan yang bukan angka tidak membuat revisi.
    ubah(d.SalesInvoice, i, paid_amount=5, posting_status="Partial")
    assert k.baris("post", i) == 6
    # Akun di mapping (tabel anak) diganti -> koreksi juga.
    s = d.SessionLocal(); m = s.query(d.SalesAccountMapping).filter_by(invoice_id=i).one(); m.pendapatan_account_code = "6101"; s.commit(); s.close()
    assert k.baris("post", i) == 9 and k.cocok()["matched"]


@butuh_pg
def test_batal_posting_hapus_dan_posting_ulang(skema, bisa_edit):
    k = Klien()
    i = k.je()
    ubah(d.JournalEntryDraft, i, status="draft")
    assert (k.baris(), k.baris("cancel")) == (2, 2) and k.laporan() == []
    ubah(d.JournalEntryDraft, i, status="posted")
    assert sql("SELECT max(revision) FROM gl_entries WHERE source_id = :i", i=i) == 2 and k.cocok()["matched"]
    sql("DELETE FROM financial_transaction_journal_entry_drafts WHERE id = :i", i=i)  # hapus permanen + cascade
    assert k.cocok()["matched"] and k.baris("cancel") == 4


@butuh_pg
def test_pembalikan_kas_jadi_jurnal_terpisah(skema):
    k = Klien()
    i = k.kas()
    ubah(d.BankCashTransaction, i, status="reversed", reversal_date=date(2026, 2, 3), reversal_reason="salah")
    assert k.baris("cancel") == 0  # jurnal asal tetap berlaku, pembalik ditambahkan
    assert sql("SELECT count(DISTINCT journal_key) FROM gl_entries WHERE source_id = :i", i=i) == 2
    assert sql("SELECT string_agg(DISTINCT reason, ',') FROM gl_entries WHERE source_id = :i", i=i) == "posting" and gl.koreksi_terbaru(k.id) == []
    assert k.cocok()["matched"]


@butuh_pg
def test_baris_permanen(skema):
    k = Klien()
    k.je()
    for q in ("UPDATE gl_entries SET debit = 1", "DELETE FROM gl_entries", "TRUNCATE gl_entries CASCADE"):
        with pytest.raises(Exception, match="permanent"):
            sql(q)


@butuh_pg
def test_perubahan_lewat_sql_langsung_tidak_terlewat(skema, bisa_edit):
    k = Klien()
    i = k.je(nilai=1000)
    gl.ubah_mode(k.id, "active", U)
    raw = d.engine.raw_connection(); cur = raw.cursor()
    cur.execute("UPDATE financial_transaction_journal_entry_draft_lines SET debit = debit * 2, credit = credit * 2 WHERE draft_id = %s", (i,)); raw.commit(); raw.close()
    assert k.antre() > 0
    assert sum(b["debit"] for b in k.laporan()) == 2000  # laporan pertama langsung benar
    assert k.antre() == 0 and k.baris("cancel") == 2


@butuh_pg
def test_bulk_update_dengan_objek_basi_di_sesi(skema, bisa_edit):
    k = Klien()
    i = k.je(nilai=10)
    s = d.SessionLocal()
    baris = s.query(d.JournalEntryDraftLine).filter_by(draft_id=i).all()
    [b.debit for b in baris]
    s.query(d.JournalEntryDraftLine).filter_by(draft_id=i).update({"account_code": "6101"}, synchronize_session=False)
    s.commit(); s.close()
    assert k.cocok()["matched"] and sql("SELECT count(*) FROM gl_entries WHERE source_id = :i AND account_code = '6101'", i=i) == 2


@butuh_pg
def test_rollback_tidak_meninggalkan_jejak(skema):
    k = Klien()
    s = d.SessionLocal(); k.je(s=s); s.flush(); s.rollback(); s.close()
    assert k.baris() == 0 and k.antre() == 0
    s = d.SessionLocal()
    with s.begin_nested():
        k.je(s=s)
    assert k.baris() == 0  # commit savepoint belum mencatat
    s.commit(); s.close()
    assert k.baris() == 2


@butuh_pg
def test_active_menolak_jurnal_tidak_seimbang_dan_dokumen_ikut_batal(skema):
    k = Klien()
    assert k.je(kredit_nilai=900)  # shadow: pengguna tidak dihalangi
    assert k.cocok()["unbalanced_documents"] == 1
    with pytest.raises(gl.JurnalDitolak, match="unbalanced"):
        gl.ubah_mode(k.id, "active", U)
    k = Klien()
    k.je()
    gl.ubah_mode(k.id, "active", U)
    wadah = {}
    token = d.WADAH_KUNCI_PERIODE.set(wadah)
    try:
        with pytest.raises(gl.JurnalDitolak, match="differ by 100.00"):
            k.je(kredit_nilai=900)
    finally:
        d.WADAH_KUNCI_PERIODE.reset(token)
    assert wadah["kode"] == "JOURNAL_REJECTED"
    assert sql("SELECT count(*) FROM financial_transaction_journal_entry_drafts WHERE management_client_id = :c", c=k.id) == 1
    assert k.baris() == 2 and k.antre() == 0


@butuh_pg
def test_jurnal_rusak_dari_luar_tidak_menghambat_pengguna_lain(skema, bisa_edit):
    k = Klien()
    i = k.je(nilai=100)
    gl.ubah_mode(k.id, "active", U)
    raw = d.engine.raw_connection(); raw.cursor().execute("UPDATE financial_transaction_journal_entry_draft_lines SET credit = 90 WHERE draft_id = %s AND line_no = 2", (i,)); raw.commit(); raw.close()
    k.je(nilai=5)
    assert k.antre() == 1 and k.baris() == 4
    assert sum(b["kredit"] for b in k.laporan()) == 95  # antrean tersisa -> laporan memakai modul, tidak tertinggal
    assert gl.ringkasan(k.id)["pending"] == 1


@butuh_pg
def test_gagal_mencatat_di_shadow_tidak_menggagalkan_posting(skema, monkeypatch):
    k = Klien()
    asli = gl._catat
    monkeypatch.setattr(gl, "_catat", lambda *a, **b: 1 / 0)
    i = k.je()
    monkeypatch.setattr(gl, "_catat", asli)
    assert sql("SELECT status FROM financial_transaction_journal_entry_drafts WHERE id = :i", i=i) == "posted"
    assert k.baris() == 0 and k.antre() > 0
    k.je()  # penulisan berikutnya ikut membereskan
    assert k.antre() == 0 and k.cocok()["matched"]


@butuh_pg
def test_akun_default_berubah_tidak_mengubah_laporan_lama(skema, monkeypatch):
    """Inti tahap 2: invoice tanpa mapping dulu ikut berubah kalau akun default klien diganti."""
    k = Klien()
    monkeypatch.setattr(d, "akun_default_sales", lambda *a, **b: {"piutang": ("1201", "P"), "pendapatan": ("4101", "R"), "ppn": ("2201", "T")})
    i = k.sales(mapping=False)
    gl.ubah_mode(k.id, "active", U)
    monkeypatch.setattr(d, "akun_default_sales", lambda *a, **b: {"piutang": ("1201", "P"), "pendapatan": ("6101", "SALAH"), "ppn": ("2201", "T")})
    assert {b["account_code"] for b in k.laporan()} == {"1201", "4101", "2201"}
    assert {b["account_code"] for b in d.ambil_baris_jurnal_dari_sumber(management_client_id=k.id)} == {"1201", "6101", "2201"}
    c = k.cocok()
    assert [x["issue"] for x in c["documents"]] == ["changed"] and {a["account_code"] for a in c["accounts"]} == {"4101", "6101"}
    # Tahun ditutup -> Sync tidak menyentuhnya; dibuka lagi -> disamakan sebagai koreksi yang tercatat.
    s = d.SessionLocal(); f = d.ManagementClientFiscalClosing(client_id=k.id, fiscal_year=2026, period_start=date(2026, 1, 1), period_end=date(2026, 12, 31), status="closed"); s.add(f); s.commit(); fid = f.id; s.close()
    assert gl.sinkronkan(k.id) == {"posted": 0, "skipped_locked": 1}
    ubah(d.ManagementClientFiscalClosing, fid, status="reopened")
    assert gl.sinkronkan(k.id) == {"posted": 1, "skipped_locked": 0}
    assert k.cocok()["matched"] and k.baris("cancel", i) == 3


@butuh_pg
def test_klien_baru_setelah_migration(skema):
    k = Klien(isi_awal=False)
    k.semua_modul()
    r = gl.ringkasan(k.id)
    assert r["mode"] == "shadow" and r["filled_at"] and r["pending"] == 0 and k.cocok()["matched"]


@butuh_pg
def test_klien_belum_terisi_tidak_diisi_diam_diam(skema):
    k = Klien(isi_awal=False)
    gl.siapkan_status([k.id])
    k.je()
    assert k.baris() == 0 and k.antre() == 0
    with pytest.raises(gl.JurnalDitolak, match="Sync"):
        gl.ubah_mode(k.id, "active", U)
    gl.sinkronkan(k.id, "backfill")
    assert k.cocok()["matched"]
    assert gl.sinkronkan(k.id, "backfill")["posted"] == 0  # diulang tidak menggandakan


@butuh_pg
def test_dokumen_pindah_klien(skema, bisa_edit):
    a, b = Klien(), Klien()
    i = a.je()
    ubah(d.JournalEntryDraft, i, management_client_id=b.id)
    assert a.cocok()["matched"] and b.cocok()["matched"]
    assert a.laporan() == [] and len(b.laporan()) == 2


@butuh_pg
def test_penulisan_bersamaan(skema, bisa_edit):
    k = Klien()
    sama_ = [k.je(nilai=1) for _ in range(3)]
    gl.ubah_mode(k.id, "active", U)
    galat = []

    def kerja(n):
        try:
            for j in range(6):
                k.je(nilai=n + j + 1)
                i = sama_[j % 3]
                s = d.SessionLocal()
                s.query(d.JournalEntryDraftLine).filter_by(draft_id=i, line_no=1).with_for_update().one().debit = n * 10 + j + 1
                s.query(d.JournalEntryDraftLine).filter_by(draft_id=i, line_no=2).one().credit = n * 10 + j + 1
                s.commit(); s.close()
                k.laporan()
        except Exception as e:  # noqa: BLE001
            galat.append(repr(e))

    t = [threading.Thread(target=kerja, args=(n,)) for n in range(5)]
    [x.start() for x in t]; [x.join(120) for x in t]
    assert not galat and k.antre() == 0
    c = k.cocok()
    assert c["matched"] and c["module_documents"] == 33 and c["unbalanced_documents"] == 0


@butuh_pg
def test_mode_kembali_ke_shadow(skema):
    k = Klien()
    k.semua_modul()
    r = gl.ubah_mode(k.id, "active", U)
    assert r["mode"] == "active" and r["changed_by"] == "Uji"
    assert gl.ubah_mode(k.id, "shadow", U)["mode"] == "shadow"
    assert gl.baca(k.id, None, True) is None and len(k.laporan()) == 7 * 2 + 1 + 1
