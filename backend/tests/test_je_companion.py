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
