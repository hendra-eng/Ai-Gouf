"""
modules/financial_statements/psak118_reports.py
=================================================
Bagian halaman PSAK 118 di luar laba rugi dan arus kas: kolom per bulan, penghasilan komprehensif lain, posisi keuangan, rekonsiliasi
transisi, dan akun yang isinya campuran. Murni Python, tanpa DB. Aturan kategorinya di psak118_core.py.
"""

from __future__ import annotations

import calendar
import re
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import mapped, psak118_core as pc
from .psak118_core import Hitung, Periode, _re

MAKS_BULAN = 24


def _r(v: float) -> float:
    return round(v, 2) + 0.0


# ============================================================
# PER BULAN
# ============================================================

def daftar_bulan(p: Periode) -> List[Periode]:
    hasil, (t, b) = [], (p[0].year, p[0].month)
    while (t, b) <= (p[1].year, p[1].month):
        hasil.append((max(p[0], date(t, b, 1)), min(p[1], date(t, b, calendar.monthrange(t, b)[1]))))
        t, b = (t + 1, 1) if b == 12 else (t, b + 1)
    return hasil


def per_bulan(h: Hitung, kini: Periode, sifat: bool = False) -> Optional[Dict[str, Any]]:
    """{columns: ['2026-01', ...], rows: baris laporan dengan `months` di setiap baris dan akun, opdai: [...]}.
    None kalau periodenya hanya 1 bulan atau lebih dari 24 bulan."""
    bulan = daftar_bulan(kini)
    if not 1 < len(bulan) <= MAKS_BULAN:
        return None
    # Akun yang jumlah setahunnya nol tetapi bergerak di tengah tahun tetap harus punya baris, supaya kolom bulannya menjumlah.
    gerak = {k for k, _ in h.buku.akun("PL") if any(abs(pc.nilai_akun(h.buku, k, b) or 0.0) >= 0.005 for b in bulan)}
    total = pc.susun_laba_rugi(h, kini, None, sifat, gerak)
    tiap = [pc.susun_laba_rugi(h, b, None, sifat) for b in bulan]
    nilai = [{r["key"]: r["amount"] for r in x["rows"] if r["type"] != "category"} for x in tiap]
    akun = [{(r["key"], a["code"]): a["amount"] for r in x["rows"] if r["type"] == "line" for a in r["accounts"]} for x in tiap]
    rows = []
    for r in total["rows"]:
        if r["type"] == "category":
            rows.append(r)
        elif r["type"] == "sum":
            rows.append({**r, "months": [_r(sum(x.get(k, 0.0) for k in r["of"])) for x in nilai]})
        elif r["type"] == "subtotal":
            rows.append({**r, "months": [x["summary"][r["key"]]["amount"] for x in tiap]})
        else:
            daftar = [{**a, "months": [x.get((r["key"], a["code"]), 0.0) for x in akun]} for a in r["accounts"]]
            rows.append({**r, "months": [x.get(r["key"], 0.0) for x in nilai], "accounts": [a for a in daftar if a["amount"] or any(a["months"])]})
    rows = [r for r in rows if r["type"] != "line" or r["accounts"]]
    return {"columns": [b[0].strftime("%Y-%m") for b in bulan], "rows": rows, "opdai": {"amount": total["summary"]["opdai"]["amount"], "months": [x["summary"]["opdai"]["amount"] for x in tiap]}}


# ============================================================
# PENGHASILAN KOMPREHENSIF LAIN (par. 86-88)
# ============================================================

_OCI_TETAP = _re(r"revaluasi|revaluation|aktuari|actuarial|imbalan (pasca)?kerja|program (imbalan|pensiun)|defined benefit|pengukuran kembali|remeasurement|ekuitas|saham|equity instrument")
_OCI_REKLAS = _re(r"penjabaran|translation|lindung nilai|hedg|instrumen utang|obligasi|debt instrument")


