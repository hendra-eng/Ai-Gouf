"""
modules/financial_statements/coa_guess.py
==========================================
Kode akun standar untuk akun COA yang TIDAK punya `standard_account_code`, ditebak dari nama dan nomor akunnya.

Tanpa kode standar, aplikasi dulu tidak mengenali kas & bank: Cash & Bank Rp 0, Cash Flow nol, form pembayaran tanpa
rekening. Tebakan hanya dipakai kalau kodenya kosong; kode standar dan Statement Mapping klien selalu menang.
Murni Python (tanpa database) supaya bisa diuji.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, Optional, Set

_I = re.I
_AR = r"\ba ?/ ?r\b|^\s*ar\s*(-|$)"      # "A/R - City Ledger", "AR - Transferred to Mandiri"
_BUKAN_KAS = re.compile(_AR + r"|\ba ?/ ?[pe]\b|receivable|piutang|advance|uang muka|kas ?bon|prepa|dibayar di ?muka|loan|pinjaman|interest|\bbunga\b|charge|deposit|jaminan|escrow|tax|pajak", _I)
_KAS = re.compile(
    r"\bcash\b|\bkas\b|\bbank\b|\brekening\b|\bpetty\b|\bcashier\b|\bkasir\b|"
    r"\b(bca|bni|bri|mandiri|bsi|btn|cimb|permata|danamon|bjb|niaga|victoria|ocbc|uob|maybank|panin|bukopin|dbs|jenius|bpd)\b|"
    r"\b(xendit|midtrans|doku|paypal|stripe|gopay|ovo|shopeepay|linkaja|payoneer|wise|e-?wallet)\b", _I)
_DEPOSITO = re.compile(r"\bde[pv]osito\b|\btime deposits?\b", _I)         # simpanan berjangka, bukan uang jaminan ("deposit")
_BUKAN_DEPOSITO = re.compile(r"bunga|interest|pajak|tax|jaminan|receivable|piutang", _I)
_KEPALA_KAS = re.compile(r"\bcash\b|\bkas\b", _I)

_ASET = (
    (re.compile(r"accum\w*\.? (dep|amor)|\bacc\w{0,3}\.? (depr|dep\b|amor)|akum\w*\.? (peny|dep|amor)", _I), "std_asset_noncurrent_ppe_accum_depreciation"),
    (re.compile(r"goodwill|intangible|tak berwujud|trademark|patent|software licen", _I), "std_asset_noncurrent_intangible"),
    (re.compile(r"^\s*(investasi|investment)\b|setoran saham", _I), "std_asset_noncurrent_investment"),
    (re.compile(_AR + r"|receivable|piutang", _I), None),   # dibagi lagi di bawah
    (re.compile(r"inventor|persediaan|\bstock\b|\bstok\b", _I), "std_asset_current_inventory"),
    (re.compile(r"tax(?!i)|pajak|\bppn\b|\bpph\b|\bvat\b", _I), "std_asset_current_tax"),
    (re.compile(r"prepa|dibayar di ?muka|advance|uang muka|kas ?bon", _I), "std_asset_current_prepayment"),
    (re.compile(r"fixed asset|aset tetap|aktiva tetap|equipment|peralatan|perlengkapan kantor|computer|komputer|vehicle|kendaraan|\bmobil\b|"
                r"building|bangunan|\bland\b|\btanah\b|machine|mesin|furniture|perabot|leasehold|renovasi|property, plant|\binventaris\b|\bcip\b|construction in progress|dalam (penyelesaian|pengerjaan|pembangunan)", _I), "std_asset_noncurrent_ppe"),
    (re.compile(r"investment|investasi", _I), "std_asset_noncurrent_investment"),
)
_LIABILITAS = (
    (re.compile(r"lease|liabilitas sewa|sewa pembiayaan", _I), "std_liability_noncurrent_lease"),
    (re.compile(r"long.?term|jangka panjang", _I), "std_liability_noncurrent_borrowing"),
    (re.compile(r"\bloans?\b|borrowing|pinjaman|(hutang|utang) +(bank|bpr|bpd|lpd|koperasi)|bank (loan|debt)|obligasi|overdraft", _I), "std_liability_current_borrowing"),
    (re.compile(r"tax(?!i)|pajak|\bppn\b|\bpph\b|\bvat\b", _I), "std_liability_current_tax"),
    (re.compile(r"\ba ?/ ?e\b|accru|akru|masih harus dibayar|\bymh\b|bpjs|salary|gaji|dividend|dividen", _I), "std_liability_current_accrued"),
    (re.compile(r"deposit|unearned|deferred|diterima di ?muka|uang muka", _I), "std_liability_current_deferred_revenue"),
    (re.compile(r"\ba ?/ ?p ?-? ?trade|(account|trade|vendor|supplier)s? payable|(hutang|utang) (usaha|dagang|vendor|supplier|pemasok)", _I), "std_liability_current_payable_trade"),
    (re.compile(r"\ba ?/ ?p\b|payable|hutang|utang", _I), "std_liability_current_payable"),
)
_EKUITAS = (
    (re.compile(r"current year|tahun berjalan|current period|profit ?/ ?loss|ikhtisar|income summary", _I), "std_equity_current_period_earnings"),
    (re.compile(r"retained|laba tahun lalu|laba ditahan|saldo laba|laba usaha|dicadangkan", _I), "std_equity_retained_earnings"),
    (re.compile(r"dividend|di?e?viden", _I), "std_equity_dividend"),
    (re.compile(r"drawing|prive|penarikan", _I), "std_equity_owner_drawing"),
    (re.compile(r"additional paid|tambahan modal|agio|premium", _I), "std_equity_additional_paid_in_capital"),
    (re.compile(r"capital|modal", _I), "std_equity_share_capital"),
    (re.compile(r"comprehensive|komprehensif|revaluation|revaluasi", _I), "std_equity_oci"),
)


def akumulasi(nama: Optional[str]) -> bool:
    """Akumulasi penyusutan / amortisasi: akun aset yang saldo normalnya kredit."""
    return bool(_ASET[0][0].search(nama or ""))


# Kelompok baris laporan (account_sub) untuk akun yang ditambahkan dari file. Tulisannya sama dengan COA standar ZAFEB, supaya
# baris di Balance Sheet dan Profit & Loss sama untuk semua perusahaan. Urutan = prioritas, dicocokkan ke awal kode standar.
_KELOMPOK = (
    ("std_asset_current_cash", "CASH & CASH EQUIVALENTS"), ("std_asset_current_receivable_related_party", "RELATED PARTY RECEIVABLES"), ("std_asset_current_receivable_trade", "TRADE RECEIVABLES"),
    ("std_asset_current_receivable", "OTHER RECEIVABLES"), ("std_asset_current_inventory", "INVENTORIES"), ("std_asset_current_tax", "INDIRECT TAX RECEIVABLE"), ("std_asset_current_prepayment", "PREPAYMENTS"),
    ("std_asset_noncurrent_ppe_accum", "ACCUMULATED DEPRECIATION"), ("std_asset_noncurrent_ppe", "PROPERTY, PLANT & EQUIPMENT"), ("std_asset_noncurrent_intangible", "INTANGIBLE ASSETS"),
    ("std_asset_noncurrent_investment", "INVESTMENTS"), ("std_liability_noncurrent_lease", "LEASE LIABILITIES"), ("std_liability_noncurrent_borrowing", "BORROWINGS"), ("std_liability_current_borrowing", "BORROWINGS"),
    ("std_liability_current_tax", "TAX PAYABLES"), ("std_liability_current_accrued", "ACCRUED EXPENSES"), ("std_liability_current_deferred_revenue", "CONTRACT LIABILITIES"),
    ("std_liability_current_payable_trade", "TRADE PAYABLES"), ("std_liability_current_payable", "OTHER PAYABLES"), ("std_equity_share_capital", "SHARE CAPITAL"),
    ("std_equity_additional_paid_in_capital", "ADDITIONAL PAID-IN CAPITAL"), ("std_equity_retained_earnings", "RETAINED EARNINGS"), ("std_equity_current_period_earnings", "CURRENT PERIOD EARNINGS"),
    ("std_equity_oci", "OTHER COMPREHENSIVE INCOME"), ("std_equity_owner_drawing", "OWNER DRAWINGS"), ("std_equity_dividend", "OWNER DRAWINGS"), ("std_equity", "OTHER EQUITY"),
)
_PPH = re.compile(r"\bpph\b|income tax|pajak penghasilan", _I)
_TANGGUHAN = re.compile(r"pajak tangguhan|deferred tax", _I)
_KURS = re.compile(r"\bkurs\b|foreign exchange|\bforex\b|\bfx\b", _I)
_BUNGA = re.compile(r"\bbunga\b|\binterest\b|jasa giro", _I)
_PAJAK = re.compile(r"\btax\b|pajak|\bpph\b", _I)
_JUALAN = re.compile(r"marketing|pemasaran|iklan|advert|promo|penjualan|selling", _I)
_POTONGAN = re.compile(r"discount|diskon|potongan|return|retur", _I)


def kelompok(klasifikasi: str, nama: Optional[str], kode: Optional[str], kepala: Optional[str] = None) -> str:
    """account_sub untuk akun baru. `kode` = kode standar (atau tebakannya), `kepala` = CURRENT / NON-CURRENT."""
    klas, nama = (klasifikasi or "").upper(), nama or ""
    if klas in ("ASSET", "LIABILITY", "EQUITY"):
        if _TANGGUHAN.search(nama) and klas != "EQUITY":
            return "DEFERRED TAX ASSET" if klas == "ASSET" else "DEFERRED TAX LIABILITY"
        if (kode or "").startswith("std_asset_current_tax") and _PPH.search(nama):
            return "INCOME TAX RECEIVABLE"
        ketemu = next((g for awal, g in _KELOMPOK if (kode or "").startswith(awal)), None)
        lain = "NON-CURRENT" if (kepala or "").upper().startswith("NON") else "CURRENT"
        return ketemu or f"OTHER {lain} {'ASSETS' if klas == 'ASSET' else 'LIABILITIES'}"
    if klas == "REVENUE":
        return "SALES DEDUCTIONS" if _POTONGAN.search(nama) else "SALES REVENUE"
    if klas == "COST OF SALES":
        return "COST OF SALES"
    if klas == "EXPENSE":
        return "SELLING EXPENSES" if _JUALAN.search(nama) else "GENERAL & ADMINISTRATIVE EXPENSES"
    if klas == "INCOME TAX":
        return "INCOME TAX EXPENSE"
    masuk = klas == "OTHER INCOME"
    if _KURS.search(nama):
        return "FOREIGN EXCHANGE GAIN" if masuk else "FOREIGN EXCHANGE LOSS"
    if _BUNGA.search(nama) and not _PAJAK.search(nama):
        return "INTEREST INCOME" if masuk else "INTEREST EXPENSE"
    return "OTHER INCOME" if masuk else "OTHER EXPENSE"


def awalan_kas(akun: Iterable[Any]) -> Set[str]:
    """Awalan nomor akun di bawah akun kepala kas, mis. '1100 Cash and Cash Equivalents' -> {'11'}, supaya anak akunnya
    (mis. '1104 MIT') ikut dikenali walau namanya tidak menyebut bank. `akun` = pasangan (nomor, nama)."""
    hasil = set()
    for nomor, nama in akun:
        n = re.sub(r"\D", "", str(nomor or ""))
        pendek = n.rstrip("0")
        if len(n) >= 4 and len(n) - len(pendek) >= 2 and len(pendek) >= 2 and _KEPALA_KAS.search(nama or "") and not _BUKAN_KAS.search(nama or ""):
            hasil.add(pendek)
    return hasil


def kas(nomor: Any, nama: Optional[str], klasifikasi: Optional[str], awalan: Iterable[str] = ()) -> bool:
    if (klasifikasi or "").strip().upper() != "ASSET":
        return False
    nama = nama or ""
    if _DEPOSITO.search(nama) and not _BUKAN_DEPOSITO.search(nama):
        return True
    if _BUKAN_KAS.search(nama):
        return False
    n = re.sub(r"\D", "", str(nomor or ""))
    return bool(_KAS.search(nama)) or any(n.startswith(a) for a in awalan)


def tebak(c: Dict[str, Any], awalan: Iterable[str] = ()) -> Optional[str]:
    """Kode standar tebakan untuk 1 akun; None kalau akunnya sudah punya kode atau bukan akun neraca."""
    if (c.get("standard_account_code") or "").strip():
        return None
    klas, nama = (c.get("account_classification") or "").strip().upper(), c.get("account_name") or ""
    if klas == "ASSET":
        if kas(c.get("acc_no"), nama, klas, awalan):
            return "std_asset_current_cash"
        for pola, kode in _ASET:
            if pola.search(nama):
                if kode:
                    return kode
                if re.search(r"shareholder|pemegang saham|related|afiliasi|istimewa|berelasi|director|direksi", nama, _I):
                    return "std_asset_current_receivable_related_party"
                lain = re.search(r"employee|karyawan|staff|other|lain|tax|pajak|interest|bunga", nama, _I)
                return "std_asset_current_receivable" if lain else "std_asset_current_receivable_trade"
        return "std_asset_current_other"
    if klas == "LIABILITY":
        return next((k for p, k in _LIABILITAS if p.search(nama)), "std_liability_current_other")
    if klas == "EQUITY":
        return next((k for p, k in _EKUITAS if p.search(nama)), "std_equity_other")
    return None
