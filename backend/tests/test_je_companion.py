"""Sheet COA dan TB di file Journal Entry: saldo awal dan pencocokan (tanpa database)."""
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules" / "transactions"))
import je_companion as c  # noqa: E402

TB = [
    ("PT UJI",), ("TRIAL BALANCE",),
    ("NO ACCOUNT", "ACCOUNT", "BEGINNING BALANCE 2024", "BEGINNING BALANCE 2025", "DEBET", "KREDIT", "BALANCE JANUARI 2026", "ADJ", None, "BALANCE AFTER ADJUSTMENT JANUARI 2026", "BALANCE FEBRUARI 2026"),
    (None, None, None, None, None, None, None, "DEBIT", "KREDIT", None, None),
    (1101, "Cash", 1, 1000, 50, 0, 1050, 0, 0, 1050, 1080),
    (2101, "Vendor", 0, 200, 0, 0, 200, 0, 5, 205, 205),
    (3100, "Capital", 0, 300, 0, 0, 300, 0, 0, 300, 300),
    (3200, "Retained", 0, 100, 0, 0, 500, 0, 0, 500, 500),
    (3300, "Current year", 0, 400, 0, 0, 50, 0, 0, 45, 75),
    ("TOTAL", None, 0, 1000, 0, 0, 0, 0, 0, 0, 0),
    (4100, "Revenue", 0, 900, 0, 50, 50, 0, 0, 50, 30),
    (6100, "Expense", 0, 500, 0, 0, 0, 5, 0, 5, 0),
]
KLAS = {"1101": "ASSET", "2101": "LIABILITY", "3100": "EQUITY", "3200": "EQUITY", "3300": "EQUITY", "4100": "REVENUE", "6100": "EXPENSE"}
AKUN = {k: {"acc_no": k, "name": k, "klas": v} for k, v in KLAS.items()}


def test_tb_dibaca_per_bulan_sesudah_penyesuaian():
    t = c.baca_tb(TB)
    assert t["months"] == ["2026-01", "2026-02"] and t["opening_year"] == 2025 and len(t["rows"]) == 7
    assert next(r for r in t["rows"] if r["code"] == "2101")["closing"] == [205.0, 205.0]


def test_saldo_awal_seimbang_dan_laba_tahun_lalu_ke_laba_ditahan():
    h = c.saldo_awal(c.baca_tb(TB), AKUN, "3300", "3200")
    assert {l["acc_no"]: l["net"] for l in h["lines"]} == {"1101": 1000, "2101": -200, "3100": -300, "3200": -500}
    assert h["difference"] == 0 and h["moved"] == 400 and not h["unknown"]


def test_akun_tidak_dikenal_dan_tidak_seimbang_dilaporkan():
    h = c.saldo_awal(c.baca_tb(TB), {k: v for k, v in AKUN.items() if k != "2101"}, "3300", "3200")
    assert [u["code"] for u in h["unknown"]] == ["2101"] and h["difference"] == 200


def test_cocokkan_laba_rugi_per_bulan_dijumlah_setahun():
    d = Decimal
    saldo = {"1101": d(1080), "2101": d(-205), "3100": d(-300), "3200": d(-500), "4100": d(-80), "6100": d(5)}
    h = c.cocokkan_saldo(c.baca_tb(TB), date(2026, 2, 28), AKUN, saldo, ["3300"])
    assert h["matched"] == 6 and h["differences"] == []
    h = c.cocokkan_saldo(c.baca_tb(TB), date(2026, 2, 28), AKUN, {**saldo, "2101": d(-200)}, ["3300"])
    assert [(x["code"], x["file"], x["app"]) for x in h["differences"]] == [("2101", 205, 200)]
    assert c.cocokkan_saldo(c.baca_tb(TB), date(2027, 2, 28), AKUN, saldo) is None


def test_coa_dan_nama_sheet():
    a = c.baca_coa([("Account No", "Account Name", "Account Type", "Category"), (1101, "Cash", "Asset", "Current Asset"), (1503, "Acc. Dep", "Contra Asset", "Fixed Asset"), (None, "x", "", "")])
    assert [x["code"] for x in a] == ["1101", "1503"] and c.klasifikasi("Cost") == "COST OF SALES" and c.kepala("ASSET", "Fixed Asset") == "NON-CURRENT ASSET"
    assert c.jenis_sheet("Trial Balance") == "tb" and c.jenis_sheet("COA") == "coa" and c.jenis_sheet("GL") is None


