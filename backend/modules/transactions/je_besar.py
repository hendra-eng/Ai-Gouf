"""Buku kerja Excel yang tidak sanggup atau tidak bisa dibaca je_workbook.py -> jurnal (hanya logika murni, tanpa database).

Dua bentuk yang ditangani:
  xero   "General Ledger Detail" dari Xero: Date | Source | Description | Reference | Debit | Credit | Running Balance. Tidak ada nomor jurnal,
         dan nama akunnya ditulis di kolom tanpa judul atau di baris judul di atas transaksinya. Kode akunnya diambil dari sheet
         "General Ledger Summary" (TB) di file yang sama.
  tabel  Buku besar berkolom tanggal, akun, debit, kredit yang terlalu besar untuk dibaca satu per satu: di atas 50 MB atau 150.000 baris.
         Sheet-nya GL / ADJ seperti biasa, atau satu sheet per bulan bernama 0126, 0226, .. ("Jan 2026", "2026-01" juga dikenali).

Transaksi digabung per hari dan per jenis, karena hanya di tingkat itu debit = kredit bisa dipastikan (Xero), atau karena jumlah jurnal
satu-satunya terlalu banyak (tabel). Kelompok sampai MAKS_RINCI baris tetap ditulis baris demi baris; yang lebih besar dijumlahkan per akun.
Saldo per akun selalu sama dengan isi file: tidak ada baris yang dibuang atau ditebak diam-diam.

Dijalankan di proses terpisah (`baca_terpisah`), supaya halaman lain tetap lancar dan memorinya langsung dikembalikan ke server.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from calendar import monthrange
from collections import Counter, OrderedDict, defaultdict
from datetime import date, datetime, timedelta
from io import BytesIO
from typing import Any, Dict, Iterator, List, Optional, Tuple

try:
    from . import import_package_policy as k
    from . import je_workbook as w
except ImportError:  # dipanggil langsung sebagai skrip atau oleh test tanpa paket
    import import_package_policy as k  # type: ignore
    import je_workbook as w  # type: ignore

MAKS_MB = 300                 # ukuran file
MAKS_BUKA = 3 * 1024 ** 3     # isi .xlsx setelah dibuka
MAKS_BARIS = 3_000_000        # baris transaksi dalam satu file
MAKS_RINCI = 300              # kelompok yang lebih besar dijumlahkan per akun
KEPALA = 25                   # judul kolom dicari di baris-baris pertama ini
BATAS_WAKTU = 1800            # detik
_ZIP = b"PK\x03\x04"

_BULAN = {n: i for i, ns in enumerate((("jan", "januari", "january"), ("feb", "februari", "february"), ("mar", "maret", "march"), ("apr", "april"), ("mei", "may"), ("jun", "juni", "june"),
          ("jul", "juli", "july"), ("ag", "agu", "ags", "agt", "aug", "agustus", "august"), ("sep", "sept", "september"), ("okt", "oct", "oktober", "october"), ("nov", "nop", "november"),
          ("des", "dec", "desember", "december")), 1) for n in ns}


# ------------------------------------------------------------------ nama sheet
def bulan_sheet(nama: str) -> Optional[Tuple[int, int]]:
    """(tahun, bulan) dari nama sheet per bulan: 0126, 01-2026, 2026-01, 202601, "Jan 26", "Januari 2026"."""
    n = " ".join(re.sub(r"[^0-9a-z]+", " ", str(nama or "").casefold()).split())
    for pola, th, bl in ((r"(0[1-9]|1[0-2]) ?(\d\d)", 2, 1), (r"(0?[1-9]|1[0-2]) (20\d\d)", 2, 1), (r"(0[1-9]|1[0-2])(20\d\d)", 2, 1), (r"(20\d\d) ?(0[1-9]|1[0-2])", 1, 2)):
        m = re.fullmatch(pola, n)
        if m:
            t = int(m.group(th))
            return (t if t > 99 else 2000 + t), int(m.group(bl))
    m = re.fullmatch(r"([a-z]+) ?(20\d\d|\d\d)", n)
    if m and m.group(1) in _BULAN:
        t = int(m.group(2))
        return (t if t > 99 else 2000 + t), _BULAN[m.group(1)]
    return None


def sheet_dibaca(nama: List[str]) -> Tuple[List[str], Dict[str, str]]:
    """(sheet yang menjadi jurnal, sheet lain -> alasan). Hanya tahun terakhir; saldo tahun sebelumnya masuk lewat saldo awal."""
    gl = [n for n in nama if w.sheet_jurnal(n)]
    th = {n: w.tahun_sheet(n) for n in gl}
    alasan: Dict[str, str] = {}
    if not any(not w._ADJ.search(n) for n in gl):        # tidak ada buku besar: satu sheet per bulan?
        bulan = {n: b for n in nama if (b := bulan_sheet(n))}
        if len(bulan) >= 2 or bulan and not gl:
            th.update({n: b[0] for n, b in bulan.items()})
            gl += sorted(bulan, key=lambda n: bulan[n])
    ada = [t for t in th.values() if t]
    akhir = max(ada, default=None)
    pakai = []
    for n in gl:
        if th[n] in (None, akhir):
            pakai.append(n)
        else:
            alasan[n] = f"{th[n]} is an earlier year. Its balances come in through the opening balance of {akhir}."
    return pakai, alasan


# ------------------------------------------------------------------ mengenali
def _xlsx(raw: bytes) -> bool:
    if not raw.startswith(_ZIP):
        return False
    try:
        with zipfile.ZipFile(BytesIO(raw)) as z:
            return "xl/workbook.xml" in z.namelist()
    except zipfile.BadZipFile:
        return False


def kenali(raw: bytes) -> Optional[str]:
    """"xero", "tabel" (di atas batas pembaca biasa), atau None = dibaca je_workbook seperti biasa. Cepat: isi sheet belum dibuka."""
    if not _xlsx(raw):
        return None
    tanda = (b"General Ledger Detail", b"Running Balance")
    with zipfile.ZipFile(BytesIO(raw)) as z:
        for x in z.namelist():
            if re.match(r"xl/worksheets/[^/]+\.xml$", x):      # sebagian program menulis teks langsung di sheet, bukan di sharedStrings
                with z.open(x) as f:
                    isi = f.read(64 * 1024)
                if all(t in isi for t in tanda):
                    return "xero"
        ekor, ada = b"", set()
        if "xl/sharedStrings.xml" in z.namelist():
            with z.open("xl/sharedStrings.xml") as f:
                while isi := f.read(4 * 1024 * 1024):
                    isi = ekor + isi
                    ada |= {t for t in tanda if t in isi}
                    if len(ada) == 2:
                        return "xero"
                    ekor = isi[-64:]
    return "tabel" if len(raw) > w.MAKS_MB * 1048576 else None


# ------------------------------------------------------------------ isi sheet
def _buka(raw: bytes):
    import python_calamine
    if len(raw) > MAKS_MB * 1048576:
        raise ValueError(f"Choose a file up to {MAKS_MB} MB.")
    try:
        with zipfile.ZipFile(BytesIO(raw)) as z:
            if sum(x.file_size for x in z.infolist()) > MAKS_BUKA:
                raise ValueError("This workbook is too large to open safely. Split it by year.")
        return python_calamine.CalamineWorkbook.from_filelike(BytesIO(raw))
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("This Excel file could not be opened. Open it in Excel, save it again as .xlsx, then retry.") from e


def _tampak(b: Any) -> List[str]:
    return [s.name for s in b.sheets_metadata if str(s.visible).endswith("Visible") and "Hidden" not in str(s.visible)]


def _baris(b: Any, nama: str) -> Iterator[Tuple[int, List[Any]]]:
    """(nomor baris di Excel, sel). Baris kosong dilewati."""
    sh = b.get_sheet_by_name(nama)
    awal = (sh.start or (0, 0))[0]
    kiri = (sh.start or (0, 0))[1]
    for i, r in enumerate(sh.iter_rows(), awal + 1):
        r = r[:k.MAX_COLS]
        if any(c not in ("", None) for c in r):
            yield i, [""] * kiri + list(r) if kiri else list(r)


_NOL_EXCEL = date(1899, 12, 30)


def _tanggal(v: Any) -> Optional[date]:
    """Tanggal, tanggal yang diketik sebagai teks (27/07/2026), atau nomor tanggal Excel tanpa format (46230)."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, bool) or v in ("", None):
        return None
    if isinstance(v, (int, float)):
        return _NOL_EXCEL + timedelta(days=int(v)) if 36526 <= v <= 73050 else None      # 2000 - 2099
    return w._tanggal(str(v))