def susun_komprehensif(buku: mapped.Buku, kini: Periode, banding: Optional[Periode], laba: Dict[str, Any]) -> Dict[str, Any]:
    """Penghasilan komprehensif lain dibaca dari mutasi akun ekuitas berkomponen OCI. Nilai + menambah ekuitas. Saldo awal pembukuan bukan
    penghasilan periode, jadi tidak ikut. Kelompok yang tidak terbaca dari namanya ditandai `review`."""
    def gerak(kode: str, p: Optional[Periode]) -> Optional[float]:
        if p is None:
            return None
        awal = sum(isi.get(kode, 0.0) for tgl, _, isi in buku.saldo_pembuka if p[0] <= tgl <= p[1])
        return _r(-(buku.mutasi(kode, *p) - awal))
    grup = {k: {"key": k, "label": en, "label_id": i, "accounts": []} for k, en, i in (
        ("not_reclassified", "Items that will not be reclassified to profit or loss", "Pos yang tidak akan direklasifikasi ke laba rugi"),
        ("reclassified", "Items that may be reclassified to profit or loss", "Pos yang dapat direklasifikasi ke laba rugi"))}
    for kode, info in buku.akun("BS"):
        if info["section"] != "equity" or info["equity_component"] != "oci":
            continue
        a, b = gerak(kode, kini), gerak(kode, banding)
        if mapped._nol(a, b):
            continue
        nama = info["name"] or ""
        reklas = bool(_OCI_REKLAS.search(nama))
        grup["reclassified" if reklas else "not_reclassified"]["accounts"].append({"code": kode, "name": nama, "amount": a, "compare": b, "review": not reklas and not _OCI_TETAP.search(nama)})
    ada = banding is not None
    for g in grup.values():
        g["amount"], g["compare"] = pc._jumlah(g["accounts"], "amount"), pc._jumlah(g["accounts"], "compare") if ada else None
    oci = {"amount": _r(sum(g["amount"] for g in grup.values())), "compare": _r(sum(g["compare"] for g in grup.values())) if ada else None}
    return {"groups": [g for g in grup.values() if g["accounts"]], "oci": oci,
            "total": {"amount": _r(laba["amount"] + oci["amount"]), "compare": _r((laba["compare"] or 0.0) + oci["compare"]) if ada else None}}


# ============================================================
# POSISI KEUANGAN (par. 103)
# ============================================================

_GOODWILL = _re(r"goodwill")
_TAKBERWUJUD = _re(r"takberwujud|tidak berwujud|intangible|hak cipta|paten|merek|trademark|lisensi|licen[cs]e|perangkat lunak|software|franchise|waralaba|website|amortisasi|amorti[sz]ation")
_HAK_GUNA = _re(r"hak guna|hak-guna|right.of.use|sewa guna|\brou\b")
_ASOSIASI = _re(r"asosiasi|associate|ventura bersama|joint venture|entitas anak|anak perusahaan|subsidiar")
_BIOLOGIS = _re(r"aset biologis|biological|hewan ternak|tanaman produktif")
_DIJUAL = _re(r"dimiliki untuk dijual|held for sale")
_PAJAK_BADAN = _re(r"pajak penghasilan|income tax|pph (pasal )?(22|23|25|28|29|badan)|pajak kini|current tax|lebih bayar pph")
_PAJAK_TANGGUHAN = _re(r"pajak tangguhan|deferred tax")
_SEWA = _re(r"liabilitas sewa|lease|leasing|sewa guna|(hutang|utang) sewa")
_PROVISI = _re(r"provisi|provision")
_IMBALAN = _re(r"imbalan (pasca)?kerja|pensiun|pension|employee benefit|pesangon")

# (kunci, Inggris, Indonesia, sebelum PSAK 118 disajikan di baris mana kalau berbeda)
_BARIS_POSISI: Dict[str, List[Tuple[str, str, str]]] = {
    "current_assets": [("cash", "Cash and cash equivalents", "Kas dan setara kas"), ("trade_receivables", "Trade and other receivables", "Piutang usaha dan piutang lain"),
                       ("financial_assets", "Other financial assets", "Aset keuangan lain"), ("inventories", "Inventories", "Persediaan"), ("current_tax", "Current tax assets", "Aset pajak kini"),
                       ("prepaid_tax", "Other prepaid taxes", "Pajak lain dibayar di muka"), ("prepayments", "Prepayments and advances", "Biaya dibayar di muka dan uang muka"),
                       ("held_for_sale", "Assets held for sale", "Aset dimiliki untuk dijual"), ("other", "Other current assets", "Aset lancar lain")],
    "non_current_assets": [("ppe", "Property, plant and equipment", "Aset tetap"), ("rou", "Right-of-use assets", "Aset hak guna"), ("investment_property", "Investment property", "Properti investasi"),
                           ("goodwill", "Goodwill", "Goodwill"), ("intangible", "Intangible assets", "Aset takberwujud"), ("biological", "Biological assets", "Aset biologis"),
                           ("associates", "Investments in associates and joint ventures", "Investasi pada entitas asosiasi dan ventura bersama"), ("financial_assets", "Other financial assets", "Aset keuangan lain"),
                           ("deferred_tax", "Deferred tax assets", "Aset pajak tangguhan"), ("other", "Other non-current assets", "Aset tidak lancar lain")],
    "liabilities": [("trade_payables", "Trade and other payables", "Utang usaha dan utang lain"), ("accrued", "Accrued expenses", "Beban akrual"), ("contract", "Contract liabilities", "Liabilitas kontrak"),
                    ("borrowings", "Borrowings", "Pinjaman"), ("lease", "Lease liabilities", "Liabilitas sewa"), ("current_tax", "Current tax liabilities", "Liabilitas pajak kini"),
                    ("other_tax", "Other taxes payable", "Utang pajak lain"), ("provisions", "Provisions", "Provisi"), ("employee", "Employee benefit obligations", "Liabilitas imbalan kerja"),
                    ("deferred_tax", "Deferred tax liabilities", "Liabilitas pajak tangguhan"), ("other", "Other liabilities", "Liabilitas lain")],
    "equity": [("capital", "Share capital", "Modal saham"), ("premium", "Additional paid-in capital", "Tambahan modal disetor"), ("retained", "Retained earnings", "Saldo laba"),
               ("oci", "Other comprehensive income", "Penghasilan komprehensif lain"), ("drawings", "Owner drawings and dividends", "Prive dan dividen"), ("other", "Other equity", "Ekuitas lain")],
}
_KOMPONEN = {"share_capital": "capital", "additional_paid_in_capital": "premium", "retained_earnings": "retained", "current_year_earnings": "retained", "oci": "oci", "owner_drawings": "drawings"}


