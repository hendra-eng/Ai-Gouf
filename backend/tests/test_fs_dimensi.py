"""Test dimensi cabang dst. (dimensi.py, migration 83). Bagian PostgreSQL: lihat petunjuk di test_gl_ledger.py."""

import uuid
from datetime import date

import pytest

import db_client as d
from modules.financial_statements import dimensi, fs_store, gl_ledger as gl, mapped
from test_gl_ledger import COA, Klien, U, butuh_pg, kunci, skema, sql, ubah  # noqa: F401

JAN = (date(2026, 1, 1), date(2026, 1, 31))


def _info(nama="Beban", seksi="operating_expenses", kategori=None, **lain):
    return {"name": nama, "section": seksi, "jenis": mapped.jenis_seksi(seksi), "cash_flow_category": kategori, "cash_flow_line": None, "standard_account_code": None, **lain}


def test_pilihan_baris_arus_kas_langsung_hanya_untuk_akun_operasi():
    assert mapped._baris_langsung(_info()) == ("operating", "paid_operating")
    assert mapped._baris_langsung(_info(cash_flow_direct="paid_suppliers")) == ("operating", "paid_suppliers")
    assert mapped._baris_langsung(_info("Uang muka", "current_assets", "OPERATING", cash_flow_direct="paid_taxes")) == ("operating", "paid_taxes")
    assert mapped._baris_langsung(_info("Mesin", "non_current_assets", "INVESTING", cash_flow_direct="paid_taxes"))[0] == "investing"
    assert mapped._baris_langsung(_info(cash_flow_direct="ngawur")) == ("operating", "paid_operating")


def test_segmen_beda_huruf_jadi_satu_pilihan():
    assert mapped.rapikan_segmen([("branch", "Jakarta"), ("branch", "JAKARTA "), ("branch", None), ("branch", "  "), ("project", "P1")]) == {"branch": ["JAKARTA"], "project": ["P1"]}


def test_field_yang_tidak_dikirim_tidak_ikut():
    assert dimensi.dari_payload(dimensi.DimensiIn(branch="  Jakarta   Pusat ", project="")) == {"branch": "Jakarta Pusat", "project": None}
    assert dimensi.dari_payload(dimensi.DimensiIn()) == {}


def _kas(k, status="draft", faktur=None, bill=None, nilai=50, arah="payment", akun="6101", **lain):
    s = d.SessionLocal()
    t = d.BankCashTransaction(client_id=k.id, tx_number=f"CP-{uuid.uuid4().hex[:6]}", direction=arah, tx_date=date(2026, 1, 15), bank_coa_id=k.bank, bank_account_code="1102",
                              bank_account_name="Bank", amount=nilai, kind="non_invoice", status=status, **lain)
    s.add(t); s.flush()
    dk = {"debit": nilai, "credit": 0} if arah == "payment" else {"debit": 0, "credit": nilai}
    from modules.transactions import bank_cash_helpers as bc
    bc._tulis_baris(s, t, [{"line_type": "sales_invoice" if faktur else "purchase" if bill else "account", "account_code": akun, "account_name": "x",
                            "sales_invoice_id": faktur, "purchase_transaction_id": bill, **dk}])
    i = str(t.id)
    s.commit(); s.close()
    return i


def _ambil(model, i, *kolom):
    s = d.SessionLocal()
    try:
        o = s.get(model, i)
        return tuple(getattr(o, k) for k in kolom)
    finally:
        s.close()


def _segmen(k, jurnal_id):
    return [b["segmen"].get("branch") for b in k.laporan() if b["jurnal_id"] == jurnal_id]