def test_tb_judul_bulan_di_baris_atas_dan_salah_ketik():
    """Bentuk NBM: bulan di atas judul kolom, "YTD 2025" sebagai saldo awal, tahun dan nama bulan ada yang salah tulis."""
    def blok(judul, tgl):
        return (judul, None, None, "ADJ", None, None), ("DEBIT", "CREDIT", f"ENDING GL {tgl}", "DEBIT", "CREDIT", f"ENDING AFTER ADJ {tgl}")
    b = [blok("JUNI 2026", "31/06/2026"), blok("JULI 2024", "31/07/2026"), blok("SEPTEMBER 2026", "31/08/2026"), blok(date(2026, 9, 1), "31/09/2026"), blok("OKTOBER 2026", "31/01/2026")]
    t = c.baca_tb([(None,) * 3 + tuple(x for a, _ in b for x in a), ("NO ACCOUNT", "ACCOUNT", "YTD 2025") + tuple(x for _, k in b for x in k),
                   ("1-10001", "Kas", 100) + tuple(v for i in range(1, 6) for v in (0, 0, 0, 0, 0, 100 + i))])
    assert t["months"] == ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10"] and t["opening_label"] == "YTD 2025" and t["opening_year"] == 2025
    assert t["rows"][0]["opening"] == 100 and t["rows"][0]["closing"] == [101, 102, 103, 104, 105]


def test_coa_tanpa_tipe_memakai_kategori():
    a = c.baca_coa([("AccountNumber", "*AccountName", "CategoryName-Ori", "*CategoryNumber"), ("1-10001", "Kas", "Cash & Bank", 3), ("1-10751", "Akum. Peny.", "Depreciation & Amortization", 7),
                    ("2-20100", "Hutang", "Accounts Payable (A/P)", 8), ("3-30000", "Modal", "Share Capital", 12), ("5-50000", "HPP", "Cost of Sales", 15), ("7-70000", "Bunga", "Other Income", 14)])
    assert [c.klasifikasi(x["type"]) for x in a] == ["ASSET", "ASSET", "LIABILITY", "EQUITY", "COST OF SALES", "OTHER INCOME"]


def test_kode_lama_tanpa_pemisah():
    """COA hasil konversi menyimpan kode lama tanpa strip (1-10006 -> 110006); acc_no akun lain bisa kebetulan sama dan tidak boleh dipakai."""
    from db_client import cari_akun_kode_lama
    daftar = [dict(acc_no="110001", code="110001", name="Kas"), dict(acc_no="110002", code="110004", name="Kas Kecil"), dict(acc_no="110099", code="110002", name="Setoran Dalam Perjalanan"),
              dict(acc_no="120016", code="110007", name="BCA # 1350838208"), dict(acc_no="120025", code="110014", name="BCA # 1350838208"), dict(acc_no="5", code="77-1", name="A"), dict(acc_no="6", code="771", name="B")]
    h = cari_akun_kode_lama(daftar, [("1-10001", "KAS"), ("1-10002", "Setoran Dalam Perjalanan"), ("1-10007", "BCA # 1350838208"), ("1-10004", "Hutang Bank"), ("7-71", "A"), ("7.7.1", "A"), ("9-1", "x")])
    assert {k: (a["acc_no"], y) for k, (a, y) in h.items()} == {"1-10001": ("110001", True), "1-10002": ("110099", True), "1-10007": ("120016", True), "1-10004": ("110002", False)}


def test_dua_akun_laba_berjalan():
    rows = [("Account No", "Account Name", "Beginning Balance", "Jan 2026"), ("1", "Kas", 100, 100), ("3", "Laba Ditahan", 60, 60), ("4", "Current Period Earnings", 40, 40)]
    akun = {"1": dict(acc_no="1", name="Kas", klas="ASSET"), "3": dict(acc_no="3", name="LD", klas="EQUITY"), "4": dict(acc_no="4", name="CPE", klas="EQUITY")}
    h = c.saldo_awal(c.baca_tb(rows), akun, ["99", "4"], "3")
    assert [(l["acc_no"], l["net"]) for l in h["lines"]] == [("1", 100.0), ("3", -100.0)] and h["moved"] == 40.0