def baris_posisi(info: Dict[str, Any], seksi: str) -> str:
    """Kunci baris par. 103 untuk 1 akun neraca. Nama akun dibaca lebih dulu daripada kelompok COA-nya."""
    nama, grup, std = info.get("name") or "", (info.get("line") or "").lower(), (info.get("standard_account_code") or "").lower()
    if seksi == "equity":
        return _KOMPONEN.get(info.get("equity_component") or "", "other")
    if seksi == "current_assets":
        if info.get("cash_flow_category") == "CASH" or "cash" in grup:
            return "cash"
        if _DIJUAL.search(nama):
            return "held_for_sale"
        if "tax" in grup:
            return "current_tax" if "income tax" in grup or _PAJAK_BADAN.search(nama) else "prepaid_tax"
        if "inventor" in grup:
            return "inventories"
        if "receivable" in grup or "allowance for credit" in grup:
            return "trade_receivables"
        if "prepayment" in grup or "advance" in grup:
            return "prepayments"
        return "financial_assets" if "financial" in grup or "investment" in grup else "other"
    if seksi == "non_current_assets":
        for kunci, pola in (("goodwill", _GOODWILL), ("investment_property", pc._PROPERTI_INV), ("rou", _HAK_GUNA), ("deferred_tax", _PAJAK_TANGGUHAN), ("associates", _ASOSIASI), ("biological", _BIOLOGIS)):
            if pola.search(nama):
                return kunci
        if "deferred tax" in grup:
            return "deferred_tax"
        if "intangible" in grup or "intangible" in std or ("property" not in grup and _TAKBERWUJUD.search(nama)):
            return "intangible"
        if "property" in grup or "depreciation" in grup or "impairment" in grup:
            return "ppe"
        return "financial_assets" if "investment" in grup or "financial" in grup else "other"
    if _PAJAK_TANGGUHAN.search(nama) or "deferred tax" in grup:
        return "deferred_tax"
    if "tax" in grup:
        return "current_tax" if _PAJAK_BADAN.search(nama) and not re.search(r"(22|23)\b", nama) else "other_tax"
    if _SEWA.search(nama) or "lease" in grup:
        return "lease"
    if "borrowing" in grup or info.get("cash_flow_category") == "FINANCING":
        return "borrowings"
    if _IMBALAN.search(nama) or "employee benefit" in grup:
        return "employee"
    if _PROVISI.search(nama) or "provision" in grup:
        return "provisions"
    if "contract" in grup or "deferred revenue" in grup:
        return "contract"
    if "accrued" in grup:
        return "accrued"
    return "trade_payables" if "payable" in grup else "other"


