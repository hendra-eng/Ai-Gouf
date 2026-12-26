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
_BUKAN_KAS = re.compile(r"receivable|piutang|advance|uang muka|kas ?bon|prepa|dibayar di ?muka|loan|pinjaman|interest|bunga|charge|deposit|jaminan|escrow|tax|pajak", _I)
_KAS = re.compile(
    r"\bcash\b|\bkas\b|\bbank\b|\brekening\b|\bpetty\b|\bcashier\b|\bkasir\b|"
    r"\b(bca|bni|bri|mandiri|bsi|btn|cimb|permata|danamon|ocbc|uob|maybank|panin|bukopin|dbs|jenius|bpd)\b|"
    r"\b(xendit|midtrans|doku|paypal|stripe|gopay|ovo|shopeepay|linkaja|payoneer|wise|e-?wallet)\b", _I)
_KEPALA_KAS = re.compile(r"\bcash\b|\bkas\b", _I)

_ASET = (
    (re.compile(r"accum\w*\.? (dep|amor)|akum\w*\.? (peny|dep|amor)", _I), "std_asset_noncurrent_ppe_accum_depreciation"),
    (re.compile(r"goodwill|intangible|tak berwujud|trademark|patent|software licen", _I), "std_asset_noncurrent_intangible"),
    (re.compile(r"receivable|piutang", _I), None),   # dibagi lagi di bawah
    (re.compile(r"inventor|persediaan|\bstock\b|\bstok\b", _I), "std_asset_current_inventory"),
    (re.compile(r"tax|pajak|\bppn\b|\bpph\b|\bvat\b", _I), "std_asset_current_tax"),
    (re.compile(r"prepa|dibayar di ?muka|advance|uang muka|kas ?bon", _I), "std_asset_current_prepayment"),
    (re.compile(r"fixed asset|aset tetap|aktiva tetap|equipment|peralatan|perlengkapan kantor|computer|komputer|vehicle|kendaraan|"
                r"building|bangunan|\bland\b|\btanah\b|machine|mesin|furniture|perabot|leasehold|renovasi|property, plant", _I), "std_asset_noncurrent_ppe"),
    (re.compile(r"investment|investasi", _I), "std_asset_noncurrent_investment"),
)
_LIABILITAS = (
    (re.compile(r"lease|liabilitas sewa|sewa pembiayaan", _I), "std_liability_noncurrent_lease"),
    (re.compile(r"long.?term|jangka panjang", _I), "std_liability_noncurrent_borrowing"),
    (re.compile(r"\bloans?\b|borrowing|pinjaman|(hutang|utang) bank|bank (loan|debt)|obligasi|overdraft", _I), "std_liability_current_borrowing"),
    (re.compile(r"tax|pajak|\bppn\b|\bpph\b|\bvat\b", _I), "std_liability_current_tax"),
    (re.compile(r"accru|akru|masih harus dibayar|\bymh\b|bpjs|salary|gaji|dividend|dividen", _I), "std_liability_current_accrued"),
    (re.compile(r"deposit|unearned|deferred|diterima di ?muka|uang muka", _I), "std_liability_current_deferred_revenue"),
    (re.compile(r"(account|trade|vendor|supplier)s? payable|(hutang|utang) (usaha|dagang|vendor|supplier|pemasok)", _I), "std_liability_current_payable_trade"),
    (re.compile(r"payable|hutang|utang", _I), "std_liability_current_payable"),
)
_EKUITAS = (
    (re.compile(r"current year|tahun berjalan|current period|profit ?/ ?loss|ikhtisar", _I), "std_equity_current_period_earnings"),
    (re.compile(r"retained|laba ditahan|saldo laba", _I), "std_equity_retained_earnings"),
    (re.compile(r"dividend|dividen", _I), "std_equity_dividend"),
    (re.compile(r"drawing|prive|penarikan", _I), "std_equity_owner_drawing"),
    (re.compile(r"additional paid|agio|premium", _I), "std_equity_additional_paid_in_capital"),
    (re.compile(r"capital|modal", _I), "std_equity_share_capital"),
    (re.compile(r"comprehensive|komprehensif|revaluation|revaluasi", _I), "std_equity_oci"),
)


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
                if re.search(r"shareholder|pemegang saham|related|afiliasi|director|direksi", nama, _I):
                    return "std_asset_current_receivable_related_party"
                lain = re.search(r"employee|karyawan|staff|other|lain|tax|pajak|interest|bunga", nama, _I)
                return "std_asset_current_receivable" if lain else "std_asset_current_receivable_trade"
        return "std_asset_current_other"
    if klas == "LIABILITY":
        return next((k for p, k in _LIABILITAS if p.search(nama)), "std_liability_current_other")
    if klas == "EQUITY":
        return next((k for p, k in _EKUITAS if p.search(nama)), "std_equity_other")
    return None
