"""Aturan data ganda (logika murni, tanpa database). Dipakai duplicate_guard.py untuk semua halaman transaksi.

Dua dokumen dianggap data yang sama bila TANGGAL dan NILAINYA sama, dan ada petunjuk bahwa keduanya transaksi yang sama:
  - nomor dokumen luar sama (no. invoice, voucher, referensi), atau nomor itu tertulis di uraian dokumen lainnya; atau
  - pihak / uraiannya sama.
Yang dibandingkan pada dokumen beda halaman adalah DAMPAKNYA (pendapatan, beban, piutang, utang, kas per akun). Karena itu
invoice dan pelunasannya, walau tanggal, nominal, dan customernya sama, BUKAN data ganda: dampaknya berbeda.
Dua dokumen yang masing-masing punya nomor luar yang berbeda juga bukan data ganda.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple

PESAN = "This data is already in the app, so it was not processed."
KODE = "DUPLICATE_DATA"
SEN = Decimal("0.01")
_OTOMATIS = re.compile(r"^[A-Z]{1,6}(-[A-Z]{1,4})?-?\d{4}[-/]?\d{0,2}-?\d{1,6}$", re.I)  # JE-2026-01-00001, CR-2601-0001, ...
_NAMA_FILE = re.compile(r"\.(xlsx?|xlsm|csv|txt|pdf|tsv)$", re.I)
_UMUM = {"na", "none", "nil", "opex", "expense", "income", "transfer", "manual", "import", "cash", "bca", "bni"}


def rapi(v: Any) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(v or "").casefold()))


def nomor(v: Any) -> str:
    """Nomor dokumen tanpa tanda baca. Kosong bila bukan nomor (tidak ada angka) atau terlalu pendek untuk dijadikan bukti."""
    s = str(v or "").strip()
    if not s or _NAMA_FILE.search(s):
        return ""
    s = re.sub(r"[^a-z0-9]+", "", s.casefold())
    return s if len(s) >= 3 and re.search(r"\d", s) and s not in _UMUM else ""


def uang(v: Any) -> Decimal:
    return Decimal(str(v or 0)).quantize(SEN)


@dataclass
class Dok:
    module: str
    label: str                                   # "Sales invoice INV-1"
    date: Optional[date]
    number: str = ""                             # nomor di aplikasi
    refs: FrozenSet[str] = frozenset()           # nomor dokumen luar (sudah lewat nomor())
    party: str = ""
    desc: str = ""
    more: str = ""                               # uraian baris
    sig: FrozenSet[Tuple[str, Decimal]] = frozenset()     # nilai per akun: harus persis sama antar dokumen sehalaman
    effects: FrozenSet[Tuple[str, Decimal]] = frozenset()  # dampak: dibandingkan antar halaman
    id: Optional[str] = None
    source: str = ""
    index: int = -1
    _teks: str = field(default="", repr=False)

    @property
    def teks(self) -> str:
        if not self._teks:
            self._teks = f" {rapi(self.party)} {rapi(self.desc)} {rapi(self.more)} "
        return self._teks

    @property
    def own(self) -> str:
        """Nomor dokumennya sendiri, kecuali nomor urut buatan aplikasi (tidak membuktikan apa pun)."""
        return "" if _OTOMATIS.match(self.number.strip()) and self.module != "sales" else nomor(self.number)


def baris(module_lines: Iterable[Tuple[str, Any, Any]], kelas: Dict[str, Tuple[str, str, bool]]) -> Tuple[frozenset, frozenset]:
    """[(akun, debit, kredit)] -> (sig, effects). kelas: akun -> (klasifikasi, kode standar, akun kas?)."""
    net: Dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    daftar = []
    for akun, d, k in module_lines:
        akun = str(akun or "").strip().casefold()
        n = uang(d) - uang(k)
        if n:
            net[akun] += n
            daftar.append((akun, n))
    rev = exp = ar = ap = Decimal(0)
    dampak = set()
    for akun, n in net.items():
        jenis, standar, kas = kelas.get(akun, ("", "", False))
        if kas:
            if n:
                dampak.add((f"cash:{akun}", n))
        elif jenis in ("REVENUE", "OTHER INCOME"):
            rev -= n
        elif jenis in ("EXPENSE", "OTHER EXPENSE", "COST OF SALES"):
            exp += n
        elif standar == "std_asset_current_receivable_trade":
            ar += n
        elif standar == "std_liability_current_payable_trade":
            ap -= n
    dampak |= {(a, n) for a, n in (("revenue", rev), ("expense", exp), ("receivable", ar), ("payable", ap)) if n}
    ke: Dict[Any, int] = defaultdict(int)
    sig = set()
    for akun, n in daftar:  # baris kembar dalam satu jurnal tetap dihitung
        ke[(akun, n)] += 1
        sig.add((f"{akun}#{ke[(akun, n)]}", n))
    return frozenset(sig), frozenset(dampak)


def _tertulis(refs: Iterable[str], lain: Dok) -> bool:
    rapat = lain.teks.replace(" ", "")
    return any(len(r) >= 5 and r in rapat for r in refs)


def sama(a: Dok, b: Dok) -> bool:
    if a.date is None or a.date != b.date:
        return False
    sehalaman = a.module == b.module
    if sehalaman:
        if not a.sig or a.sig != b.sig:
            return False
    elif not (a.effects & b.effects):
        return False
    na, nb = a.refs | ({a.own} if a.own else set()), b.refs | ({b.own} if b.own else set())
    if na & nb:
        return True
    if a.refs and b.refs:
        return False  # nomor dokumennya memang berbeda
    if _tertulis(a.refs, b) or _tertulis(b.refs, a):
        return True
    pa, pb, da, db = rapi(a.party), rapi(b.party), rapi(a.desc), rapi(b.desc)
    if sehalaman:
        if pa != pb and pa and pb:
            return False
        if a.module == "sales":
            return bool(pa) and pa == pb and (da == db or not da or not db)
        return da == db and (a.more == b.more or not a.more or not b.more or rapi(a.more) == rapi(b.more))
    for x, y in ((pa, b), (pb, a)):
        if len(x) >= 4 and f" {x} " in y.teks:
            return True
    return len(da) >= 6 and da == db


def cocokkan(baru: List[Dok], ada: List[Dok]) -> Dict[int, Dok]:
    """{urutan di `baru`: dokumen yang sudah ada}. Satu dokumen lama hanya menutup satu dokumen baru, jadi file berisi tiga
    transaksi kembar sementara di aplikasi baru ada dua tetap meloloskan satu."""
    per_hari: Dict[date, List[Dok]] = defaultdict(list)
    for d in ada:
        if d.date is not None:
            per_hari[d.date].append(d)
    dipakai, hasil = set(), {}
    for i, a in enumerate(baru):
        for b in per_hari.get(a.date, []) if a.date else []:
            if id(b) not in dipakai and sama(a, b):
                dipakai.add(id(b))
                hasil[i] = b
                break
    return hasil


def kalimat(cocok: List[Dok], total: Optional[int] = None) -> str:
    """Catatan penolakan yang tampil ke pengguna."""
    d = cocok[0]
    contoh = d.label + (f" ({d.date:%d %b %Y})" if d.date else "")
    if total is None:
        return f"{PESAN} Same as {contoh}. If this is a different transaction, change its reference or description."
    if total == 1:
        return f"{PESAN} Same as {contoh}."
    lebih = f" and {len(cocok) - 1:,} more" if len(cocok) > 1 else ""
    return f"{PESAN} All {total:,} transactions already exist, for example {contoh}{lebih}."


def catatan_sebagian(n: int) -> str:
    return f" {n:,} already in the app and not processed." if n else ""