def test_coa_tanpa_kolom_jenis_dibaca_dari_nomor_dan_tb():
    rows = [("ACCOUNT NO.", "ACCOUNT NAME", "NOTES TO TAX"), ("1-10015", "CROSS VERSE", "CASH AND BANKS"), ("2-20101", "LOAN", "LOAN"), ("3-30101", "CAPITAL", "CAPITAL"), ("4-40101", "PROJECT INCOME", "TOTAL SALES"),
            ("5-50102", "PROJECT EXPENSES", "COST OF GOOD SALES"), ("5-50105", "OWNER EXPENSES", "COST OF GOOD SALES"), ("6-60106", "PAYROLL", "PAYROLL"), ("7-70101", "INTEREST INCOME", ""), ("8-80101", "BANK CHARGES", ""), ("8-80104", "OTHER INCOME", "")]
    a = c.baca_coa(rows)
    k = lambda: {x["code"]: x["classification"] for x in a}  # noqa: E731
    assert k()["5-50105"] == "COST OF SALES" and k()["8-80104"] == "OTHER INCOME" and all(x["guessed"] for x in a) and a[0]["category"] == "CASH AND BANKS"
    tb = c.baca_tb([("NO ACCOUNT", "ACCOUNT", "YTD 2025", "ENDING 31/01/2026"), ("5-50102", "PROJECT EXPENSES", 0, 5), (None, "TOTAL COGS", 0, 5), ("6-60106", "PAYROLL", 0, 5), (None, "OPERATING PROFIT (LOSS)", 0, 5),
                    ("7-70101", "INTEREST INCOME", 0, 1), ("5-50105", "OWNER EXPENSES", 0, 9), ("8-80101", "BANK CHARGES", 0, 1), (None, "NET PROFIT", 0, 1)])
    c.sesuaikan_dengan_tb(a, tb)
    assert k()["5-50105"] == "OTHER EXPENSE" and k()["5-50102"] == "COST OF SALES" and k()["6-60106"] == "EXPENSE"
    # nomor yang tidak mengikuti susunan 1 = aset, 2 = utang, ... tidak ditebak
    assert c.baca_coa([("Account No", "Account Name"), (100, "Cash"), (110, "Sales")]) is None
    assert c.kepala("ASSET", "LONG TERM INVESTMENT") == c.kepala("ASSET", "ACCUM. DEPRE") == "NON-CURRENT ASSET"


def test_kelompok_baris_laporan_akun_baru():
    from modules.financial_statements import coa_guess as g
    k = lambda klas, nama, kode=None, kepala=None: g.kelompok(klas, nama, kode or g.tebak(dict(account_classification=klas, account_name=nama, acc_no="1")), kepala)  # noqa: E731
    assert k("ASSET", "OCBC UBD 1092 IDR") == "CASH & CASH EQUIVALENTS" and k("ASSET", "SHAREHOLDERS RECEIVABLES") == "RELATED PARTY RECEIVABLES" and k("ASSET", "ACCUM. DEPRE") == "ACCUMULATED DEPRECIATION"
    assert k("ASSET", "PREPAID INCOME TAX ART. 25") == "INCOME TAX RECEIVABLE" and k("ASSET", "Lainnya", kepala="NON-CURRENT ASSET") == "OTHER NON-CURRENT ASSETS" and k("LIABILITY", "LOAN") == "BORROWINGS"
    assert k("OTHER EXPENSE", "INTEREST TAX EXPENSE") == "OTHER EXPENSE" and k("OTHER INCOME", "INTEREST INCOME") == "INTEREST INCOME" and k("EQUITY", "INCOME SUMMARY") == "CURRENT PERIOD EARNINGS"


def test_coa_jenis_di_kolom_tanpa_judul():
    rows = [("COA ", "KETERANGAN", "BS/IS", "English", "LB/LPK", "klasifikasi CF", None), (113993, "Bank Permata", "BS", "x", "Kas dan Setara Kas", "Kas", "ASET"), (182001, "Akumulasi Aktiva tetap", "BS", "x", "Akumulasi Penyusutan", "Non Kas", "ASET"),
            (221001, "Hutang usaha", "BS", "x", "Utang Usaha", "Operasi", "UTANG"), (311001, "Setoran modal", "BS", "x", "Modal Saham", "Pendanaan", "EKUITAS"), (411001, "Pendapatan Jasa", "IS", "x", "Pendapatan Jasa", "Operasi", "PENDAPATAN"),
            (431001, "Jasa Giro", "IS", "x", "Pendapatan Bunga", "Operasi", "PENDAPATAN"), (511001, "Biaya bunga pinjaman", "IS", "x", "Beban Bunga", "Operasi", "BEBAN"), (701001, "Biaya Gaji Karyawan", "IS", "x", "Beban Operasional", "Operasi", "BEBAN"),
            (821001, "Beban Pajak Penghasilan", "IS", "x", "Beban Pajak Penghasilan", "Operasi", "BEBAN")]
    k = {x["code"]: x["classification"] for x in c.baca_coa(rows)}
    assert k == {"113993": "ASSET", "182001": "ASSET", "221001": "LIABILITY", "311001": "EQUITY", "411001": "REVENUE", "431001": "OTHER INCOME", "511001": "OTHER EXPENSE", "701001": "EXPENSE", "821001": "INCOME TAX"}
    assert c.kepala("ASSET", "Akumulasi Penyusutan") == "NON-CURRENT ASSET"