@butuh_pg
@pytest.mark.parametrize("mode", ["shadow", "active"])
def test_laba_per_cabang_lengkap_dari_semua_modul(skema, mode):
    k = Klien()
    if mode == "active":
        gl.ubah_mode(k.id, "active", U)
    k.sales()  # JKT
    s = d.SessionLocal()
    h = d.JournalEntryDraft(je_number="JE-1", entry_date=date(2026, 1, 5), period_label="x", status="posted", source_type="Manual", management_client_id=k.id, total_debit=30, total_credit=30)
    s.add(h); s.flush()
    s.add_all([d.JournalEntryDraftLine(draft_id=h.id, line_no=1, account_code="6101", debit=20, credit=0, branch="jkt "),
               d.JournalEntryDraftLine(draft_id=h.id, line_no=2, account_code="6101", debit=10, credit=0, branch="BDG", department="Ops", project="P9"),
               d.JournalEntryDraftLine(draft_id=h.id, line_no=3, account_code="1102", debit=0, credit=30)])
    t = d.PurchaseTransaction(purchase_no="P-1", purchase_date=date(2026, 1, 12), vendor_name="V", subtotal=15, tax_amount=0, total=15, accounts_payable=15, status="posted",
                              period_label="x", management_client_id=k.id, branch=" JKT")
    s.add(t); s.flush()
    s.add(d.PurchaseTransactionLine(transaction_id=t.id, line_no=1, description="x", quantity=1, unit_price=15, subtotal=15, total=15, account_code="6101", account_name="Beban"))
    s.commit(); s.close()
    _kas(k, "posted", nilai=5, branch="JKT")
    k.modul(d.InventoryJournal, d.InventoryJournalLine, "5101", "1301", 9, journal_type="issue", amount=9, branch="JKT")
    k.modul(d.FixedAssetJournal, d.FixedAssetJournalLine, "6101", "1502", 7, journal_type="depreciation", amount=7, branch="BDG")
    buku = fs_store.buat_buku(k.id)
    lr = lambda seg=None: mapped.susun_laba_rugi(buku, *JAN, None, seg)["summary"]["net_profit"]["amount"]  # noqa: E731
    assert lr(("branch", "JKT")) == 100 - 20 - 15 - 5 - 9
    assert lr(("branch", "bdg")) == -10 - 7
    assert lr() == lr(("branch", "JKT")) + lr(("branch", "BDG"))
    assert mapped.cakupan_segmen(buku, *JAN, "branch")["complete"]
    assert buku.segmen_tersedia()["branch"] == ["BDG", "JKT"]
    assert k.cocok()["matched"]


@butuh_pg
def test_pelunasan_mewarisi_cabang_hanya_kalau_sama(skema):
    k = Klien()
    a, b = k.sales(), k.sales()
    kas = _kas(k, faktur=a, arah="receipt", akun="1201")
    assert _ambil(d.BankCashTransaction, kas, "branch", "project") == ("JKT", "P1")
    assert _ambil(d.BankCashTransaction, _kas(k, faktur=a, arah="receipt", akun="1201", branch="Pusat"), "branch") == ("Pusat",)  # isian pengguna menang
    s = d.SessionLocal()
    assert dimensi.dari_dokumen(s, [a, b], []) == {"branch": "JKT", "project": "P1"}
    lain = d.SalesInvoice(invoice_no="X-1", invoice_date=date(2026, 1, 1), customer_name="C", posting_status="draft", management_client_id=k.id, cabang="BDG", project_name="P1")
    s.add(lain); s.flush()
    assert dimensi.dari_dokumen(s, [a, lain.id], []) == {"project": "P1"}
    kosong = d.SalesInvoice(invoice_no="X-2", invoice_date=date(2026, 1, 1), customer_name="C", posting_status="draft", management_client_id=k.id)
    s.add(kosong); s.flush()
    assert dimensi.dari_dokumen(s, [a, kosong.id], []) == {}
    s.rollback(); s.close()


@butuh_pg
def test_ejaan_disamakan_per_klien(skema):
    k, lain = Klien(), Klien()
    _kas(k, branch="Jakarta Pusat")
    assert _ambil(d.BankCashTransaction, _kas(k, branch="  jakarta   PUSAT "), "branch") == ("Jakarta Pusat",)
    assert _ambil(d.BankCashTransaction, _kas(lain, branch="JAKARTA PUSAT"), "branch") == ("JAKARTA PUSAT",)
    assert _ambil(d.BankCashTransaction, _kas(k, branch="   "), "branch") == (None,)
    s = d.SessionLocal()
    cabang = next(x for x in dimensi.daftar(s, k.id) if x["key"] == "branch")["values"]
    s.close()
    assert cabang == [{"name": "Jakarta Pusat", "is_active": True}]
    k.sales()  # cabang JKT, project P1 hanya ada di Sales
    s = d.SessionLocal()
    nilai = {x["key"]: sorted(v["name"] for v in x["values"]) for x in dimensi.daftar(s, k.id)}
    assert nilai == {"branch": ["JKT", "Jakarta Pusat"], "department": [], "project": ["P1"], "cost_center": []}
    s.close()
    assert _ambil(d.BankCashTransaction, _kas(k, branch="jkt"), "branch") == ("JKT",)  # ejaan Sales menang


