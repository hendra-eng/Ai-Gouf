"""
modules/finance/opening_list.py
=================================
Pembaca daftar invoice customer / tagihan vendor yang belum lunas per tanggal saldo awal (Excel). Murni Python, tanpa database.

Dua bentuk yang dikenali:
    1. satu baris per invoice dengan kolom nama customer / vendor
    2. dikelompokkan per nama (nama di barisnya sendiri, invoice di bawahnya), seperti export aging aplikasi akuntansi

Nomor, tanggal, atau sisa tagihan yang kosong tetap diterima: number "", date None, amount None (ditampilkan sebagai "-").
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from ..assets_and_equity import asset_list as al
from ..data_versions import kosong
from ..transactions.je_companion import _angka, _kode, norm

NOL = Decimal("0")
_PIHAK = r"(customer|client|vendor|supplier|pelanggan|pemasok|kontak|contact|party)"
_DOK = r"(invoice|bill|document|doc|transaction|transaksi|faktur|nota|bukti|tagihan|dokumen|voucher|purchase|sales)"
_KOLOM: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    ("due", re.compile(r"(due|due date|date due|(tanggal |tgl )?(jatuh )?tempo( pembayaran)?)")),
    ("date", re.compile(rf"{_DOK} date|(tanggal|tgl)( {_DOK})?|date|{_DOK} tanggal")),
    ("number", re.compile(rf"nomor|number|(no|nomor|number) {_DOK}( {_DOK})?|{_DOK}( {_DOK})? (no|nomor|number|id)|ref(erence)?( no| number)?|referensi|no ref(erensi)?")),
    ("number", re.compile(_DOK)),              # cadangan: judulnya hanya "Invoice"
    ("number", re.compile(r"no")),          # cadangan: "No" sering hanya nomor urut
    ("account", re.compile(r"(no|nomor|kode|code) (account|akun|coa)|(account|akun|coa)( no| number| code| kode)?")),
    ("outstanding", re.compile(rf"(sisa|saldo|outstanding|balance|remaining|unpaid|open)( (akhir|due|amount|balance|{_DOK}|piutang|hutang|utang|nominal|pembayaran))*|(amount|total|balance) (due|outstanding|unpaid)|belum (di ?bayar|lunas)|(piutang|hutang|utang)( usaha)?")),
    ("paid", re.compile(r"(paid|(sudah )?(di)?bayar|terbayar|pembayaran|payment|payments)( amount)?")),
    ("total", re.compile(rf"({_DOK} )?(total|amount|value)|(jumlah|nilai|nominal|total)( {_DOK})?|original( amount| total)?|grand total")),
    ("party", re.compile(rf"(nama |name )?{_PIHAK}( name| nama)?|nama|name")),
    ("notes", re.compile(r"description|keterangan|memo|deskripsi|notes?|catatan|uraian")),
)
_SHEET = {
    "ar": re.compile(r"piutang|receivable|\bar\b|(outstanding|unpaid|open).*(invoice|sales)|customer|pelanggan"),
    "ap": re.compile(r"hutang|utang|payable|\bap\b|(outstanding|unpaid|open).*(bill|purchase)|vendor|supplier|pemasok"),
}
_TOTAL = re.compile(r"\s*(grand |sub ?)?(total|jumlah|saldo akhir)\b", re.I)


def _judul(rows: List[Tuple[Any, ...]]) -> Optional[Tuple[int, Dict[str, int]]]:
    terbaik = None
    for i, r in enumerate(rows[:al.BARIS_JUDUL]):
        isi = {norm(c) for c in r if isinstance(c, str)}
        if isi & {"debit", "debet"} and isi & {"kredit", "credit"}:      # buku besar, bukan daftar tagihan (ledger_items.py)
            return None
        k = al._kolom(r, _KOLOM)
        if "number" in k and "date" in k and ("outstanding" in k or "total" in k) and (terbaik is None or len(k) > len(terbaik[1])):
            terbaik = (i, k)
    return terbaik


def baca_baris(rows: List[Tuple[Any, ...]], bernama: bool = True, awal: bool = False, ketemu: Optional[Tuple[int, Dict[str, int]]] = None) -> Optional[Dict[str, Any]]:
    ketemu = ketemu or _judul(rows)
    # Sheet yang namanya tidak menyebut piutang / hutang harus jelas-jelas berisi sisa tagihan: buku besar pun punya nomor, tanggal, dan nilai.
    if ketemu is None or (not bernama and not {"outstanding", "party"} <= set(ketemu[1])):
        return None
    if awal:
        return {}
    ij, k = ketemu
    ambil = lambda r, nama: r[k[nama]] if nama in k and k[nama] < len(r) else None
    teks = lambda v: " ".join(str(v if v is not None else "").split())
    isi, masalah, pihak = [], [], ""
    for no, r in enumerate(rows[ij + 1:], ij + 2):
        terisi = [c for c in r if c is not None and str(c).strip()]
        if not terisi:
            continue
        nomor = ambil(r, "number")
        nomor = str(int(nomor)) if isinstance(nomor, float) and nomor.is_integer() else teks(nomor)
        tgl = al.tanggal(ambil(r, "date"))
        nomor = "" if kosong(nomor) else nomor
        if "outstanding" in k:
            nilai = None if kosong(ambil(r, "outstanding")) else _angka(ambil(r, "outstanding"))
        else:
            nilai = None if kosong(ambil(r, "total")) else _angka(ambil(r, "total")) - abs(_angka(ambil(r, "paid")))
        if "party" not in k and tgl is None and isinstance(terisi[0], str) and len([c for c in terisi if isinstance(c, str)]) <= 2 and not _TOTAL.match(terisi[0]):
            pihak = teks(terisi[0])        # baris nama di atas kelompok invoice-nya
            continue
        if any(isinstance(c, str) and _TOTAL.match(c) for c in terisi[:3]) and tgl is None or not (nomor or tgl):
            continue
        if nilai is not None and not nilai:
            continue                       # sudah lunas
        nama = teks(ambil(r, "party")) if "party" in k else pihak
        nama = "" if kosong(nama) else nama
        if nilai is None and not (nomor and (tgl or nama)):       # hanya nomor urut, catatan kaki, atau tanggal cetak
            continue
        tempo = al.tanggal(ambil(r, "due"))
        isi.append({"row": no, "party": nama[:200], "number": nomor[:100], "date": tgl, "due_date": tempo if tempo and (tgl is None or tempo >= tgl) else None, "amount": nilai,
                    "account": _kode(ambil(r, "account")), "notes": teks(ambil(r, "notes"))[:500]})
    return {"items": isi, "problems": masalah, "has_party": "party" in k or bool(pihak)} if isi or masalah else None


def baca_susunan(raw: bytes, susunan: Dict[str, Any]) -> Dict[str, Any]:
    """Daftar dengan susunan kolom yang ditentukan dari luar (bantuan AI): {sheet, header_row, columns}. Angkanya tetap dibaca dari file."""
    b = al._buka(raw)
    try:
        ws = b[susunan["sheet"]]
        ws.reset_dimensions()
        rows = [tuple(r[:al.MAKS_KOLOM]) for _, r in zip(range(al.MAKS_BARIS * 3), ws.iter_rows(values_only=True))]
    finally:
        b.close()
    isi = baca_baris(rows, ketemu=(susunan["header_row"], susunan["columns"]))
    if not isi or not isi["items"]:
        raise al.TidakTerbaca("No unpaid documents were found with that layout.")
    return {**isi, "sheet": susunan["sheet"], "sheets": [susunan["sheet"]]}


def baca(raw: bytes, sisi: str, sheet: Optional[str] = None) -> Dict[str, Any]:
    apa = "unpaid invoices" if sisi == "ar" else "unpaid bills"
    hasil = al.baca_sheet(raw, sheet, _SHEET[sisi], baca_baris,
                          f"No list of {apa} was found in {'sheet ' + sheet if sheet else 'this file'}. The sheet needs a heading row with at least the "
                          f"document number, date, and outstanding amount. Download the template to see the layout.")
    pilih = max(hasil, key=lambda h: len(h["items"]))
    return {**pilih, "sheets": [h["sheet"] for h in hasil]}


def gabung(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Invoice yang sama di beberapa baris (mis. per barang) dijumlahkan."""
    hasil: Dict[Any, Dict[str, Any]] = {}
    for i in items:
        k = (i["party"].upper(), i["number"].upper(), i["date"]) if i["number"] else ("", i["row"])      # tanpa nomor: tidak ada dasar untuk menggabungkan
        if k not in hasil:
            hasil[k] = dict(i)
        elif i["amount"] is not None:
            hasil[k]["amount"] = (hasil[k]["amount"] or NOL) + i["amount"]
    return [i for i in hasil.values() if i["amount"] is None or i["amount"]]


def lewat_tanggal(items: List[Dict[str, Any]], sampai: date) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(yang bertanggal s.d. saldo awal, masalah untuk yang sesudahnya: tagihan itu sudah ada di jurnal tahun berjalan)."""
    ok = [i for i in items if i["date"] is None or i["date"] <= sampai]
    return ok, [{"row": i["row"], "name": i["number"], "reason": f"dated after the opening balance ({sampai:%d %b %Y})"} for i in items if i["date"] and i["date"] > sampai]