def _palsu(monkeypatch, rows):
    import db_client as d

    class S:
        __enter__ = lambda x: x
        __exit__ = lambda *a: None
        query = filter = lambda x, *a: x
        all = lambda x: rows
    monkeypatch.setattr(d, "SessionLocal", S)
    return d


def test_nomor_sama_nama_lain_bukan_akun_yang_sama(monkeypatch):
    rows = [("140001", None, "Advances and Down Payments"), ("140005", "150010", "Persediaan"), ("140008", "140014", "Piutang - AAD"), ("110001", "112000", "Cash on Hand"), ("110002", None, "Petty Cash")]
    d = _palsu(monkeypatch, rows)
    file = {"140001": "Piutang - ASF", "140005": "Piutang - AAF", "140014": "Nama apa pun", "110002": "PETTY CASH", "112000": "Kas", "999": "Tidak ada"}
    assert d.bentrok_kode_nama("k", file) == {"140001": {"acc_no": "140001", "name": "Advances and Down Payments"}, "140005": {"acc_no": "140005", "name": "Persediaan"}}
    # company yang seluruhnya memakai nomor ZAFEB, dan file tanpa nama akun, tidak pernah ditahan
    d = _palsu(monkeypatch, [(a, None, n) for a, _, n in rows])
    assert d.bentrok_kode_nama("k", file) == {}
    d = _palsu(monkeypatch, rows)
    assert d.bentrok_kode_nama("k", {"140001": ""}) == {}
    assert d.je_akun_bermasalah([{"account_code": "140001", "code_conflict": True}], {"140001": {"acc_no": "140001", "aktif": True}}) == {"140001": "conflict"}


def test_saran_jenis_akun_hanya_kalau_jelas_bertentangan():
    from modules.transactions import je_companion_v1 as v
    app = {"1": ("ASSET", "TRADE RECEIVABLES"), "2": ("ASSET", "ALLOWANCE FOR CREDIT LOSSES"), "3": ("LIABILITY", "TRADE PAYABLES"), "4": ("EQUITY", "ADDITIONAL PAID-IN CAPITAL"), "5": ("COST OF SALES", "PURCHASE RETURN"),
           "6": ("EXPENSE", "SELLING EXPENSES"), "7": ("ASSET", "OTHER CURRENT ASSETS"), "8": ("LIABILITY", "DEFERRED TAX LIABILITY"),
           "9": ("OTHER INCOME", "INTEREST INCOME"), "10": ("INCOME TAX", "INCOME TAX EXPENSE")}
    file = [("1", "Prepaid Expenses", "ASSET"), ("2", "Cadangan Kerugian Piutang", "ASSET"), ("3", "Pinjaman - Bank", "LIABILITY"), ("4", "Tambahan Modal Disetor", "EQUITY"), ("5", "Biaya bunga pinjaman", "OTHER EXPENSE"),
            ("6", "Biaya Gaji", "EXPENSE"), ("7", "Beban dibayar", "EXPENSE"), ("8", "Hutang pajak tangguhan", "LIABILITY"),
            ("9", "Interest Income (Bank Interest)", "REVENUE"), ("10", "Income Tax Expense", "EXPENSE")]   # jenis di file lebih umum: tidak disarankan
    per_acc = {k: dict(acc_no=k, name=n, klas=app[k][0], sub=app[k][1], id=k, code=k) for k, n, _ in file}
    coa = {"sheet": "COA", "accounts": [dict(code=k, name=n, type="", category="", classification=j) for k, n, j in file]}
    h = {x["code"]: (x["file_type"], x["file_group"]) for x in v._beda_jenis(coa, per_acc, per_acc)["rows"]}
    assert h == {"1": ("ASSET", "PREPAYMENTS"), "3": ("LIABILITY", "BORROWINGS"), "5": ("OTHER EXPENSE", "INTEREST EXPENSE")}   # neraca <-> laba rugi (7) tidak pernah ditukar
    t = v._tujuan(dict(code="1", name="Aset pajak tangguhan", type="", category=""), "ASSET")
    assert (t["account_head"], t["account_sub"], t["normal_balance"]) == ("NON-CURRENT ASSET", "DEFERRED TAX ASSET", "DEBIT")