def _tandai(k, nilai, pilih=lambda b: True, dim="branch"):
    s = d.SessionLocal()
    try:
        baris = [b for b in dimensi.baris_laba_rugi(k.id, fs_store.peta_akun_klien(k.id), *JAN) if pilih(b)]
        hasil = dimensi.tandai(s, k.id, dim, nilai, baris, "uji", U)
        s.commit()
        return hasil
    finally:
        s.rollback(); s.close()


@butuh_pg
@pytest.mark.parametrize("mode", ["shadow", "active"])
def test_menandai_dokumen_posted(skema, mode):
    k = Klien()
    if mode == "active":
        gl.ubah_mode(k.id, "active", U)
    i = _kas(k, "posted", nilai=40)
    s = d.SessionLocal(); s.get(d.BankCashTransaction, i).status = "reversed"
    s.get(d.BankCashTransaction, i).reversal_date = date(2026, 1, 20); s.get(d.BankCashTransaction, i).reversal_reason = "salah"; s.commit(); s.close()
    b = k.purchase()  # tanpa akun laba rugi -> tidak ikut
    polos = [(x["jurnal_id"], x["account_code"], x["debit"], x["kredit"], x["tanggal"]) for x in k.laporan()]
    r = _tandai(k, "jkt")
    assert (r["changed"], r["value"]) == (1, "jkt")
    # Baris beban di jurnal asal DAN pembaliknya ikut; baris bank tidak.
    assert _segmen(k, f"cash_bank:{i}") == [None, "jkt"] and _segmen(k, f"cash_bank_rv:{i}") == [None, "jkt"]
    assert set(_segmen(k, f"purchase:{b}")) == {None}
    assert k.antre() == 0 and k.cocok()["matched"]
    assert [(x["jurnal_id"], x["account_code"], x["debit"], x["kredit"], x["tanggal"]) for x in k.laporan()] == polos  # uang tidak berubah
    assert _tandai(k, "JKT")["changed"] == 0  # ejaan baku sama -> tidak ada yang ditulis
    assert _tandai(k, None)["changed"] == 1 and _segmen(k, f"cash_bank:{i}") == [None, None]
    assert k.cocok()["matched"]
    s = d.SessionLocal(); h = dimensi.riwayat(s, k.id); s.close()
    assert [(x["value"], x["lines"], x["by_name"], x["reason"]) for x in h] == [(None, 1, "Uji", "uji"), ("jkt", 1, "Uji", "uji")]
    with pytest.raises(Exception, match="permanent"):
        sql("DELETE FROM gl_dimension_tags WHERE client_id = :c", c=k.id)


@butuh_pg
def test_menandai_periode_terkunci_ditolak_seluruhnya(skema):
    k = Klien()
    _kas(k, "posted")
    s = d.SessionLocal()
    s.add(d.ManagementClientFiscalClosing(client_id=k.id, fiscal_year=2026, period_start=date(2026, 1, 1), period_end=date(2026, 1, 31), status="closed", net_profit=0))
    s.commit(); s.close()
    with pytest.raises(dimensi.TandaDitolak, match="locked period"):
        _tandai(k, "JKT")
    assert sql("SELECT count(*) FROM gl_dimension_tags WHERE client_id = :c", c=k.id) == 0


@butuh_pg
def test_memindahkan_aset_tidak_mengubah_jurnal_lama(skema):
    k = Klien()
    s = d.SessionLocal()
    from modules.assets_and_equity import fixed_assets_v1 as fa
    a = d.FixedAsset(client_id=k.id, branch="JKT", department="Ops", **_aset())
    s.add(a); s.flush()
    akun = {c.acc_no: c for c in s.query(d.ManagementClientCoa).filter_by(client_id=k.id)}
    from decimal import Decimal
    j = fa._tulis_jurnal(s, k.id, U, jenis="depreciation", tanggal=date(2026, 1, 31), asset_id=a.id, reference=None, description="x",
                         baris=[(akun["6101"], Decimal(7), Decimal(0), None), (akun["1502"], Decimal(0), Decimal(7), None)])
    i, aid = str(j.id), str(a.id)
    s.commit(); s.close()
    ubah(d.FixedAsset, aid, branch="BDG")
    assert _segmen(k, f"fixed_asset:{i}") == ["JKT", "JKT"] and k.cocok()["matched"]


def _aset():
    wajib = {}
    for c in d.FixedAsset.__table__.columns:
        if c.nullable or c.default is not None or c.server_default is not None or c.name in ("client_id", "id"):
            continue
        t = c.type.python_type
        wajib[c.name] = date(2026, 1, 1) if t is date else t(1) if t is not str else uuid.uuid4().hex[:8]
    return wajib

