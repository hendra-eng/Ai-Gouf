"""
modules/assets_and_equity/stock_list.py
=======================================
Pembaca daftar stok akhir (Excel): kode, nama, jumlah, satuan, nilai. Murni Python, tanpa database.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from . import asset_list as al
from ..transactions.je_companion import _angka, norm

NOL, SEN, QTY = Decimal("0"), Decimal("0.01"), Decimal("0.0001")
_BRG = r"(item|product|barang|produk|stock|stok|sku|material|bahan)"
_KOLOM: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    ("code", re.compile(rf"(kode|code|sku)( {_BRG})?|(no|id) {_BRG}|{_BRG} (code|kode|no|id|number)")),
    ("name", re.compile(rf"(nama|name)( {_BRG})?|{_BRG}( name| nama)?|description|deskripsi|keterangan|uraian")),
    ("qty", re.compile(rf"(stok|stock|qty|quantity|kuantitas|jumlah|saldo|closing|ending|on hand|sisa)( (di tangan|on hand|akhir|{_BRG}|qty|quantity|stok|stock))*|(closing|ending) (qty|stock|quantity)")),
    ("value", re.compile(rf"(nilai|value|amount|total)( ({_BRG}|akhir|value|nilai|persediaan|inventory|ending|closing|rp|idr))*|(inventory|stock|ending|closing) (value|amount)|jumlah (rp|nilai)")),
    ("cost", re.compile(rf"harga( rata rata| pokok| satuan| beli| perolehan)?|(unit|average|avg|cost)( cost| price)?|hpp|biaya satuan")),
    ("unit", re.compile(r"unit|satuan|uom")),
    ("category", re.compile(rf"(mapping |{_BRG} )?(category|kategori|kelompok|group|jenis)( {_BRG})?")),
    ("date", re.compile(r"(tanggal|tgl|date)( stok| stock| akhir)?")),
)
_SHEET = re.compile(r"st[oc]c?k|persediaan|inventor")
_TGL = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](20\d\d)\b|\b(20\d\d)-(\d\d)-(\d\d)\b")


def _judul(rows: List[Tuple[Any, ...]]) -> Optional[Tuple[int, Dict[str, int]]]:
    terbaik = None
    for i, r in enumerate(rows[:al.BARIS_JUDUL]):
        isi = {norm(c) for c in r if isinstance(c, str)}
        if isi & {"debit", "debet"} and isi & {"kredit", "credit"}:      # buku besar persediaan, bukan daftar barang
            return None
        # "Unit" adalah satuan; harga per unit punya judulnya sendiri.
        k = al._kolom(r, _KOLOM)
        if "unit" not in k and "cost" in k and norm(r[k["cost"]]) == "unit":
            k["unit"] = k.pop("cost")
            sisa = al._kolom(tuple(None if j in k.values() else c for j, c in enumerate(r)), [p for p in _KOLOM if p[0] == "cost"])
            k.update(sisa)
        if "name" in k and "qty" in k and ("value" in k or "cost" in k) and (terbaik is None or len(k) > len(terbaik[1])):
            terbaik = (i, k)
    return terbaik


def _jumlah(v: Any) -> Decimal:
    """Jumlah barang sampai 4 desimal (kg, liter); teks angka dibaca seperti nominal."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        try:
            return Decimal(str(v)).quantize(QTY)
        except InvalidOperation:
            return NOL
    return _angka(v)


def baca_baris(rows: List[Tuple[Any, ...]], bernama: bool = True, awal: bool = False, ketemu: Optional[Tuple[int, Dict[str, int]]] = None) -> Optional[Dict[str, Any]]:
    ketemu = ketemu or _judul(rows)
    if ketemu is None or (not bernama and "code" not in ketemu[1]):
        return None
    if awal:
        return {}
    ij, k = ketemu
    ambil = lambda r, nama: r[k[nama]] if nama in k and k[nama] < len(r) else None
    teks = lambda v: " ".join(str(int(v) if isinstance(v, float) and v.is_integer() else v if v is not None else "").split())
    gabung: Dict[str, Dict[str, Any]] = {}
    tanggal: List[date] = []
    for no, r in enumerate(rows[ij + 1:], ij + 2):
        nama, kode = teks(ambil(r, "name"))[:255], teks(ambil(r, "code"))[:50].upper()
        if not nama or re.match(r"(grand |sub ?)?total\b", nama, re.I):
            continue
        qty = _jumlah(ambil(r, "qty"))
        nilai = _angka(ambil(r, "value")) if "value" in k else (qty * _jumlah(ambil(r, "cost"))).quantize(SEN)
        if t := al.tanggal(ambil(r, "date")):
            tanggal.append(t)
        if not qty and not nilai:
            continue
        # Barang yang sama di beberapa baris (gudang / batch) dijumlahkan.
        g = gabung.setdefault(kode or nama.casefold(), {"row": no, "code": kode, "name": nama, "unit": teks(ambil(r, "unit"))[:30], "category": teks(ambil(r, "category"))[:150] if not isinstance(ambil(r, "category"), (int, float)) else "",
                                                        "qty": NOL, "value": NOL})
        g["qty"] += qty
        g["value"] += nilai
    barang, masalah = [], []
    for g in gabung.values():
        if g["qty"] > 0 and g["value"] >= 0:
            barang.append(g)
        elif abs(g["value"]) >= 1 or g["qty"] < 0:
            masalah.append({"row": g["row"], "name": g["name"], "value": g["value"], "reason": f"quantity {g['qty'].normalize():f}, value {g['value']:,.2f}"})
    if not barang and not masalah:
        return None
    if not tanggal:
        for r in rows[:ij + 1]:
            for m in _TGL.finditer(" ".join(str(c) for c in r if c is not None)):
                t = al.tanggal(m.group(0).replace(".", "/").replace("-", "/") if m.group(1) else m.group(0))
                tanggal += [t] if t else []
    return {"items": barang, "problems": masalah, "as_of": max(tanggal) if tanggal else None}


def baca_susunan(raw: bytes, susunan: Dict[str, Any]) -> Dict[str, Any]:
    """Daftar stok dengan susunan kolom yang ditentukan dari luar (bantuan AI). Angkanya tetap dibaca dari file."""
    b = al._buka(raw)
    try:
        ws = b[susunan["sheet"]]
        ws.reset_dimensions()
        rows = [tuple(r[:al.MAKS_KOLOM]) for _, r in zip(range(al.MAKS_BARIS * 3), ws.iter_rows(values_only=True))]
    finally:
        b.close()
    isi = baca_baris(rows, ketemu=(susunan["header_row"], susunan["columns"]))
    if not isi or not isi["items"]:
        raise al.TidakTerbaca("No stock was found with that layout.")
    return {**isi, "sheet": susunan["sheet"], "sheets": [susunan["sheet"]]}


def baca(raw: bytes, sheet: Optional[str] = None) -> Dict[str, Any]:
    hasil = al.baca_sheet(raw, sheet, _SHEET, baca_baris,
                          f"No stock list was found in {'sheet ' + sheet if sheet else 'this file'}. The sheet needs a heading row with at least the item name, "
                          "quantity, and value (or unit cost). Download the template to see the layout.")
    pilih = max(hasil, key=lambda h: (h["as_of"] or date.min, len(h["items"])))
    return {**pilih, "sheets": [h["sheet"] for h in hasil]}