def test_nomor_kosong_di_kelompok_yang_sama():
    from modules.transactions import je_companion_v1 as v
    p = {k: dict(acc_no=k, sub=s) for k, s in {"130001": "TRADE RECEIVABLES", "130009": "TRADE RECEIVABLES", "130010": "LAIN"}.items()}
    assert v._nomor_kosong(p, "TRADE RECEIVABLES", "140001") == "130011" and v._nomor_kosong({}, "INVENTORIES", "150001") == "150001-1"
    assert v._nomor_kosong(p, "TRADE RECEIVABLES", "140001", {"130011", "130012"}) == "130013"      # nomor yang dipakai file tidak diambil


def test_coa_tanpa_jenis_dibaca_dari_judul_tb():
    coa = [("NO ACCOUNT", "ACCOUNT"), ("001.110", "Kas"), ("000.120", "Inventaris - Omah"), ("000.210", "Hutang Dagang"), ("AUD-4", "Tambahan Modal Disetor"), ("000.300", "Pendapatan Lain-Lain - Pusat"),
           ("000.310", "Pendapatan Jasa Giro/Bunga"), ("000.350", "Biaya Listrik"), ("AUD-9", "Pajak Atas Bunga"), ("000.700", "Pajak Penghasilan Badan")]
    assert c.baca_coa(coa) is None
    a = c.baca_coa(coa, tanpa_jenis=True)
    tb = c.baca_tb([("NO ACCOUNT", "ACCOUNT", "BEGINNING BALANCE 2025", "BALANCE JANUARI 2026"), ("ASET",), ("ASET LANCAR",), coa[1] + (1, 1), ("ASET TETAP",), coa[2] + (1, 1), ("LIABILITAS DAN EKUITAS",), ("LIABILITAS",), coa[3] + (1, 1),
                    ("EKUITAS",), coa[4] + (1, 1), ("TOTAL LIABILITAS DAN EKUITAS",), ("PENDAPATAN",), *(x + (1, 1) for x in coa[5:7]), ("BEBAN OPERASIONAL",), *(x + (1, 1) for x in coa[7:])])
    assert not c.jenis_dari_judul_tb([dict(x) for x in a], None) and c.jenis_dari_judul_tb(a, tb)
    assert [x["classification"] for x in a] == ["ASSET", "ASSET", "LIABILITY", "EQUITY", "REVENUE", "OTHER INCOME", "EXPENSE", "OTHER EXPENSE", "INCOME TAX"]
    assert a[1]["category"] == "ASET TETAP" and a[0]["category"] == ""
    from modules.financial_statements import coa_guess as g
    assert g.kas("1", "Deposito", "ASSET") and g.kas("1", "Time Deposit - PMT", "ASSET") and not g.kas("1", "Deposit Sewa", "ASSET") and not g.kas("1", "Bunga Deposito", "ASSET")


def test_coa_tanpa_judul_kolom_dan_modal_di_nomor_2():
    a = c.baca_coa([(None, "CHART OF ACCOUNT"), *[(None, 110000 + n, f"Bank {n}") for n in range(15)], (None, 210001, "Hutang Bank"), (None, 230009, "Hutang saham"), (None, 240001, "Laba Tahun Lalu"), (None, 240003, "laba berjalan"),
                    (None, 410000, "Pendapatan Bunga Deposito"), (None, 410005, "Pendapatan Penjualan"), (None, 500002, "Biaya Bunga Pinjaman"), (None, 500016, "Biaya Gaji")])
    assert {x["code"]: x["classification"] for x in a[15:]} == {"210001": "LIABILITY", "230009": "LIABILITY", "240001": "EQUITY", "240003": "EQUITY", "410000": "OTHER INCOME", "410005": "REVENUE", "500002": "OTHER EXPENSE", "500016": "EXPENSE"}


