"""
modules/assets_and_equity/asset_list.py
=======================================
Pembaca daftar aset tetap dari Excel klien (mis. sheet "LIST FIX ASSETS 2026"). Murni Python, tanpa database.

Yang dikenali: baris judul kolom di mana pun dalam 25 baris pertama (nama, akun / jenis, kode, tanggal beli, tanggal mulai
susut, umur, harga, residu, outlet), kolom akumulasi penyusutan (yang tahunnya paling baru), dan kolom penyusutan per bulan
untuk mengetahui akumulasi itu sampai akhir bulan apa.

Tanggal beli atau harga yang kosong tetap diterima (None): aset itu masuk tab Draft sampai datanya lengkap.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from ..data_versions import kosong
from ..transactions.je_companion import _BULAN, _angka, _kode, norm

NOL = Decimal("0")
SEN = Decimal("0.01")
MAKS_BARIS, MAKS_KOLOM, BARIS_JUDUL = 6000, 200, 25

_NAMA_SHEET = re.compile(r"(list|daftar|register|schedule|rincian|detail)?.*(fix\w* ?asset|asset register|asset list|aset|aktiva|\bfa\b|depreciation|penyusutan)")
# (kolom, pola judul). Judul pertama yang cocok dipakai; satu kolom Excel hanya untuk satu arti.
_KOLOM: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    ("start", re.compile(r"(depreciation|depr|dep|penyusutan|susut)( start)?( date)|(tanggal|tgl|mulai|start)( mulai)? (penyusutan|susut|depreciation)")),
    ("life", re.compile(r"((estimated?|useful|economic) )?(life|useful life)( years?| months?| yrs?)?|u ?e|(umur|masa)( ekonomis| manfaat)?( tahun| bulan| thn| bln)?")),
    ("account", re.compile(r"(no|nomor|kode|code) (account|akun|coa)|(asset )?(account|akun|coa)( no| number| code| kode)?")),
    ("code", re.compile(r"(asset |aset |kode |no )?(code|kode|tag)( asset| aset| barang| inventaris| no)?|no (asset|aset|inventaris)|asset (no|id|number)")),
    ("purchase", re.compile(r"(purchase|acquisition|acquired|buy|invoice)( date)?|date( of)? (purchase|acquisition|acquired)|(tanggal|tgl) (beli|pembelian|perolehan)|date|tanggal")),
    ("cost", re.compile(r"(purchase |acquisition |unit |total |asset |original )?(price|cost|value)|(harga|nilai|biaya)( beli| perolehan| pembelian)|harga|amount|jumlah")),
    ("name", re.compile(r"(asset |aset )?(description|name|item)|(description|name) of (the )?assets?|(nama|keterangan|uraian|deskripsi)( asset| aset| barang| aktiva)?")),
    ("type", re.compile(r"account name|nama akun( aset)?")),   # mis. "KELOMPOK | ACCOUNT NAME": nama akunnya lebih jelas dari kelompok pajaknya
    ("type", re.compile(r"(asset )?(type|category|class|group)|(jenis|kategori|kelompok)( asset| aset| aktiva)?")),
    ("location", re.compile(r"outlet|location|lokasi|branch|cabang|store|site")),
    ("residual", re.compile(r"(residual|salvage|scrap)( value)?|(nilai )?(residu|sisa)")),
)
_AKUM = re.compile(r"\b(akum\w*|akm|accum\w*|acc) (peny\w*|dep\w*|susut\w*)\b|\bakumulasi\b|\baccumulated\b")


class TidakTerbaca(Exception):
    """File / sheet tidak berisi daftar aset. Pesannya langsung ditampilkan ke pengguna."""


def tanggal(v: Any) -> Optional[date]:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 20000 < v < 80000:   # nomor tanggal Excel
        return date(1899, 12, 30) + timedelta(days=int(v))
    s = str(v or "").strip()[:10]
    for pola in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s, pola).date()
        except ValueError:
            continue
    return None


def akhir_bulan(tahun: int, bulan: int) -> date:
    return date(tahun + bulan // 12, bulan % 12 + 1, 1) - timedelta(days=1)


def _judul_bulan(v: Any) -> Optional[Tuple[Optional[int], int]]:
    """"JAN", "Sept", "Jan 2026", atau sel tanggal -> (tahun | None, bulan)."""
    t = v if isinstance(v, (date, datetime)) else None
    if t:
        return t.year, t.month
    n = norm(v)
    th = re.search(r"\b(20\d\d)\b", n)
    sisa = re.sub(r"\b20\d\d\b", "", n).strip()
    if not sisa or " " in sisa or len(sisa) > 9 or sisa in ("month", "market", "marketing", "decrease"):
        return None
    b = next((i for p, i in _BULAN if p.match(sisa)), None)
    return ((int(th.group(1)) if th else None), b) if b else None


def _kolom(judul: Tuple[Any, ...], pola_kolom: Any = _KOLOM) -> Dict[str, int]:
    hasil: Dict[str, int] = {}
    n = [norm(c) for c in judul]
    for nama, pola in pola_kolom:
        if nama in hasil:          # arti yang sama boleh punya pola cadangan, mis. "No" saja
            continue
        for i, t in enumerate(n):
            if t and i not in hasil.values() and pola.fullmatch(t):
                hasil[nama] = i
                break
    return hasil


def _cari_judul(rows: List[Tuple[Any, ...]], longgar: bool = False) -> Optional[Tuple[int, Dict[str, int]]]:
    terbaik = None
    for i, r in enumerate(rows[:BARIS_JUDUL]):
        k = _kolom(r)
        cukup = "cost" in k and ("name" in k or "type" in k) and ("purchase" in k or "start" in k)
        if longgar and not cukup:                 # kolom tanggal atau harganya memang belum ada di file
            cukup = "name" in k and bool({"code", "account", "type"} & set(k))
        if cukup and (terbaik is None or len(k) > len(terbaik[1])):
            terbaik = (i, k)
    return terbaik


def _akumulasi(rows: List[Tuple[Any, ...]], ij: int, isi: List[Tuple[int, Tuple[Any, ...]]]) -> Tuple[Optional[int], Optional[date]]:
    """(kolom akumulasi terbaru, akumulasi itu sampai tanggal berapa | None kalau tidak bisa dipastikan)."""
    judul = rows[ij]
    calon: List[Tuple[int, int]] = []
    for i, c in enumerate(judul):
        n = norm(c)
        if n and _AKUM.search(n):
            th = re.search(r"\b(20\d\d)\b", n)
            calon.append((int(th.group(1)) if th else 0, i))
    if not calon:
        return None, None
    tahun, kol = max(calon)
    atas = rows[ij - 1] if ij else ()
    bawah = rows[ij + 1] if ij + 1 < len(rows) else ()
    if not any(_judul_bulan(c) for c in judul) and sum(1 for c in bawah if _judul_bulan(c)) >= 2:
        # Judul dua tingkat: "PENYUSUTAN 2026" di baris judul (hanya di kolom pertamanya), JAN, FEB, ... di baris bawahnya.
        th, tahunnya = None, []
        for i in range(len(bawah)):
            m = re.search(r"\b(20\d\d)\b", norm(judul[i])) if i < len(judul) else None
            th = int(m.group(1)) if m else th
            tahunnya.append(th)
        judul, atas = bawah, tahunnya
    bulan: Dict[int, Decimal] = {}
    for i, c in enumerate(judul):
        b = _judul_bulan(c)
        if not b:
            continue
        th = b[0] or next((t for t in (_tahun(atas[i]) if i < len(atas) else None,) if t), None)
        if th and (not tahun or th == tahun):
            bulan[th * 100 + b[1]] = bulan.get(th * 100 + b[1], NOL) + sum((abs(_angka(r[i])) for _, r in isi if i < len(r)), NOL)
    terisi = [k for k, v in bulan.items() if v]
    if terisi:
        k = max(terisi)
        return kol, akhir_bulan(k // 100, k % 100)
    return kol, (date(tahun, 12, 31) if tahun and not bulan else None)


def _tahun(v: Any) -> Optional[int]:
    if isinstance(v, (date, datetime)):
        return v.year
    m = re.fullmatch(r"\s*(20\d\d)(\.0)?\s*", str(v if v is not None else ""))
    return int(m.group(1)) if m else None


def baca_baris(rows: List[Tuple[Any, ...]], longgar: bool = False) -> Optional[Dict[str, Any]]:
    """Isi satu sheet, atau None kalau bukan daftar aset."""
    ketemu = _cari_judul(rows, longgar)
    if ketemu is None:
        return None
    ij, k = ketemu
    ambil = lambda r, nama: r[k[nama]] if nama in k and k[nama] < len(r) else None
    umur_bulan = "life" in k and re.search(r"month|bulan|bln", norm(rows[ij][k["life"]])) is not None
    isi: List[Tuple[int, Tuple[Any, ...]]] = []
    for no, r in enumerate(rows[ij + 1:], ij + 2):
        nama = str(ambil(r, "name") or ambil(r, "type") or "").strip()
        akun = _kode(ambil(r, "account"))
        tgl = tanggal(ambil(r, "purchase")) or tanggal(ambil(r, "start"))
        # Baris total / ringkasan di bawah tabel tidak punya akun maupun tanggal.
        if not nama or re.match(r"(sub ?)?total\b", nama, re.I) or not (akun or tgl or not kosong(ambil(r, "code"))):
            continue
        isi.append((no, r))
    if not isi:
        return None
    kol_akum, sampai = _akumulasi(rows, ij, isi)
    aset, masalah = [], []
    for no, r in isi:
        nama = " ".join(str(ambil(r, "name") or ambil(r, "type")).split())[:255]
        akun, jenis = _kode(ambil(r, "account")), " ".join(str(ambil(r, "type") or "").split())[:200]
        beli, mulai = tanggal(ambil(r, "purchase")), tanggal(ambil(r, "start"))
        harga, residu = _angka(ambil(r, "cost")), abs(_angka(ambil(r, "residual")))
        umur = _angka(ambil(r, "life"))
        akum = abs(_angka(r[kol_akum])) if kol_akum is not None and kol_akum < len(r) and not kosong(r[kol_akum]) else None
        ada_harga = not kosong(ambil(r, "cost"))
        beli = beli or mulai
        mulai = max(mulai or beli, beli) if beli else None
        salah = ("" if not ada_harga else "price is zero or below" if harga <= 0 else "residual value is not lower than the price" if residu >= harga
                 else "accumulated depreciation is higher than the price" if (akum or NOL) - (harga - residu) > 1 else "")
        if salah:
            masalah.append({"row": no, "name": nama, "reason": salah})
            continue
        kode = str(int(v) if isinstance(v := ambil(r, "code"), float) and v.is_integer() else v if v is not None else "").strip()[:40]
        aset.append({"row": no, "code": kode if re.search(r"[0-9A-Za-z]", kode) else "", "name": nama, "group": akun or jenis or "-", "type": jenis,
                     "location": " ".join(str(ambil(r, "location") or "").split())[:255], "purchase_date": beli, "start_date": mulai,
                     "life_months": int(umur if umur_bulan else umur * 12) or None, "cost": harga if ada_harga else None, "residual": residu,
                     "accumulated": akum if akum is None or not ada_harga else min(akum, harga - residu)})
    if not aset and not masalah:
        return None
    return {"assets": aset, "problems": masalah, "accumulated_to": sampai, "has_accumulated": kol_akum is not None, "has_account": "account" in k}


def baca_sheet(raw: bytes, sheet: Optional[str], nama_sheet: "re.Pattern[str]", isi_sheet: Any, tidak_ada: str) -> List[Dict[str, Any]]:
    """[{sheet, ...isi_sheet(rows, bernama)}] dari sheet yang terbaca. Sheet yang namanya cocok dulu; kalau tidak ada yang terbaca, semua
    sheet. isi_sheet boleh dipanggil dengan baris awal saja (untuk melewati sheet besar yang bukan daftar) dan mengembalikan None."""
    b = _buka(raw)
    try:
        tampak = [w for w in b.worksheets if w.sheet_state == "visible" and hasattr(w, "iter_rows")]
        bernama = [w for w in tampak if nama_sheet.search(norm(w.title))]
        hasil: List[Dict[str, Any]] = []
        for calon, cocok in ([([w for w in tampak if w.title == sheet], True)] if sheet else [(bernama, True), ([w for w in tampak if w not in bernama], False)]):
            for ws in calon:
                ws.reset_dimensions()
                it = ws.iter_rows(values_only=True)
                awal = [tuple(r[:MAKS_KOLOM]) for _, r in zip(range(BARIS_JUDUL), it)]
                if isi_sheet(awal, cocok, True) is None:
                    continue
                isi = isi_sheet(awal + [tuple(r[:MAKS_KOLOM]) for _, r in zip(range(MAKS_BARIS * 3), it)], cocok, False)
                if isi:
                    hasil.append({"sheet": ws.title, **isi})
            if hasil:
                break
    finally:
        b.close()
    if not hasil:
        raise TidakTerbaca(tidak_ada)
    return hasil


def _buka(raw: bytes):
    from openpyxl import load_workbook
    try:
        return load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    except Exception as e:  # noqa: BLE001
        raise TidakTerbaca("This file cannot be opened. Save it as an Excel file (.xlsx) and upload it again.") from e


def baca(raw: bytes, sheet: Optional[str] = None, longgar: bool = False) -> Dict[str, Any]:
    """Daftar aset dari 1 file. Tanpa `sheet`: sheet dengan akumulasi paling baru, lalu yang barisnya paling banyak."""
    b = _buka(raw)
    try:
        tampak = [w for w in b.worksheets if w.sheet_state == "visible"]
        bernama = [w for w in tampak if _NAMA_SHEET.search(norm(w.title))]
        calon = [w for w in tampak if w.title == sheet] if sheet else bernama if longgar else (bernama or tampak)
        hasil: List[Dict[str, Any]] = []
        for ws in calon:
            ws.reset_dimensions()
            it = ws.iter_rows(values_only=True)
            awal = [tuple(r[:MAKS_KOLOM]) for _, r in zip(range(BARIS_JUDUL), it)]
            if _cari_judul(awal, longgar) is None:
                continue
            isi = baca_baris(awal + [tuple(r[:MAKS_KOLOM]) for _, r in zip(range(MAKS_BARIS), it)], longgar)
            if isi:
                hasil.append({"sheet": ws.title, **isi})
    finally:
        b.close()
    if not hasil and not longgar:
        return baca(raw, sheet, longgar=True)
    if not hasil:
        raise TidakTerbaca(f"No asset list was found in sheet {sheet}." if sheet else
                           "No asset list was found in this file. The sheet needs a heading row with at least the asset name and its account, type, or code.")
    pilih = max(hasil, key=lambda h: (h["accumulated_to"] or date.min, len(h["assets"])))
    return {**pilih, "sheets": [h["sheet"] for h in hasil] if not sheet else [sheet]}


def kunci(nama: Any, beli: Any, harga: Any) -> Tuple[str, str, str]:
    """Penanda aset yang sama saat daftar yang diperbarui diunggah lagi (kode di file klien sering kosong / kembar)."""
    return " ".join(str(nama or "").casefold().split()), str(beli or ""), str(Decimal(str(harga or 0)).quantize(SEN))


def kode_unik(minta: List[str], terpakai: set) -> List[str]:
    """Kode aset wajib unik: yang kembar diberi akhiran -2, -3, ...; yang kosong jadi FA-0001, ..."""
    pakai, hasil = {str(k or "").upper() for k in terpakai}, []
    urut = max((int(m.group(1)) for k in pakai if (m := re.fullmatch(r"FA-(\d+)", k))), default=0)
    akhiran: Dict[str, int] = {}
    for k in minta:
        k = (k or "").strip().upper()
        if not k:
            urut += 1
            k = f"FA-{urut:04d}"
        elif k in pakai:
            n = akhiran.get(k, 1) + 1
            while f"{k}-{n}" in pakai:
                n += 1
            akhiran[k] = n
            k = f"{k}-{n}"
        pakai.add(k)
        hasil.append(k)
    return hasil
