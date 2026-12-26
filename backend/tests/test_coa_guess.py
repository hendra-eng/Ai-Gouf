"""Akun tanpa kode standar: kas, utang, dan dividen harus tetap dikenali."""
from datetime import date

from modules.financial_statements import coa_guess, mapped

COA = [
    {"id": n, "acc_no": n, "account_name": nama, "account_classification": k, "is_active": True}
    for n, nama, k in [
        ("1100", "Cash and Cash Equivalents", "ASSET"), ("1102", "Bank - BCA", "ASSET"), ("1104", "MIT", "ASSET"),
        ("1200", "Accounts Receivable", "ASSET"), ("1304", "Employee Cash Advance", "ASSET"), ("1501", "Office Equipment", "ASSET"),
        ("2101", "Vendor Payable", "LIABILITY"), ("2203", "Dividend Payable", "LIABILITY"), ("3200", "Retained Earnings", "EQUITY"),
        ("4100", "Tour Revenue", "REVENUE"),
    ]
]
ATURAN = [
    {"standard_account_code": p, "cash_flow_category": k, "cash_flow_line": g, "equity_component": e, "note_key": None}
    for p, k, g, e in [
        ("std_asset_current_cash", "CASH", None, None), ("std_asset_current_receivable", "OPERATING", "Receivables", None),
        ("std_liability_current_payable", "OPERATING", "Payables", None), ("std_liability_current_accrued", "OPERATING", "Accrued", None),
        ("std_equity_retained_earnings", "NON_CASH", "Retained earnings adjustments", "retained_earnings"),
    ]
]


def _tebak(nomor):
    awalan = coa_guess.awalan_kas((c["acc_no"], c["account_name"]) for c in COA)
    return coa_guess.tebak(next(c for c in COA if c["acc_no"] == nomor), awalan)


def test_kas_dikenali_dari_nama_dan_kepala_nomor():
    assert _tebak("1102") == "std_asset_current_cash"
    assert _tebak("1104") == "std_asset_current_cash"      # namanya tidak menyebut bank, tapi ada di bawah 1100
    assert _tebak("1304") == "std_asset_current_prepayment"  # ada kata cash, tapi uang muka
    assert _tebak("1501") == "std_asset_noncurrent_ppe"
    assert _tebak("4100") is None


def test_kode_standar_selalu_menang():
    assert coa_guess.tebak({**COA[1], "standard_account_code": "std_asset_current_other"}) is None


def _buku():
    baris = []
    def jurnal(no, tgl, *isi):
        for kode, d, k in isi:
            baris.append({"sumber": "je", "jurnal_id": no, "nomor": no, "tanggal": tgl, "account_code": kode, "account_name": kode, "debit": d, "kredit": k})
    jurnal("J1", date(2026, 1, 5), ("1102", 1000, 0), ("4100", 0, 1000))
    jurnal("J2", date(2026, 2, 5), ("3200", 400, 0), ("2203", 0, 400))   # dividen diumumkan
    jurnal("J3", date(2026, 2, 9), ("2203", 300, 0), ("1102", 0, 300))   # dibayar sebagian
    jurnal("J4", date(2026, 3, 1), ("3200", 50, 0), ("1102", 0, 50))     # koreksi biasa, bukan dividen
    return mapped.Buku(baris, mapped.susun_peta_akun(COA, {}, ATURAN))


def test_dividen_masuk_pendanaan_dan_cocok_dengan_kas():
    dari, sampai = date(2026, 1, 1), date(2026, 3, 31)
    tidak, langsung = mapped.susun_arus_kas(_buku(), dari, sampai), mapped.susun_arus_kas_langsung(_buku(), dari, sampai)
    assert tidak["financing"]["total"] == langsung["financing"]["total"] == -300
    assert tidak["operating"]["total"] == langsung["operating"]["total"] == 950
    assert tidak["check"]["reconciled"] and tidak["ending_cash"] == 650


def test_anggaran_dihitung_dari_dasar_dan_pertumbuhan():
    from modules.planning.budget_v1 import rencana
    a = {"base_revenue": 1000, "revenue_growth_pct": 10, "cogs_pct": 20, "base_opex": 500, "opex_growth_pct": 0, "interest_expense": 80, "tax_rate_pct": 25}
    r = {k: round(v, 2) for k, v in rencana(a).items()}
    assert r["revenue"] == 1100 and r["grossProfit"] == 880 and r["ebitda"] == 380 and r["netProfit"] == 225
    assert round(rencana({**a, "base_opex": 2000})["netProfit"], 2) == -1200   # rugi tidak dikenai pajak