def test_laba_lalu_yang_belum_dipindah_bukan_selisih():
    tb = dict(months=["2026-01"], rows=[dict(code="1", name="Kas", opening=300.0, closing=[350.0]), dict(code="2", name="Laba Tahun Lalu", opening=200.0, closing=[200.0]), dict(code="3", name="laba berjalan", opening=100.0, closing=[150.0])])
    akun = {"1": dict(acc_no="1", name="Kas", klas="ASSET"), "2": dict(acc_no="2", name="Laba Tahun Lalu", klas="EQUITY"), "3": dict(acc_no="3", name="laba berjalan", klas="EQUITY")}
    r = c.cocokkan_saldo(tb, date(2026, 1, 31), akun, {"1": Decimal(350), "2": Decimal(-300)}, ["3"])
    assert r["matched"] == 2 and r["differences"] == []
    assert c.cocokkan_saldo(tb, date(2026, 1, 31), akun, {"1": Decimal(350), "2": Decimal(-290)}, ["3"])["differences"]


def test_kolom_account_code_menang_dari_account():
    import import_package_policy as k
    j = ["NO", "MONTH", "DATE", "JOURNAL ID", "ACCOUNT CODE", "ACCOUNT", "NARRATION", "DESCRIPTION", "DEBIT", "CREDIT"]
    h = k.cocokkan("journal-entry", j)
    assert (h["account"], h["account_name"]) == ("ACCOUNT CODE", "ACCOUNT")
    assert k.cocokkan("journal-entry", ["Date", "Account", "Debit", "Credit"])["account"] == "Account"


def test_modal_di_kelompok_liabilities_tetap_ekuitas():
    from modules.transactions import je_companion_v1 as v
    f = lambda n, t: v._jenis({"name": n, "type": t, "category": t, "classification": None})
    for n in ("Owner A Share Capital", "Unpaid Capital", "Retained Earnings", "Current Year Earnings", "Historical Adjustment"):
        assert f(n, "Non-current Liabilities") == "EQUITY", n
    assert f("Loan", "Non-current Liabilities") == "LIABILITY"
    assert f("Income Tax Payable", "Current Liability") == "LIABILITY"
    assert f("Income Tax Expense", "Expense") == "INCOME TAX"
    assert f("Other Tax Expense", "Expense") == "EXPENSE"


def test_tabel_coretan_di_kanan_bukan_judul_kelompok():
    from modules.transactions import je_companion as jc
    kosong = [None] * 3
    rows = [("TRIAL BALANCE",), (None,), ("NO ACCOUNT", "ACCOUNT", "YTD 2025", "JANUARI 2026 BALANCE", "FEBRUARI 2026 BALANCE", *kosong, "Catatan"),
            (None, "Current Assets", None, None, None, *kosong, None), ("1-1000", "Kas", 10, 10, 10, *kosong, None),
            (None, "Trading Income", None, None, None, *kosong, None), ("4-0000", "Sales - cash", 0, 5, 5, *kosong, None),
            (None, None, None, None, None, *kosong, "Beban Gaji"), ("4-0100", "Deli Sales - cash", 0, 5, 5, *kosong, None)]
    tb = jc.baca_tb([tuple(r) for r in rows])
    assert {r["code"]: r["section"] for r in tb["rows"]}["4-0100"] == "Trading Income"


def test_jenis_xero_dikenali():
    from modules.transactions import je_companion as jc
    from modules.transactions.je_companion_v1 import _jenis
    assert [jc.klasifikasi(x) for x in ("Overhead", "Prepayment", "Direct Costs")] == ["EXPENSE", "ASSET", "COST OF SALES"]
    assert _jenis({"name": "Less Accumulated Depreciation - Buildings", "type": "Depreciation"}) == "ASSET"
    assert _jenis({"name": "Depreciation Expense", "type": "Depreciation"}) == "EXPENSE"


def test_kategori_di_daftar_akun_kedua_mengikuti_kodenya():
    from modules.transactions import je_companion as jc
    rows = [("*Code", "*Name", "*Type", None, "Kode Akun", "Nama Akun", "Sub-Kategori"), (2100, "Accounts Payable", "Current Liability", None, 1100, "Bank", "Current Assets"),
            (1600, "Land", "Fixed Asset", None, 2100, "Accounts Payable", "Current Liabilities"), (1100, "Bank", "Bank", None, 1600, "Land", "Non-Current Assets")]
    assert {a["code"]: a["category"] for a in jc.baca_coa(rows)} == {"2100": "Current Liabilities", "1600": "Non-Current Assets", "1100": "Current Assets"}