def susun_posisi(buku: mapped.Buku, per: date) -> Dict[str, Any]:
    """Posisi keuangan pada `per`, dibandingkan dengan akhir tahun buku sebelumnya. Total selalu sama dengan halaman Balance Sheet."""
    lalu = date(per.year - 1, 12, 31)
    n = mapped.susun_neraca(buku, per, lalu)
    seksi = []
    for x in n["sections"]:
        kunci = x["key"]
        daftar = _BARIS_POSISI["liabilities" if kunci in mapped.SEKSI_LIABILITAS else kunci]
        isi: Dict[str, List[Dict[str, Any]]] = {}
        for l in x["lines"]:
            for a in l["accounts"]:
                info = buku.peta.get(a["code"] or "") or {"name": a["name"], "line": l["label"], "equity_component": a.get("equity_component")}
                isi.setdefault(baris_posisi(info, kunci), []).append({"code": a["code"], "name": a["name"], "amount": a["amount"], "compare": a["compare_amount"] or 0.0})
        baris = [{"key": f"{kunci}:{k}", "label": en, "label_id": idn, "amount": pc._jumlah(isi[k], "amount"), "compare": pc._jumlah(isi[k], "compare"), "accounts": isi[k]} for k, en, idn in daftar if k in isi]
        seksi.append({"key": kunci, "lines": baris, "amount": x["total"], "compare": x["compare_total"] or 0.0})
    t = n["totals"]
    return {"as_of": per.isoformat(), "compare_as_of": lalu.isoformat(), "sections": seksi, "balanced": n["check"]["balanced"],
            "has_compare": any(abs(s["compare"]) >= 0.005 for s in seksi),
            "totals": {k: {"amount": t[k], "compare": t["compare_" + k] or 0.0} for k in ("assets", "liabilities", "equity", "liabilities_and_equity")}}


# ============================================================
# REKONSILIASI TRANSISI (par. C3)
# ============================================================

_SEKSI_ID = {"revenue": "Pendapatan", "cost_of_sales": "Beban pokok penjualan", "operating_expenses": "Beban operasional", "other_income": "Pendapatan lain-lain", "other_expense": "Beban lain-lain", "income_tax": "Pajak penghasilan"}


def rekonsiliasi(h: Hitung, p: Periode, sifat: bool = False) -> List[Dict[str, Any]]:
    """Tiap baris di Profit & Loss lama -> baris barunya di PSAK 118. Jumlah kedua sisi selalu sama."""
    lama: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for kode, info in h.buku.akun("PL"):
        for k, v, _ in h.pasangan(kode, p, None):
            if abs(v) < 0.005:
                continue
            blok, en, idn = pc._tempat(info, k, sifat)
            b = lama.setdefault((info["section"], info["line"]), {"section": info["section"], "label": info["line"], "label_id": pc._BARIS_ID.get(info["line"], info["line"]), "amount": 0.0, "to": {}})
            b["amount"] = _r(b["amount"] + v)
            t = b["to"].setdefault((blok, en), {"category": k["category"], "label": en, "label_id": idn, "amount": 0.0, "accounts": [], "moved": (k["category"] == "operating") != (info["section"] in pc._BAGIAN_OPERASI_LAMA)})
            t["amount"] = _r(t["amount"] + v)
            t["accounts"].append({"code": kode, "name": info["name"], "amount": v})
    urut = [k for k, _ in mapped.SEKSI_LABA_RUGI]
    nama = dict(mapped.SEKSI_LABA_RUGI)
    hasil = [{**b, "section_label": nama[b["section"]], "section_label_id": _SEKSI_ID[b["section"]], "to": sorted(b["to"].values(), key=lambda t: -abs(t["amount"]))} for b in lama.values()]
    return sorted(hasil, key=lambda b: urut.index(b["section"]))


# ============================================================
# AKUN CAMPURAN
# ============================================================

# Dibaca basis data (POSIX) dan Python, jadi hanya memakai pola yang berarti sama di keduanya.
POLA_BUNGA = r"bunga (bank|pinjaman|kredit|deposito|leasing|kpr|hutang|utang|tabungan)|beban bunga|biaya bunga (bank|pinjaman)|jasa giro|pendapatan bunga|interest (expense|income|on)|provisi (kredit|pinjaman|bank)"
POLA_BUKAN = r"pajak|pph|tax|dekor|karangan|florist|segar|taman"
POLA_BANK = r"(biaya|beban) (adm|transfer)|admin(istrasi)? bank|bank charge|materai"


def akun_campuran(h: Hitung, temuan: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`temuan` = [{code, kind: interest | bank_charge, count, amount, sample}] dari keterangan jurnal. Yang dilaporkan hanya yang kategorinya
    benar-benar berbeda: bunga di dalam akun operasi, atau biaya bank di dalam akun investasi / pendanaan."""
    hasil = []
    for t in temuan:
        k = h.klas.get(t["code"])
        if not k or k["kind"] in ("fx", "customer_interest", "interest_income", "borrowing") and t["kind"] == "interest":
            continue
        operasi = k["category"] == "operating"
        if operasi == (t["kind"] == "interest"):
            hasil.append({**t, "name": h.buku.peta[t["code"]]["name"], "category": k["category"]})
    return sorted(hasil, key=lambda x: -abs(x["amount"]))