def _angka(v: Any) -> float:
    if isinstance(v, bool) or v in ("", None):
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    return float(w._uang(str(v)))        # ValueError bila bukan angka


def _teks(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return " ".join(str(v).split()) if v not in ("", None) else ""


# ------------------------------------------------------------------ bentuk 1: Xero
_XERO = {"date": "date", "source": "source", "description": "description", "reference": "reference", "debit": "debit", "credit": "credit", "account code": "account", "account": "account_name"}
_KODE_DEPAN = re.compile(r"^([0-9A-Z]{1,8}(?:[.\-][0-9A-Z]{1,8})*)\s*-?\s+(?=\S)", re.I)


def _kepala_xero(r: List[Any]) -> Optional[Dict[str, int]]:
    t = [_teks(c).casefold() for c in r]
    if not {"date", "source", "debit", "credit"} <= set(t) or "running balance" not in t:
        return None
    return {_XERO[x]: i for i, x in reversed(list(enumerate(t))) if x in _XERO}


def _kepala_tb_xero(r: List[Any]) -> Optional[Dict[str, int]]:
    t = [_teks(c).casefold() for c in r]
    return {x: t.index(x) for x in ("account", "account code", "net movement", "account type", "debit", "credit") if x in t} if {"account", "account code", "net movement", "account type"} <= set(t) else None


def _nama_bersih(akun: str) -> str:
    m = _KODE_DEPAN.match(akun)
    return akun[m.end():].strip(" -") if m and any(c.isdigit() for c in m.group(1)) else akun


def tb_xero(b: Any, nama: List[str]) -> Dict[str, Dict[str, Any]]:
    """{nama sheet: {"year", "rows": {nama akun: (kode, jenis, mutasi)}}} dari semua sheet "General Ledger Summary"."""
    hasil: Dict[str, Dict[str, Any]] = {}
    for n in nama:
        if not re.match(r"^(tb|trial balance|general ledger summary|gl summary|neraca saldo)\b", n.strip(), re.I):
            continue
        kol, rows, periode = None, OrderedDict(), None
        for i, r in _baris(b, n):
            if kol is None:
                if i > KEPALA:
                    break
                periode = periode or next((re.findall(r"20\d\d", x) for c in r if (x := _teks(c)).lower().startswith("for the period")), None)
                kol = _kepala_tb_xero(r)
                continue
            akun, kode = _teks(r[kol["account"]]), _teks(r[kol["account code"]])
            if not akun or akun.casefold() == "total" or not (kode or _teks(r[kol["account type"]])):
                continue
            rows[akun] = (kode, _teks(r[kol["account type"]]), _angka(r[kol["net movement"]]))
        if rows:
            # Dua akun berkode sama: yang namanya diawali kode lain memakai kode itu.
            sering = Counter(v[0] for v in rows.values())
            for akun, (kode, jenis, x) in rows.items():
                m = _KODE_DEPAN.match(akun)
                depan = m.group(1) if m and any(c.isdigit() for c in m.group(1)) else ""
                if depan and (not kode or sering[kode] > 1 and depan != kode):
                    rows[akun] = (depan, jenis, x)
                elif not kode:
                    rows[akun] = (re.sub(r"[^0-9A-Za-z]+", "-", akun).strip("-").upper()[:50], jenis, x)
            hasil[n] = {"year": w.tahun_sheet(n) or (int(periode[-1]) if periode else None), "rows": rows}
    return hasil


def _kode_xero(tb: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    peta: Dict[str, str] = {}
    for x in sorted(tb.values(), key=lambda x: -(x["year"] or 9999)):
        for akun, v in x["rows"].items():
            peta.setdefault(akun.casefold(), v[0])
    return peta


def _baca_xero(b: Any, sheet: str, peta: Dict[str, str]) -> Iterator[Dict[str, Any]]:
    kol: Optional[Dict[str, int]] = None
    kolom_akun: Optional[int] = None
    judul = ""
    for i, r in _baris(b, sheet):
        if kol is None:
            if i > KEPALA:
                return
            kol = _kepala_xero(r)
            continue
        tgl = _tanggal(r[kol["date"]])
        if tgl is None:
            isi = [_teks(c) for c in r if c not in ("", None)]
            if isi and isinstance(r[kol["date"]], str) and not re.match(r"(total|opening balance|closing balance|net movement)\b", isi[0], re.I) and len([c for c in r if c not in ("", None, 0, 0.0)]) == 1:
                judul = isi[0]                       # "111-00-102 PC Cashier Venue": transaksi di bawahnya milik akun ini
            continue
        d, c = _angka(r[kol["debit"]]), _angka(r[kol["credit"]])
        if kolom_akun is None:                       # nama akun di kolom tanpa judul, di kanan tabel
            kolom_akun = next((j for j in range(len(r) - 1, max(kol.values()), -1) if isinstance(r[j], str) and r[j].strip() and j not in kol.values() and (_teks(r[j]).casefold() in peta or _KODE_DEPAN.match(_teks(r[j])))), -1)
        teks = _teks(r[kolom_akun]) if kolom_akun >= 0 and kolom_akun < len(r) else ""
        nama = teks or (_teks(r[kol["account_name"]]) if "account_name" in kol else "") or judul
        kode = (_teks(r[kol["account"]]) if "account" in kol else "") or peta.get(nama.casefold()) or ((m.group(1) if (m := _KODE_DEPAN.match(nama)) and any(x.isdigit() for x in m.group(1)) else ""))
        ket, ref = _teks(r[kol["description"]]) if "description" in kol else "", _teks(r[kol["reference"]]) if "reference" in kol else ""
        yield dict(row=i, date=tgl, type=_teks(r[kol["source"]]) or "Journal", account=kode, name=_nama_bersih(nama), desc=" - ".join(x for x in (ket, ref) if x), party="", debit=d, credit=c)


# ------------------------------------------------------------------ bentuk 2: tabel biasa
_JENIS = re.compile(r"^(jenis|tipe|type)(_(transaksi|jurnal|transaction|journal)(_jurnal)?)?$|^(transaction|journal)_type$|^(transaction_)?source$|^tipe_transaksi_jurnal$")


def _kepala_tabel(r: List[Any]) -> Optional[Dict[str, int]]:
    """Judul kolom -> posisi, dengan aturan nama kolom yang sama dengan pembaca biasa."""
    nama = [_teks(c) or f"Column {i}" for i, c in enumerate(r)]
    if sum(not x.startswith("Column ") for x in nama) < 4:
        return None
    lihat = Counter()
    unik = []
    for x in nama:                                   # judul yang berulang di kanan tabel (catatan) tidak menimpa kolom utamanya
        lihat[x] += 1
        unik.append(x if lihat[x] == 1 else f"{x} ({lihat[x]})")
    m = k.cocokkan("journal-entry", unik)
    if not {"date", "account", "debit", "credit"} <= set(m):
        return None
    kol = {f: unik.index(h) for f, h in m.items()}
    jenis = next((i for i, x in enumerate(unik) if _JENIS.match(k.p.norm(x))), None)
    if jenis is not None:
        kol["type"] = jenis
    if "account_name" not in kol and kol["account"] + 1 < len(unik) and kol["account"] + 1 not in kol.values():
        kol["account_name"] = kol["account"] + 1
    pihak = next((i for i, x in enumerate(unik) if k.p.norm(x) in ("nama", "name", "lawan_transaksi") and i not in kol.values()), None)
    if "party" not in kol and pihak is not None:
        kol["party"] = pihak
    return kol


def _baca_tabel(b: Any, sheet: str) -> Iterator[Dict[str, Any]]:
    """Baris bernilai satu sheet. Yang tidak bisa dipakai diberi `error`."""
    kol: Optional[Dict[str, int]] = None
    bulan = bulan_sheet(sheet)
    for i, r in _baris(b, sheet):
        if kol is None:
            if i > KEPALA:
                return
            kol = _kepala_tabel(r)
            continue
        ambil = lambda f: r[kol[f]] if f in kol and kol[f] < len(r) else ""  # noqa: E731
        galat = []
        try:
            d, c = _angka(ambil("debit")), _angka(ambil("credit"))
        except ValueError as e:
            d = c = 0.0
            galat.append(f'"{e}" is not a number')
        if not d and not c and not galat:
            continue
        akun, tgl, ket = _teks(ambil("account")), _tanggal(ambil("date")), _teks(ambil("description"))
        if not akun and tgl is None:                  # jumlah / hitungan bantu di bawah tabel
            continue
        if w._REKAP.match(ket.casefold()) and tgl is None:
            continue
        ditebak = False
        if tgl is None and bulan:
            tgl, ditebak = date(bulan[0], bulan[1], monthrange(*bulan)[1]), True
        if tgl is None:
            galat.append("No date")
        if not akun:
            galat.append("No account code")
        if d < 0:
            c, d = c - d, 0.0
        if c < 0:
            d, c = d - c, 0.0
        yield dict(row=i, date=tgl, type=_teks(ambil("type")) or "Journal", account=akun, name=_teks(ambil("account_name")), desc=ket, party=_teks(ambil("party"))[:200], debit=d, credit=c, error=galat or None, guessed_date=ditebak)


# ------------------------------------------------------------------ baris -> jurnal
def _rentang(a: int, b: int) -> str:
    return str(a) if a == b else f"{a}-{b}"


class _Kelompok:
    """Satu hari, satu jenis transaksi. Setelah melewati MAKS_RINCI baris hanya jumlah per akun yang disimpan, supaya hemat memori."""
    __slots__ = ("sheet", "tgl", "jenis", "n", "awal", "akhir", "rinci", "jumlah", "nama", "d", "c", "tebakan")

    def __init__(self, sheet: str, tgl: Optional[date], jenis: str):
        self.sheet, self.tgl, self.jenis, self.n, self.awal, self.akhir = sheet, tgl, jenis, 0, 0, 0
        self.rinci: Optional[List[Dict[str, Any]]] = []
        self.jumlah: "OrderedDict[str, List[float]]" = OrderedDict()
        self.nama: Dict[str, str] = {}
        self.d = self.c = 0.0
        self.tebakan = 0

    def tambah(self, r: Dict[str, Any]) -> None:
        self.n += 1
        self.awal = min(self.awal or r["row"], r["row"])
        self.akhir = max(self.akhir, r["row"])
        self.d += r["debit"]
        self.c += r["credit"]
        x = self.jumlah.setdefault(r["account"], [0.0, 0.0])
        x[0] += r["debit"]
        x[1] += r["credit"]
        if r["name"]:
            self.nama.setdefault(r["account"], r["name"])
        self.tebakan += bool(r.get("guessed_date"))
        if self.rinci is not None:
            self.rinci.append(r)
            if len(self.rinci) > MAKS_RINCI:
                self.rinci = None

    def gabung(self, lain: "_Kelompok") -> None:
        self.n += lain.n
        self.awal, self.akhir = min(self.awal, lain.awal), max(self.akhir, lain.akhir)
        self.d += lain.d
        self.c += lain.c
        for a, v in lain.jumlah.items():
            x = self.jumlah.setdefault(a, [0.0, 0.0])
            x[0] += v[0]
            x[1] += v[1]
        for a, v in lain.nama.items():
            self.nama.setdefault(a, v)
        self.tebakan += lain.tebakan
        self.rinci = self.rinci + lain.rinci if self.rinci is not None and lain.rinci is not None and len(self.rinci) + len(lain.rinci) <= MAKS_RINCI else None
        if lain.jenis.casefold() not in self.jenis.casefold().split(" + "):
            self.jenis = f"{self.jenis} + {lain.jenis}"

    @property
    def selisih(self) -> float:
        return self.d - self.c

    @property
    def wajar(self) -> float:
        """Selisih yang masih pembulatan: satu sen per baris, paling banyak Rp 100."""
        return min(max(0.05, 0.01 * self.n), 100.0)

    @property
    def seimbang(self) -> bool:
        return self.n > 1 and abs(self.selisih) <= self.wajar


def _satukan(kel: List[_Kelompok]) -> List[_Kelompok]:
    """Kelompok yang belum seimbang digabung dengan yang lain di hari yang sama, lalu seluruh hari itu. Debit dan kredit satu transaksi bisa
    ditulis dengan jenis yang berbeda."""
    hasil: List[_Kelompok] = []
    per_hari: "OrderedDict[Any, List[_Kelompok]]" = OrderedDict()
    for x in kel:
        per_hari.setdefault((x.sheet, x.tgl), []).append(x)
    for xs in per_hari.values():
        baik, sisa = [x for x in xs if x.seimbang], [x for x in xs if not x.seimbang]
        if len(sisa) > 1 and abs(sum(x.selisih for x in sisa)) <= sum(x.wajar for x in sisa):
            for x in sisa[1:]:
                sisa[0].gabung(x)
            sisa = sisa[:1]
        hasil += baik + sisa
    return hasil


def _jurnal(x: _Kelompok, adj: bool) -> Dict[str, Any]:
    rinci = x.rinci is not None
    if rinci:
        baris = [dict(account_code=r["account"], account_name=r["name"] or None, description=" - ".join(OrderedDict.fromkeys(t for t in (r["desc"], r["party"]) if t))[:500] or None,
                      debit=round(r["debit"], 2), credit=round(r["credit"], 2), cost_center=None, **({"party": r["party"]} if r["party"] else {})) for r in x.rinci]
        baris = [b for r in baris for b in ([dict(r, credit=0.0), dict(r, debit=0.0)] if r["debit"] and r["credit"] else [r])]
    else:
        ket = f"{x.jenis}, {x.n:,} rows"
        baris = [dict(account_code=a, account_name=x.nama.get(a), description=ket, debit=d_, credit=c_, cost_center=None)
                 for a, (d, c) in sorted(x.jumlah.items()) for d_, c_ in ((round(d, 2), 0.0), (0.0, round(c, 2)))]
    baris = [b for b in baris if b["debit"] or b["credit"]]
    hitung = lambda: round(round(sum(b["debit"] for b in baris), 2) - round(sum(b["credit"] for b in baris), 2), 2)  # noqa: E731
    beda, galat, catatan = hitung(), [], [f"Sheet {x.sheet}, row {_rentang(x.awal, x.akhir)}"]
    if beda and x.seimbang and baris:                 # sisa pembulatan masuk ke baris terbesar
        m = max(baris, key=lambda b: b["debit"] + b["credit"])
        m["debit" if m["debit"] else "credit"] = round(m["debit"] - beda if m["debit"] else m["credit"] + beda, 2)
        if abs(x.selisih) > 0.05:
            catatan.append(f"Debit and credit differ by {abs(x.selisih):.2f} in the file; the largest line was rounded.")
    if not rinci:
        catatan.append(f"Total per account of {x.n:,} rows. The rows are in the file.")
    if x.tebakan:
        catatan.append(f"{x.tebakan:,} rows have no date in the file; the end of the month is used.")
    d, c = round(sum(b["debit"] for b in baris), 2), round(sum(b["credit"] for b in baris), 2)
    if x.tgl is None:
        galat.append(f"No date on row {_rentang(x.awal, x.akhir)}.")
    if any(not b["account_code"] for b in baris):
        galat.append(f"No account code between row {_rentang(x.awal, x.akhir)}.")
    if d != c or not d:
        galat.append(f"Not balanced (Debit {d:,.2f}, Credit {c:,.2f}). Check row {_rentang(x.awal, x.akhir)} on sheet {x.sheet}.")
    kategori = next((n for n, pola in w._KATEGORI if re.search(pola, x.jenis, re.I)), "Other")
    hari = f"{x.tgl:%d %b %Y}" if x.tgl else "no date"
    return dict(je_number="", auto_number=True, entry_date=x.tgl.isoformat() if x.tgl else None, description=f"{x.jenis}, {hari}"[:500], source_type="Import",
                reference=f"{' '.join(x.jenis.split())[:60]} {x.tgl.isoformat() if x.tgl else ''}".strip(), is_adjustment=adj, adjustment_category=kategori if adj else None,
                lines=baris, total_debit=d, total_credit=c, balanced=not galat, errors=galat, month_blank=None, notes=" | ".join(catatan), sheet=x.sheet, first_row=x.awal, how="day")


def baca(raw: bytes, bentuk: str) -> Dict[str, Any]:
    """Bentuk hasilnya sama dengan je_workbook.baca: {"groups", "sheets"}; entry_date berupa teks ISO (lihat `baca_terpisah`)."""
    b = _buka(raw)
    semua, tampak = list(b.sheet_names), set(_tampak(b))
    dipakai, alasan = sheet_dibaca([n for n in semua if n in tampak])
    ringkas = {n: dict(sheet=n, used=False, rows=0, journals=0, problems=0, debit=0.0, credit=0.0,
                       reason="Hidden sheet, left out." if n not in tampak else alasan.get(n) or w.HANYA_GL_ADJ) for n in semua}
    peta = _kode_xero(tb_xero(b, [n for n in semua if n in tampak])) if bentuk == "xero" else {}
    groups: List[Dict[str, Any]] = []
    total = 0
    for n in dipakai:
        kel: "OrderedDict[Any, _Kelompok]" = OrderedDict()
        buruk: List[Dict[str, Any]] = []
        info = ringkas[n]
        isi = _baca_xero(b, n, peta) if bentuk == "xero" else _baca_tabel(b, n)
        for r in isi:
            if not r["debit"] and not r["credit"] and not r.get("error"):
                continue
            total += 1
            if total > MAKS_BARIS:
                raise ValueError(f"This file has more than {MAKS_BARIS:,} transaction rows. Split the file by year.")
            info["rows"] += 1
            info["debit"] += r["debit"]
            info["credit"] += r["credit"]
            if r.get("error") and "is not a number" in r["error"][0]:
                buruk.append(r)
                continue
            kunci = (r["date"], r["type"].casefold())
            if kunci not in kel:
                kel[kunci] = _Kelompok(n, r["date"], r["type"])
            kel[kunci].tambah(r)
        if not info["rows"]:
            info["reason"] = "No journals on this sheet."
            continue
        adj = bool(w._ADJ.search(n.replace("_", " ")))
        hasil = [_jurnal(x, adj or bool(w._ADJ.match(x.jenis))) for x in _satukan(list(kel.values())) if round(x.d, 2) or round(x.c, 2)]
        for r in buruk[:200]:
            hasil.append(dict(_jurnal(_satu(n, r), adj), errors=[f"Row {r['row']}: {g}." for g in r["error"]], balanced=False))
        info.update(used=True, journals=len(hasil), problems=sum(bool(g["errors"]) for g in hasil), debit=round(info["debit"], 2), credit=round(info["credit"], 2),
                    reason=f"{info['rows']:,} rows, grouped into one journal per day and transaction type. The balance of every account stays the same.")
        groups += hasil
    if not groups:
        raise ValueError("No journals were found in this file. A sheet needs a date, account code, debit and credit column.")
    urut = {n: i for i, n in enumerate(semua)}
    groups.sort(key=lambda g: (g["entry_date"] or "9999", urut[g["sheet"]], g["first_row"]))
    w.sidik(groups)
    return {"groups": groups, "sheets": [ringkas[n] for n in semua]}


def _satu(sheet: str, r: Dict[str, Any]) -> _Kelompok:
    x = _Kelompok(sheet, r["date"], r["type"])
    x.tambah(r)
    return x


# ------------------------------------------------------------------ daftar akun dan Trial Balance dari Xero
def pendamping_xero(raw: bytes) -> Optional[Dict[str, Any]]:
    """{"coa", "tb"} seperti je_companion.baca, dari sheet "General Ledger Summary" tiap tahun. Saldo awal = jumlah mutasi semua tahun sebelum
    tahun terakhir; laba rugi tahun-tahun itu masuk ke laba ditahan."""
    b = _buka(raw)
    tampak = set(_tampak(b))
    nama = [n for n in b.sheet_names if n in tampak]
    tb = {n: x for n, x in tb_xero(b, nama).items() if x["year"]}
    if not tb:
        return None
    kini = max(tb, key=lambda n: tb[n]["year"])
    tahun = tb[kini]["year"]
    akhir = None                                      # bulan terakhir yang berisi transaksi
    for n in nama:
        if w.sheet_jurnal(n) and w.tahun_sheet(n) in (None, tahun):
            for r in _baca_xero(b, n, {}):
                if r["date"].year == tahun and (akhir is None or r["date"] > akhir):
                    akhir = r["date"]
    jenis: Dict[str, Tuple[str, str]] = {}
    awal: Dict[str, float] = defaultdict(float)
    mutasi: Dict[str, float] = defaultdict(float)
    for n, x in sorted(tb.items(), key=lambda t: -t[1]["year"]):
        for akun, (kode, tipe, nilai) in x["rows"].items():
            jenis.setdefault(kode, (_nama_bersih(akun), tipe))
            (mutasi if x["year"] == tahun else awal)[kode] += nilai
    lama = sorted(x["year"] for x in tb.values() if x["year"] < tahun)
    lengkap = lama == list(range(tahun - len(lama), tahun))      # ada tahun yang terlewat: saldo awalnya tidak bisa dihitung
    neraca = lambda t: bool(re.search(r"asset|bank|liabilit|equity|prepayment|inventory|receivable|payable", t, re.I))  # noqa: E731
    ada = {v[0] for v in tb[kini]["rows"].values()}
    rows, laba = [], 0.0
    for kode, (nm, tipe) in jenis.items():
        bs = neraca(tipe)
        o = round(awal[kode], 2) if lengkap and lama else 0.0
        if not bs:
            laba += o
            o = 0.0
        if kode in ada or o:
            rows.append(dict(code=kode, name=nm[:255], block=0, heading="", section="", opening=o if lama and lengkap else None, closing=[round(o + mutasi[kode], 2)]))
    if laba := round(laba, 2):                        # laba rugi tahun-tahun lalu. Xero menghitungnya sendiri, jadi akunnya tidak ada di daftar mutasi
        ditahan = next((r for r in rows if re.search(r"retained earnings?|laba ditahan", r["name"], re.I)), None)
        if ditahan is None:
            kode = "960" if "960" not in jenis else "RETAINED"      # 960 = nomor bawaan Xero untuk Retained Earnings
            jenis[kode] = ("Retained Earnings", "Equity")
            rows.append(ditahan := dict(code=kode, name="Retained Earnings", block=0, heading="", section="", opening=0.0, closing=[0.0]))
        ditahan["opening"] = round((ditahan["opening"] or 0) + laba, 2)
        ditahan["closing"] = [round(ditahan["closing"][0] + laba, 2)]
    pakai = {r["code"] for r in rows}
    return {"coa": {"sheet": kini, "accounts": [dict(code=kd, name=nm[:255], type=tipe, category="") for kd, (nm, tipe) in jenis.items() if kd in pakai]},
            "tb": {"sheet": kini, "opening_label": f"Balance {tahun - 1}" if lama and lengkap else None, "opening_year": tahun - 1 if lama and lengkap else None, "first_month": f"{tahun}-01",
                   "months": [f"{tahun}-{akhir.month:02d}"] if akhir else [], "rows": rows, "debit_positive": True}}


# ------------------------------------------------------------------ proses terpisah
def baca_terpisah(raw: bytes, bentuk: str) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="gouf-je-") as d:
        masuk, keluar = os.path.join(d, "masuk.xlsx"), os.path.join(d, "keluar.json")
        with open(masuk, "wb") as f:
            f.write(raw)
        try:
            p = subprocess.run([sys.executable, os.path.abspath(__file__), bentuk, masuk, keluar], capture_output=True, text=True, timeout=BATAS_WAKTU,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        except subprocess.TimeoutExpired as e:
            raise ValueError("Reading this file took too long. Split it by year, then upload it again.") from e
        if not os.path.exists(keluar):
            if p.returncode in (-9, 137):
                raise ValueError("The server ran out of memory while reading this file. Close other uploads, or split the file by year, then try again.")
            raise RuntimeError(f"je_besar gagal ({p.returncode}): {p.stderr[-2000:]}")
        with open(keluar, encoding="utf-8") as f:
            hasil = json.load(f)
    if "error" in hasil:
        raise ValueError(hasil["error"])
    for g in hasil["groups"]:
        g["entry_date"] = date.fromisoformat(g["entry_date"]) if g["entry_date"] else None
    return hasil


def _utama(bentuk: str, masuk: str, keluar: str) -> None:
    with open(masuk, "rb") as f:
        raw = f.read()
    try:
        hasil = baca(raw, bentuk)
    except ValueError as e:
        hasil = {"error": str(e)}
    sementara = keluar + ".tmp"
    with open(sementara, "w", encoding="utf-8") as f:
        json.dump(hasil, f, ensure_ascii=False)
    os.replace(sementara, keluar)


if __name__ == "__main__":
    _utama(*sys.argv[1:4])
