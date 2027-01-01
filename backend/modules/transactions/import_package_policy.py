"""Paket impor: satu file (banyak sheet) berisi semua transaksi -> dokumen per modul.

Hanya logika murni (tanpa database), supaya mudah diuji:
  1. baca_file()      : semua sheet dibaca apa adanya, termasuk file laporan yang punya kop di atas judul kolom.
  2. kenali()         : tiap sheet ditentukan modulnya dari nama sheet + judul kolom. Sheet campuran (punya kolom
                        "module") dipecah per modul. Sheet laporan / daftar rujukan dilewati dengan alasan.
  3. susun_dokumen()  : tanggal & nominal dirapikan, sel kosong pada baris lanjutan diisi dari baris di atasnya, lalu
                        divalidasi aturan yang sama dengan impor per modul (import_center_policy.mapped_groups).

Tidak ada akun, pajak, atau nominal yang ditebak di sini. Isian bawaan (akun dari Settings > Account Mapping) dikirim
oleh pemanggil dan selalu ditulis di catatan dokumen.
"""
from __future__ import annotations

import csv
import re
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from openpyxl import load_workbook

try:
    from . import import_center_policy as p
except ImportError:  # dipanggil langsung oleh test tanpa paket
    import import_center_policy as p  # type: ignore

MAX_BYTES = 20 * 1024 * 1024
MAX_ROWS = 20000       # baris berisi, seluruh sheet yang diimpor
MAX_DOCS = 3000
MAX_LINES = 1000       # baris per dokumen
MAX_SCAN = 50000       # baris fisik per sheet
MAX_COLS = 80
HEADER_SCAN = 25       # judul kolom dicari di baris-baris pertama ini

MODULES = ("sales", "purchase", "bank-cash", "journal-entry", "other")
MODULE_LABEL = {"sales": "Sales", "purchase": "Purchase", "bank-cash": "Cash & Bank", "journal-entry": "Journal Entry", "other": "Other"}

# Kolom yang wajib ada di file, lalu kolom tambahan. Lebih longgar daripada impor per modul: yang tidak ada diisi dari
# master customer / Settings > Account Mapping.
FIELDS: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...]]] = {
    "sales": (("date", "amount"),
              ("reference", "customer_name", "customer_code", "product", "description", "quantity", "unit_price", "discount", "total_amount", "tax_amount", "tax_code", "tax_inclusive", "due_date", "payment_terms", "branch",
               "ar_account", "revenue_account", "tax_account")),
    "purchase": (("date", "amount"),
                 ("reference", "vendor", "invoice_number", "description", "quantity", "unit_price", "discount", "total_amount", "expense_account", "tax_amount", "tax_code", "tax_inclusive", "due_date", "ap_account", "tax_account") + p.DIMENSIONS),
    "bank-cash": (("date",),
                  ("bank_account", "offset_account", "reference", "direction", "amount", "amount_in", "amount_out", "description", "counterparty") + p.DIMENSIONS),
    "journal-entry": (("date", "account", "debit", "credit"),
                      ("reference", "description", "account_name", "amount", "dc", "debit_account", "credit_account", "party", "invoice_number") + p.DIMENSIONS),
    "other": (("reference", "date", "type_key", "subtype", "amount"),
              ("description", "counterparty", "extra_amount", "main_account", "bank_account", "offset_account", "extra_account")),
}
_TAMBAHAN = {
    "reference": ("reference_no", "document", "no_dokumen", "nomor_dokumen", "no_voucher", "voucher", "voucher_no", "nomor_voucher", "no_jurnal",
                  "nomor_jurnal", "journal_number", "no_bukti", "nomor_bukti", "no_faktur", "nomor_faktur", "no_invoice", "nomor_invoice",
                  "invoice_no", "invoice_number", "bill_no", "no_ref", "no_referensi", "referensi", "transaction_no", "transaction_id", "receipt_number", "receipt_no", "no_struk", "no_nota", "nomor_nota", "nota", "bill_number", "order_no", "order_id", "order_number", "sales_number", "no_kwitansi", "kwitansi", "journal_id", "entry_no", "bukti", "ref", "reff", "no_faktur_pajak", "po_number", "kode_transaksi", "no"),
    "date": ("tanggal_transaksi", "tanggal_nota", "tanggal_jurnal", "tanggal_bayar", "tanggal_beli", "payment_date", "sales_date", "trx_date", "tx_date", "value_date", "created_at", "datetime", "tanggal_waktu", "date_time", "hari_tanggal", "day", "tgl", "tgl_transaksi", "tanggal_invoice", "tanggal_faktur", "bill_date", "posting_date"),
    "customer_name": ("customer", "nama_customer", "guest_name", "nama_tamu", "guest", "tenant", "penyewa", "nama_penyewa", "patient", "murid", "siswa", "member", "outlet", "channel", "bill_to", "sold_to", "pelanggan", "nama_pelanggan", "client", "buyer", "pembeli"),
    "customer_code": ("code_customer", "customer_no", "customer_id"),
    "product": ("produk", "item_description", "product_service", "menu", "kategori", "category", "layanan", "nama_jasa", "kamar", "room", "nama_barang", "barang", "jasa", "nama_produk", "service"),
    "amount": ("amount_idr", "dpp", "subtotal", "sub_total", "net_amount", "nilai_transaksi", "jumlah_rp", "nominal_idr", "nominal_rp", "jumlah_harga", "harga_total", "net_sales", "penjualan_bersih",
               "pendapatan", "omzet", "omset", "pengeluaran", "biaya", "total_harga", "total"),
    "total_amount": ("grand_total", "gross_amount", "total_akhir", "total_tagihan", "jumlah_total", "total_invoice", "total_bayar", "total_termasuk_pajak", "total_incl_tax", "gross_sales", "total"),
    "tax_amount": ("ppn_amount", "nilai_ppn", "nominal_ppn", "jumlah_ppn", "vat_amount", "pajak_amount", "nilai_pajak", "pb1", "tax_rp", "ppn_rp", "ppn", "vat", "pajak", "tax", "ppn_11", "ppn_12", "ppn_masukan", "ppn_keluaran"),
    "quantity": ("qty", "jumlah_barang", "kuantitas", "banyaknya", "jml", "pcs"), "unit_price": ("price", "harga", "harga_satuan", "harga_jual", "harga_beli", "price_per_unit"),
    "discount": ("diskon", "potongan", "disc", "discount_amount"),
    "dc": ("d_k", "d_c", "db_cr", "debit_kredit", "debet_kredit", "posisi", "dk", "position"),
    "debit_account": ("akun_debit", "akun_debet", "account_debit", "dr_account", "debit_akun", "debet_akun"), "credit_account": ("akun_kredit", "account_credit", "cr_account", "kredit_akun"),
    "tax_code": ("jenis_pajak", "jenis_ppn", "kode_ppn", "tarif_pajak", "tax_rate", "tax", "pajak", "ppn", "vat"),
    "tax_inclusive": ("harga_termasuk_pajak", "tax_included"),
    "ar_account": ("receivable_account",), "revenue_account": ("sales_account", "income_account", "akun_penjualan"),
    "tax_account": ("akun_ppn", "vat_account_code"),
    "due_date": ("tanggal_jatuh_tempo", "tgl_jatuh_tempo"), "payment_terms": ("terms", "tempo"),
    "description": ("deskripsi", "keterangan_jurnal", "keterangan_transaksi", "narration", "notes", "catatan", "remark", "remarks"),
    "invoice_number": ("invoice_no", "no_invoice", "nomor_invoice", "no_faktur", "nomor_faktur", "vendor_invoice_number", "bill_number"),
    "vendor": ("nama_supplier", "supplier_name", "toko", "nama_toko", "penjual", "payee", "paid_to", "dibayar_kepada", "rekanan", "kontraktor", "pemasok", "nama_pemasok"),
    "ap_account": ("akun_hutang",), "expense_account": ("cost_account", "akun_biaya", "account_code", "kode_akun", "account"),
    "direction": ("in_out", "masuk_keluar", "tipe", "jenis", "type"),
    "amount_in": ("receipt", "money_in", "cash_in", "masuk", "uang_masuk", "penerimaan", "debit", "debet"),
    "amount_out": ("payment", "money_out", "cash_out", "keluar", "uang_keluar", "pengeluaran", "kredit", "credit"),
    "bank_account": ("bank", "cash_account", "akun_kas", "kas_bank", "cash_bank_account", "rekening"),
    "offset_account": ("contra_account", "account", "account_code", "kode_akun", "no_akun", "akun"),
    "counterparty": ("nama", "name", "customer_vendor", "paid_to", "received_from", "dibayar_kepada", "diterima_dari"),
    "account": ("no_akun", "nomor_akun", "kode_akun", "kode_rekening", "account_no", "account_number", "kode_coa", "akun", "nama_akun", "nama_perkiraan", "account_name"),
    "account_name": ("nama_akun", "nama_perkiraan", "keterangan_coa", "akun_deskripsi", "akun_deksripsi", "nama_rekening", "akun"),
    "party": ("supplier_customer", "nama_supplier_customer", "nama_supplier_custome", "customer_vendor", "counterparty", "pihak", "customer",
              "vendor", "supplier", "customer_name", "vendor_name", "nama_customer", "nama_vendor", "nama_supplier"),
    "debit": ("dr", "debet_idr", "debit_idr", "debit_amount"), "credit": ("cr", "kredit_idr", "credit_idr", "credit_amount"),
    "department": ("department_name", "departement"),
    "type_key": ("transaction_type", "jenis_transaksi"),
}
_NAMA_SHEET = {
    "sales": ("sales", "penjualan", "sales_invoice", "invoice", "invoice_penjualan", "revenue", "sales_transaction"),
    "purchase": ("purchase", "pembelian", "purchases", "bill", "bills", "purchase_transaction", "expense", "expenses"),
    "bank-cash": ("bank_cash", "cash_bank", "kas_bank", "kas_dan_bank", "cash_and_bank", "bank", "cash", "kas", "petty_cash", "cash_bank_transaction"),
    "journal-entry": ("journal_entry", "journal", "journal_entries", "jurnal", "jurnal_umum", "general_journal", "je", "jurnal_entry", "general_ledger", "adjustment", "adjustment_journal", "jurnal_penyesuaian"),
    "other": ("other", "others", "lainnya", "lain_lain", "other_transaction", "other_transactions", "transaksi_lain"),
}
_KOLOM_MODUL = ("module", "modul", "menu", "transaction_module", "jenis_transaksi", "transaction_type", "tipe_transaksi", "type")
_RUJUKAN = ("read_me", "readme", "instructions", "accounts", "customers", "other_types", "petunjuk")
_LAPORAN = re.compile(r"laba_?rugi|profit|loss|neraca|balance_?sheet|arus_?kas|cash_?flow|equity|ekuitas|calk|notes?_to|trial_?balance|income_statement|^pl$|^bs$|^tb$|^cf$")
_JUMLAH = re.compile(r"^(grand\s+|sub\s*)?(total|jumlah|subtotal)\b", re.I)
_BULAN = {k: i for i, ks in enumerate((("jan", "januari", "january"), ("feb", "februari", "february"), ("mar", "maret", "march"), ("apr", "april"),
          ("mei", "may"), ("jun", "juni", "june"), ("jul", "juli", "july"), ("agu", "agt", "ags", "aug", "agustus", "august"), ("sep", "sept", "september"),
          ("okt", "oct", "oktober", "october"), ("nov", "nop", "november"), ("des", "dec", "desember", "december")), 1) for k in ks}


TANGGAL = re.compile(r"\d{4}-\d{2}-\d{2}")


class Angka(str):
    """Sel yang di Excel memang angka: titiknya pasti desimal, bukan pemisah ribuan."""


def _aliases(field: str) -> Tuple[str, ...]:
    # "no" paling akhir: file jurnal sering punya kolom No (urutan) dan No Voucher sekaligus.
    return (field,) + tuple(p.ALIASES.get(field, ())) + _TAMBAHAN.get(field, ())


class BarisTerlaluBanyak(ValueError):
    """Satu sheet melewati batas baris. Journal Entry membacanya lagi dengan pembaca file besar (je_besar.py)."""


# ------------------------------------------------------------------ baca file
def _sel(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, (int, float, Decimal)):
        d = Decimal(str(v))
        if not d.is_finite():
            return ""
        s = format(d, "f")
        return Angka(s.rstrip("0").rstrip(".") if "." in s else s)
    return str(v).replace("\x00", "").strip()[:p.MAX_CELL]


def _baris(rows, maks: Optional[int] = None) -> List[Tuple[int, List[str]]]:
    """`maks` = batas baris berisi (Journal Entry memakai batas yang lebih besar). Baris kosong berformat di bawah tabel tidak ikut dihitung."""
    maks_baris, maks_scan = maks or MAX_ROWS, max(MAX_SCAN, 5 * (maks or 0))
    hasil = []
    for n, r in enumerate(rows, 1):
        if n > maks_scan:
            raise BarisTerlaluBanyak(f"A sheet has more than {maks_scan:,} rows. Split the file by month.")
        nilai = [_sel(v) for v in list(r)[:MAX_COLS]]
        while nilai and not nilai[-1]:
            nilai.pop()
        if nilai:
            hasil.append((n, nilai))
            if len(hasil) > maks_baris + HEADER_SCAN + 1000:
                raise BarisTerlaluBanyak(f"A sheet has more than {maks_baris:,} filled rows. Split the file by month.")
    return hasil


class _Tabel(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tabel: List[List[List[str]]] = []
        self.sel: Optional[List[str]] = None
        self.lebar = 1

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tabel.append([])
        elif tag == "tr" and self.tabel:
            self.tabel[-1].append([])
        elif tag in ("td", "th") and self.tabel and self.tabel[-1]:
            self.sel = []
            a = dict(attrs).get("colspan") or "1"
            self.lebar = min(int(a), MAX_COLS) if a.isdigit() else 1

    def handle_data(self, data):
        if self.sel is not None:
            self.sel.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.sel is not None:
            self.tabel[-1][-1] += [" ".join("".join(self.sel).split())] + [""] * (self.lebar - 1)
            self.sel = None


def _baca_html(raw: bytes) -> List[Dict[str, Any]]:
    t = _Tabel()
    t.feed(raw.decode("utf-8", errors="replace"))
    hasil = [dict(name=f"Table {i}", hidden=False, rows=_baris(r), error=None, csv=False) for i, r in enumerate(t.tabel, 1) if r]
    if not hasil:
        raise ValueError("No table was found in this file. Save it again as .xlsx, then retry.")
    return hasil


def baca_file(raw: bytes, filename: str, maks: Optional[int] = None, maks_mb: int = MAX_BYTES // 1048576, hanya: Optional[Callable[[str], bool]] = None) -> List[Dict[str, Any]]:
    """[{name, hidden, rows: [(nomor baris, sel)], error}]. `hanya` = sheet yang isinya perlu dibaca (nama -> ya/tidak); sheet lain
    dan, bila `hanya` diisi, sheet tersembunyi dikembalikan tanpa baris."""
    if not raw or len(raw) > maks_mb * 1048576:
        raise ValueError(f"Choose a file up to {maks_mb} MB.")
    ext = Path(filename).suffix.lower()
    if raw[:200].lstrip()[:1] == b"<" and ext in (".xls", ".xlsx", ".htm", ".html"):
        return _baca_html(raw)  # "Excel" yang diekspor aplikasi lain sering berisi tabel HTML
    if ext in (".csv", ".txt", ".tsv"):
        try:
            teks = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            teks = raw.decode("cp1252", errors="replace")
        awal = teks[:20000]
        pemisah = max((";", ",", "\t", "|"), key=lambda d: sum(b.count(d) for b in awal.splitlines()[:20]))
        try:
            return [dict(name=Path(filename).stem, hidden=False, rows=_baris(csv.reader(StringIO(teks, newline=""), delimiter=pemisah), maks), error=None, csv=True)]
        except csv.Error as e:
            raise ValueError("This CSV file could not be read. Save it again as CSV (UTF-8) or Excel.") from e
    if ext not in (".xlsx", ".xlsm"):
        raise ValueError("Use an Excel (.xlsx, .xls), CSV, text or PDF file.")
    try:
        with zipfile.ZipFile(BytesIO(raw)) as z:
            if len(z.infolist()) > 2000 or sum(x.file_size for x in z.infolist()) > max(150, 12 * maks_mb) * 1024 * 1024:
                raise ValueError("This workbook is too large to open safely. Split it by month.")
        nilai = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        rumus = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("This Excel file could not be opened. Open it in Excel, save it again as .xlsx, then retry.") from e
    hasil = []
    try:
        for ws in nilai.worksheets:
            item = dict(name=ws.title, hidden=ws.sheet_state != "visible", rows=[], error=None, csv=False)
            hasil.append(item)
            if p.norm(ws.title) in _RUJUKAN or hanya and (item["hidden"] or not hanya(ws.title)):
                continue
            ws.reset_dimensions()
            item["rows"] = _baris(ws.iter_rows(values_only=True), maks)
            # File yang dibuat program lain bisa menyimpan rumus tanpa hasilnya; nilainya akan terbaca kosong.
            ada = {n: r for n, r in item["rows"]}
            wr = rumus[ws.title]
            wr.reset_dimensions()
            jml = kosong = 0
            for n, r in enumerate(wr.iter_rows(), 1):
                for i, c in enumerate(r[:MAX_COLS]):
                    if c.data_type == "f":
                        jml += 1
                        isi = ada.get(n, [])
                        kosong += not (i < len(isi) and isi[i])
            if jml and jml == kosong:
                item["error"] = "Formulas on this sheet have no saved results. Open the file in Excel, save it, then upload again."
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("A sheet in this file could not be read. Open it in Excel, save it again as .xlsx, then retry.") from e
    finally:
        nilai.close()
        rumus.close()
    return hasil


# ------------------------------------------------------------------ kenali sheet
_MIRIP = {  # kata kunci dalam judul kolom, dipakai setelah nama persis & alias tidak ketemu
    "date": r"\b(tgl|tanggal|date)\b(?!.*(jatuh|tempo|due))", "reference": r"\b(no|nomor|number|id)\b.*\b(invoice|faktur|nota|bukti|voucher|jurnal|journal|dokumen|document|ref\w*|transaksi|transaction|struk|receipt|bill|kwitansi)\b|\b(invoice|faktur|nota|bukti|voucher|receipt|bill)\b.*\b(no|nomor|number|id)\b",
    "due_date": r"\b(jatuh tempo|due)\b", "customer_name": r"\b(customer|pelanggan|pembeli|client|klien|tamu|guest)\b(?!.*(kode|code|id|npwp|alamat))", "vendor": r"\b(vendor|supplier|pemasok|toko)\b(?!.*(kode|code|npwp|alamat))",
    "account": r"\b(kode|no|nomor|code)\b.*\b(akun|coa|account|rekening|perkiraan)\b", "account_name": r"\b(nama|name)\b.*\b(akun|account|perkiraan|rekening)\b",
    "tax_amount": r"\b(ppn|vat|pajak|tax|pb1)\b", "total_amount": r"\b(grand total|total akhir|total bayar|total tagihan)\b", "amount": r"\b(jumlah|nominal|nilai|amount|total|dpp|harga jual)\b(?!.*(barang|item|qty|unit))",
    "description": r"\b(keterangan|uraian|deskripsi|description|memo|catatan|rincian)\b", "product": r"\b(barang|produk|product|item|jasa)\b", "debit": r"\b(debit|debet)\b", "credit": r"\b(kredit|credit)\b",
}


def _mirip(module: str, headers: List[str], hasil: Dict[str, str], dipakai: set) -> None:
    boleh = FIELDS[module][0] + FIELDS[module][1]
    for f, pola in _MIRIP.items():
        if f in boleh and f not in hasil and not (f == "amount" and module == "journal-entry"):
            h = next((h for h in headers if h not in dipakai and re.search(pola, p.norm(h).replace("_", " "))), None)
            if h:
                hasil[f] = h
                dipakai.add(h)


def cocokkan(module: str, headers: List[str], kosong: frozenset = frozenset()) -> Dict[str, str]:
    """{field: judul kolom}. Setiap kolom dipakai sekali; field wajib memilih lebih dulu. `kosong` = kolom tanpa isi."""
    headers = [h for h in headers if h not in kosong]
    wajib, tambahan = FIELDS[module]
    normal = {}
    for h in headers:
        normal.setdefault(p.norm(h), h)
    hasil, dipakai = {}, set()
    urutan = wajib + tambahan
    for f in urutan:  # nama persis lebih dulu, supaya alias tidak merebut kolom field lain
        h = normal.get(f)
        if h:
            hasil[f] = h
            dipakai.add(h)
    for f in urutan:
        if f in hasil:
            continue
        for a in _aliases(f):
            h = normal.get(a)
            if h and h not in dipakai:
                hasil[f] = h
                dipakai.add(h)
                break
    _mirip(module, headers, hasil, dipakai)
    # "Total" di samping kolom pajak / harga satuan adalah total akhir, bukan nilai sebelum pajak.
    if module in ("sales", "purchase") and p.norm(hasil.get("amount", "")) in ("total", "total_harga") and ("tax_amount" in hasil or "unit_price" in hasil) and "total_amount" not in hasil:
        hasil["total_amount"] = hasil.pop("amount")
    # Kolom "PPN"/"Pajak" bisa berisi kode atau nominal; keduanya diputuskan dari isinya saat dibaca (lihat _pajak_nominal).
    # "ACCOUNT CODE | ACCOUNT": yang berjudul ACCOUNT saja adalah namanya.
    kode = next((normal[k] for k in ("account_code", "acc_code", "kode_akun", "account_no", "account_number", "acc_no", "no_akun", "nomor_akun", "no_account", "kode_coa", "coa_code") if k in normal), None)
    if module == "journal-entry" and kode and p.norm(hasil.get("account", "")) in ("account", "akun") and kode not in hasil.values():
        if "account_name" not in hasil:
            hasil["account_name"] = hasil["account"]
        hasil["account"] = kode
    if module == "journal-entry" and "account" not in hasil and "account_name" in hasil:
        hasil["account"] = hasil.pop("account_name")  # file hanya punya nama akun
    return hasil


def _kolom_kosong(headers: List[str], isi: List[Dict[str, Any]]) -> frozenset:
    return frozenset(h for i, h in enumerate(headers) if not any(r["cells"][i] for r in isi))


def _geser(headers: List[str], isi: List[Dict[str, Any]]) -> List[str]:
    """Judul tertulis satu kolom di kiri datanya (kolom pertama data kosong / nomor): geser supaya sejajar lagi."""
    def tanggal(i: int) -> float:
        nilai = [r["cells"][i] for r in isi if any(r["cells"])][:200] if i < len(headers) else []
        return sum(bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", rapikan_tanggal(v))) for v in nilai) / max(1, sum(bool(v) for v in nilai))
    i = next((headers.index(h) for m in MODULES for f, h in cocokkan(m, headers).items() if f == "date"), None)
    if i is None or i + 1 >= len(headers) or tanggal(i) > 0.2 or tanggal(i + 1) < 0.6:
        return headers
    return _judul(["", *headers[:-1]])


def sidik(headers: List[str]) -> str:
    """Tanda susunan kolom, untuk mengingat pilihan kolom pada file berikutnya."""
    return p.digest([p.norm(h) for h in headers])[:24]


def _judul(cells: List[str]) -> List[str]:
    hasil, ada = [], set()
    for i, c in enumerate(cells):
        nama = " ".join(str(c).split()) or f"Column {i + 1}"
        if re.fullmatch(r"(?:[A-Za-z] ){3,}[A-Za-z]?(?: ?\W+)?", nama + " "):   # "D E B I T" = "DEBIT"
            nama = re.sub(r"[^A-Za-z]", "", nama)
        dasar, k = nama, 2
        while p.norm(nama) in ada or not p.norm(nama):
            nama = f"{dasar} ({k})" if p.norm(dasar) else f"Column {i + 1}"
            k += 1
        ada.add(p.norm(nama))
        hasil.append(nama)
    return hasil


def _modul_dari_nama(nama: str) -> Optional[str]:
    n = p.norm(nama)
    for m, daftar in _NAMA_SHEET.items():
        if n in daftar:
            return m
    for m, daftar in _NAMA_SHEET.items():  # "Sales Jan 2026", "01 Pembelian"
        if set(n.split("_")) & {a for a in daftar if "_" not in a and (len(a) > 3 or a == "kas")}:
            return m
    return None


def _jurnal(headers: List[str]) -> bool:
    m = cocokkan("journal-entry", headers)
    if all(k in m for k in ("account", "debit", "credit")):
        return True
    # Satu kolom nominal + tanda D/K. Mutasi rekening juga berbentuk begini, tetapi punya kolom saldo.
    return all(k in m for k in ("date", "account", "dc", "amount")) and not any(p.norm(h).startswith(("saldo", "balance")) for h in headers)


# Kata di nama sheet yang baru dipakai bila nama baku dan kolomnya tidak memberi petunjuk.
_KATA_SHEET = {"purchase": {"pengeluaran", "belanja", "biaya", "expense", "expenses", "beban"}, "sales": {"pemasukan", "pendapatan", "omzet", "omset", "income", "revenue"}}


def _modul_dari_kata(nama: str, headers: List[str]) -> Optional[str]:
    kata = set(p.norm(nama).split("_"))
    cocok = [m for m, daftar in _KATA_SHEET.items() if kata & daftar]
    if len(cocok) != 1:
        return None
    return cocok[0] if {"date", "amount"} <= set(cocokkan(cocok[0], headers)) else None


def _modul_dari_kolom(headers: List[str]) -> Optional[str]:
    n = {p.norm(h) for h in headers}
    ada = lambda f: bool(n & set(_aliases(f)))
    if "type_key" in n and "subtype" in n:
        return "other"
    if ada("bank_account") and (n & {"offset_account", "akun_lawan", "contra_account"} or "direction" in n):
        return "bank-cash"
    if _jurnal(headers) or ada("debit_account") and ada("credit_account"):
        return "journal-entry"
    if ada("vendor") or n & set(p.ALIASES["expense_account"]) | n & {"expense", "pengeluaran", "akun_biaya", "biaya"}:
        return "purchase"
    if ada("customer_name") or ada("customer_code") or ada("product") and (ada("unit_price") or ada("total_amount")) or n & {"sales", "penjualan", "omzet", "omset", "pendapatan", "net_sales", "gross_sales"}:
        return "sales"
    return None


def _cari_judul(rows: List[Tuple[int, List[str]]], module: Optional[str]) -> Optional[int]:
    """Indeks baris judul kolom: baris teks yang paling banyak dikenali, minimal 3 kolom."""
    terbaik, skor = None, 2
    for i, (_, sel) in enumerate(rows[:HEADER_SCAN]):
        if sum(isinstance(c, Angka) for c in sel) > 1:
            continue
        judul = _judul(sel)
        s = max(len(cocokkan(m, judul)) for m in ((module,) if module else MODULES))
        if s > skor:
            terbaik, skor = i, s
    return terbaik


def kenali(sheets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Bagian-bagian yang bisa diimpor. Bagian dengan module None dilewati (alasannya di `reason`)."""
    hasil = []
    for i, sh in enumerate(sheets):
        nama = p.norm(sh["name"])
        dasar = dict(id=str(i), sheet=sh["name"], module=None, split=None, reason=None, kosong=frozenset(), sig="", headers=[], rows=[], header_row=None, mapping={}, csv=sh.get("csv", False))
        if nama in _RUJUKAN:
            hasil.append({**dasar, "reason": "Reference list, nothing to import."})
            continue
        if not sh["rows"]:
            hasil.append({**dasar, "reason": "Empty sheet."})
            continue
        if sh["error"]:
            hasil.append({**dasar, "reason": sh["error"]})
            continue
        dari_nama = _modul_dari_nama(sh["name"])
        j = _cari_judul(sh["rows"], None)
        if j is None:
            hasil.append({**dasar, "reason": "Summary report: it shows totals, not transactions." if _LAPORAN.search(nama)
                          else "No transaction columns found (for example Date, Reference, Amount)."})
            continue
        lebar = max(len(r) for _, r in sh["rows"][j:])
        headers = _judul((sh["rows"][j][1] + [""] * lebar)[:lebar])
        isi = [dict(row=n, cells=(r + [""] * lebar)[:lebar]) for n, r in sh["rows"][j + 1:]]
        headers = _geser(headers, isi)
        kosong = _kolom_kosong(headers, isi)
        dasar.update(headers=headers, kosong=kosong, sig=sidik(headers), header_row=sh["rows"][j][0], rows=isi)
        if not isi:
            hasil.append({**dasar, "reason": "No rows below the column titles."})
            continue
        # Sheet campuran: kolom "module" menentukan tujuan tiap baris. Daftar jurnal tidak dipecah dengan cara ini.
        kolom = None
        if not dari_nama:
            for k, h in enumerate(headers):
                if p.norm(h) in _KOLOM_MODUL and (p.norm(h) in _KOLOM_MODUL[:4] or not _jurnal(headers)):
                    dikenal = {_modul_dari_nama(r["cells"][k]) for r in isi if r["cells"][k]}
                    if dikenal - {None}:
                        kolom = k
                        break
        if kolom is not None:
            pecah: Dict[Any, List[Dict[str, Any]]] = {}
            akhir = None
            for r in isi:
                v = r["cells"][kolom]
                kunci = (_modul_dari_nama(v) or v) if v else akhir
                akhir = kunci
                if kunci is not None:
                    pecah.setdefault(kunci, []).append(r)
            for kunci, baris in pecah.items():
                m = kunci if kunci in MODULES else None
                hasil.append({**dasar, "id": f"{i}:{kunci}", "split": MODULE_LABEL.get(kunci, kunci), "module": m, "rows": baris,
                              "mapping": cocokkan(m, headers, kosong) if m else {},
                              "reason": None if m else f'"{kunci}" is not one of Sales, Purchase, Cash & Bank, Journal Entry or Other.'})
            continue
        # Judul kolom lebih kuat daripada nama sheet bila isinya jelas daftar jurnal (mis. sheet "Kas" berisi debit/kredit per akun).
        dari_kolom = _modul_dari_kolom(headers)
        m = dari_nama or dari_kolom
        buku_kas = dari_nama == "bank-cash" and any(p.norm(h).startswith(("saldo", "balance")) for h in headers)
        if dari_kolom == "journal-entry" and dari_nama not in (None, "other") and not buku_kas:
            m = "journal-entry"
        if m is None:
            m = _modul_dari_kata(sh["name"], headers)
        if m is None and _LAPORAN.search(nama):
            dasar["reason"] = "Summary report: it shows totals, not transactions."
        elif m is None:
            dasar["reason"] = "Choose where this sheet goes, or leave it out."
        elif sh["hidden"]:
            m, dasar["reason"] = None, "Hidden sheet, left out."
        hasil.append({**dasar, "module": m, "mapping": cocokkan(m, headers, kosong) if m else {}})
    return hasil


# ------------------------------------------------------------------ rapikan isi
def rapikan_uang(v: str) -> str:
    """'Rp 1.500.000,50' / '1,500,000.50' / 1500000.5 -> '1500000.50'. Yang tidak jelas dikembalikan apa adanya (ditolak validasi)."""
    s = str(v).strip()
    if not s or s in ("-", "–"):
        return ""
    if not isinstance(v, Angka):
        s = re.sub(r"(?i)\s*(idr|rupiah)$|(?<=\d)\s*(db|cr|dr|k|d)\.?$|,-$", "", s)
    if isinstance(v, Angka):
        try:
            return format(Decimal(s).quantize(Decimal(".01"), rounding=ROUND_HALF_UP), "f")
        except InvalidOperation:
            return s
    t = re.sub(r"^(rp\.?|idr)\s*|\s*(idr)$", "", s, flags=re.I).replace(" ", "").replace("\u00a0", "")
    if t in ("-", ""):
        return ""
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d{1,2})?", t):
        return t.replace(".", "").replace(",", ".")
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d{1,2})?", t):
        return t.replace(",", "")
    if re.fullmatch(r"\d+,\d{1,2}", t):
        return t.replace(",", ".")
    return t


def rapikan_tanggal(v: str) -> str:
    """Tanggal teks dibaca hari-bulan-tahun (kebiasaan Indonesia)."""
    s = str(v).strip()
    if isinstance(v, Angka) and re.fullmatch(r"\d{5}", s) and 30000 <= int(s) <= 80000:
        return (date(1899, 12, 30) + timedelta(days=int(s))).isoformat()
    s = re.sub(r"^(?i:senin|selasa|rabu|kamis|jumat|jum'at|sabtu|minggu|mon|tue|wed|thu|fri|sat|sun)[a-z]*[,.]?\s+", "", s)
    s = re.sub(r"[ T,]+\d{1,2}[:.]\d{2}([:.]\d{2})?(\.\d+)?\s*(am|pm|wib|wita|wit)?$", "", s, flags=re.I)
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T].*)?", s)
    if m:
        y, b, h = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[-/. ]+([A-Za-z]+|\d{1,2})[-/., ]+(\d{4}|\d{2})", s)
        if not m:
            return s
        h, y = int(m[1]), int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        b = int(m[2]) if m[2].isdigit() else _BULAN.get(m[2].lower(), 0)
    try:
        return date(y, b, h).isoformat()
    except ValueError:
        return s


def _pajak(v: str) -> str:
    n = p.norm(v)
    if n in p.TAX_CODES or not n:
        return n
    if n in ("non", "none", "no", "tidak", "non_vat", "no_vat", "tanpa_ppn", "0", "bebas"):
        return "non_ppn"
    if n in ("11", "ppn11", "11_", "vat_11", "0_11"):
        return "ppn_11"
    if n in ("12", "ppn12", "12_", "vat_12", "0_12"):
        return "ppn_12"
    return str(v)


_ARAH = {"receipt": ("receipt", "in", "masuk", "terima", "penerimaan", "uang_masuk", "money_in", "cash_in", "received"),
         "payment": ("payment", "out", "keluar", "bayar", "pembayaran", "pengeluaran", "uang_keluar", "money_out", "cash_out", "paid")}


def _arah(v: str) -> str:
    n = p.norm(v)
    return next((k for k, ks in _ARAH.items() if n in ks), str(v))


TANPA_AKUN = "{} account (not in the file)"


def _lengkapi(module: str, v: Dict[str, str], bawaan: Dict[str, Any], catatan: List[str], peringatan: List[str]) -> None:
    """Isi kolom kosong dari pengaturan perusahaan / master customer. Setiap isian ditulis di catatan."""
    akun = bawaan.get("accounts", {})

    def isi(field: str, nilai: Optional[str], ket: str) -> None:
        if not v.get(field) and nilai:
            v[field] = nilai
            catatan.append(ket)

    def isi_akun(field: str, kunci: str, nama: str) -> None:
        if akun.get(kunci):
            isi(field, akun[kunci], f"{nama} account {akun[kunci]} was filled in by the app.")
        else:  # belum ada pengaturannya: muncul di Match the accounts, cukup dipilih sekali
            v[field] = v.get(field) or TANPA_AKUN.format(nama)

    if module in ("sales", "purchase"):
        nominal = _des(v.get("tax_amount")) > 0
        if nominal:
            v["tax_code"], v["tax_inclusive"] = "non_ppn", "no"  # pajaknya memakai nominal dari file, bukan dihitung ulang
        elif not v.get("tax_code"):
            v["tax_code"] = "non_ppn"
            if not bawaan.get("tanpa_pajak"):
                peringatan.append("No tax code in the file: recorded without VAT.")
        v["tax_inclusive"] = v.get("tax_inclusive") or "no"
        kena = nominal or v["tax_code"] in ("ppn_11", "ppn_12")
    if module == "sales":
        cu = bawaan.get("customers", {}).get(" ".join((v.get("customer_code") or v.get("customer_name") or "").casefold().split()), {})
        if not (v.get("customer_name") or v.get("customer_code")):
            v["customer_name"] = "Cash Sales"
            peringatan.append("No customer in the file: recorded for Cash Sales.")
        if not v.get("product"):
            v["product"] = v.get("description") or "Sales"
        isi("payment_terms", cu.get("terms") or "30 days", "Payment terms from the customer record." if cu.get("terms") else "Payment terms set to 30 days.")
        isi("branch", bawaan.get("branch") or "Head Office", f"Branch set to {bawaan.get('branch') or 'Head Office'}.")
        isi_akun("ar_account", "account_receivable", "Receivable")
        isi_akun("revenue_account", "sales_revenue", "Revenue")
        if kena:
            isi_akun("tax_account", "sales_tax_payable", "Output VAT")
    elif module == "purchase":
        if not v.get("vendor"):
            v["vendor"] = "Various Vendors"
            peringatan.append("No vendor in the file: recorded for Various Vendors.")
        if not v.get("description"):
            v["description"] = f"Purchase {v.get('reference', '')}".strip()
        isi("invoice_number", v.get("reference"), "Vendor invoice number set to the document number.")
        isi_akun("ap_account", "account_payable", "Payable")
        isi_akun("expense_account", "purchase_cogs", "Expense")
        if kena:
            isi_akun("tax_account", "purchase_tax_receivable", "Input VAT")
    if module == "bank-cash":
        for f, nama in (("bank_account", "Cash or bank"), ("offset_account", "Contra")):
            v[f] = v.get(f) or TANPA_AKUN.format(nama)
    if module not in ("sales", "purchase") and not v.get("description"):
        v["description"] = v.get("party") or v.get("counterparty") or v.get("reference") or ""


_PESAN = (
    (re.compile(r"Header field (\w+) must be repeated consistently on every line\."), lambda m: f"Lines with this document number have different values for {m[1].replace('_', ' ')}."),
    (re.compile(r"Journal must contain at least two rows and balance exactly\."), lambda m: "Debit and credit are not equal."),
    (re.compile(r"(Row \d+) (\w+): Use YYYY-MM-DD\."), lambda m: f"{m[1]}: {m[2].replace('_', ' ')} is not a valid date (use 2026-01-31 or 31/01/2026)."),
    (re.compile(r"(Row \d+) (\w+): Use plain non-negative decimal.*"), lambda m: f"{m[1]}: {m[2].replace('_', ' ')} is not a valid amount."),
    (re.compile(r"(Row \d+) (\w+): Amount must be positive.*"), lambda m: f"{m[1]}: {m[2].replace('_', ' ')} is empty or zero."),
    (re.compile(r"(Row \d+): (\w+) is required\."), lambda m: f"{m[1]}: {m[2].replace('_', ' ')} is empty."),
    (re.compile(r"(Row \d+): explicitly use non_ppn, ppn_11 or ppn_12\."), lambda m: f"{m[1]}: tax code must be non_ppn, ppn_11 or ppn_12."),
    (re.compile(r"(Row \d+): tax account required for taxable line\."), lambda m: f"{m[1]}: no VAT account. Add a tax account column or set it in Settings > Account Mapping."),
    (re.compile(r"Account (.+) is missing or ambiguous in the selected company\."), lambda m: f"Account {m[1]} is not in the Chart of Accounts."),
    (re.compile(r"Future accounting dates are not allowed in this import\."), lambda m: "The date is in the future."),
    (re.compile(r"Tax amounts calculated using existing native invoice rules\..*"), lambda m: "VAT was calculated by the app. Compare it with the tax invoice."),
    (re.compile(r"Journal uses trade control (.+); it does not allocate.*"), lambda m: f"Uses receivable/payable account {m[1]} without an invoice, so it will not show in Accounts Receivable / Payable."),
    (re.compile(r"Another (cash transaction|row in this batch) has (?:the )?same bank, date, direction and amount; .*"), lambda m: f"{'Another transaction in the app' if m[1].startswith('cash') else 'Another row in this file'} has the same account, date and amount. Make sure it is not a duplicate."),
    (re.compile(r"Account (.+) has unexpected classification (.+)\."), lambda m: f"Account {m[1]} is {m[2].lower()}, which does not fit this column."),
    (re.compile(r"One row per reference for this module\."), lambda m: "This document number is used on more than one row."),
)
_AKUN_BAWAAN = {"ar_account": "receivable", "revenue_account": "revenue", "ap_account": "payable", "expense_account": "expense"}


def pesan(s: str) -> str:
    m = re.fullmatch(r"(Row \d+): (\w+) is required\.", s)
    if m and m[2] in _AKUN_BAWAAN:
        return f"{m[1]}: no {_AKUN_BAWAAN[m[2]]} account. Add an account column or set it in Settings > Account Mapping."
    if m and m[2] == "customer_code":
        return f"{m[1]}: customer is empty."
    for pola, ganti in _PESAN:
        m = pola.fullmatch(s)
        if m:
            return ganti(m)
    return s


def _nomor_jurnal(ref: str, tgl: str) -> str:
    """Jurnal bernomor urut saja (1, 2, 3...) akan bentrok antar bulan, jadi diberi periode."""
    return f"JV-{tgl[:4]}{tgl[5:7]}-{int(ref):04d}" if re.fullmatch(r"\d{1,6}", ref) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", tgl) else ref


UANG = ("amount", "total_amount", "tax_amount", "unit_price", "discount", "debit", "credit", "amount_in", "amount_out")


def _des(v: Any) -> Decimal:
    try:
        return Decimal(v or 0)
    except InvalidOperation:
        return Decimal(0)


def _nominal(v: Dict[str, Any], bersih: Dict[str, str]) -> None:
    """Nilai sebelum pajak dari kolom yang ada: amount, atau qty x harga - diskon, atau total - pajak. Kolom PPN berisi nominal dikenali di sini."""
    kode = str(v.get("tax_code") or "")
    if "tax_amount" not in bersih and _des(rapikan_uang(v.get("tax_code", ""))) > 100:  # kolom "PPN" berisi rupiah, bukan tarif
        bersih["tax_amount"] = rapikan_uang(v["tax_code"])
        v["tax_code"] = ""
    elif bersih.get("tax_amount") and not re.fullmatch(r"\d+(\.\d+)?", bersih["tax_amount"]) or (bersih.get("tax_amount") in ("11", "11.00", "12", "12.00", "0.11", "0.12") and not kode):
        v["tax_code"] = v.get("tax_code") or v["tax_amount"]  # kolom "PPN" berisi kode / tarif
        bersih["tax_amount"] = ""
    pajak = _des(bersih.get("tax_amount"))
    if not _des(bersih.get("amount")):
        qty, harga = _des(rapikan_uang(v.get("quantity", ""))), _des(bersih.get("unit_price"))
        if qty and harga:
            bersih["amount"] = format((qty * harga - _des(bersih.get("discount"))).quantize(Decimal(".01"), rounding=ROUND_HALF_UP), "f")
        elif _des(bersih.get("total_amount")):
            bersih["amount"] = format(_des(bersih["total_amount"]) - pajak, "f")
    v["amount"], v["tax_amount"] = bersih.get("amount", ""), format(pajak, "f") if pajak else ""
    bersih["tax_amount"] = v["tax_amount"]


def _sisi(v: Dict[str, Any]) -> None:
    """Jurnal dengan satu kolom nominal + penanda D/K."""
    if v.get("debit") or v.get("credit") or "dc" not in v:
        return
    n = p.norm(v["dc"])
    if n[:1] in ("d", "k", "c") and v.get("amount"):
        v["debit"], v["credit"] = (v["amount"], "") if n[:1] == "d" else ("", v["amount"])


def _pecah_dua_sisi(module: str, v: Dict[str, str]) -> List[Dict[str, str]]:
    """Jurnal satu baris (akun debit, akun kredit, nominal) menjadi dua baris."""
    if module != "journal-entry" or not (v.get("debit_account") and v.get("credit_account")):
        return [v]
    return [{**v, "account": v["debit_account"], "debit": v.get("amount", ""), "credit": ""}, {**v, "account": v["credit_account"], "debit": "", "credit": v.get("amount", "")}]


def _nomor_isi(awalan: str, tgl: str, isi: List[Any], ada: Dict[str, int]) -> str:
    """Nomor untuk dokumen tanpa nomor. Dibentuk dari isinya, jadi file yang diunggah ulang menghasilkan nomor yang sama."""
    bulan = tgl[:4] + tgl[5:7] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", tgl) else "000000"
    ref = f"{awalan}-{bulan}-{sha256(repr([str(x) for x in isi]).encode()).hexdigest()[:6].upper()}"
    ada[ref] = ada.get(ref, 0) + 1
    return ref if ada[ref] == 1 else f"{ref}-{ada[ref]}"


def _jurnal_tanpa_nomor(rows: List[Dict[str, Any]], idx: Dict[str, int]) -> Dict[int, str]:
    """{baris: nomor}. Baris kosong / judul / total memisahkan blok. Bila tiap tanggal di dalam blok seimbang sendiri, blok dibagi
    per tanggal (tanggalnya sering berselang-seling). Setelah itu jurnal ditutup setiap kali debit = kredit."""
    hasil: Dict[int, str] = {}
    ada: Dict[str, int] = {}

    def pecah(baris: List[Dict[str, Any]]) -> None:
        kumpul: List[Dict[str, Any]] = []
        for x in baris:
            kumpul.append(x)
            if len(kumpul) > 1 and sum(y["d"] - y["c"] for y in kumpul) == 0:
                beri(kumpul)
                kumpul = []
        if kumpul:
            beri(kumpul)

    def beri(kumpul: List[Dict[str, Any]]) -> None:
        tgl = kumpul[0]["t"]
        ref = _nomor_isi("JV", tgl, [tgl, *[(x["a"], format(x["d"], "f"), format(x["c"], "f"), x["k"]) for x in kumpul]], ada)
        hasil.update({x["n"]: ref for x in kumpul})

    def tutup(blok: List[Dict[str, Any]]) -> None:
        per: Dict[str, List[Dict[str, Any]]] = {}
        for x in blok:
            per.setdefault(x["t"], []).append(x)
        if all(sum(x["d"] - x["c"] for x in xs) == 0 for xs in per.values()):
            for xs in per.values():
                pecah(xs)
        elif blok:
            pecah(blok)

    blok: List[Dict[str, Any]] = []
    for r in rows:
        ambil = lambda k: str(r["cells"][idx[k]]) if k in idx else ""
        try:
            if "debit" in idx and "credit" in idx:
                d, c = (Decimal(rapikan_uang(r["cells"][idx[k]]) or 0) for k in ("debit", "credit"))
            else:
                n = Decimal(rapikan_uang(r["cells"][idx["amount"]]) or 0) if "amount" in idx else Decimal(0)
                d, c = (n, Decimal(0)) if p.norm(ambil("dc"))[:1] == "d" else (Decimal(0), n)
        except InvalidOperation:
            d = c = Decimal(0)
        if not ambil("account") or not (d or c) or _JUMLAH.match(next((x for x in r["cells"] if x), "")):
            tutup(blok)
            blok = []
            continue
        if blok and r["row"] != blok[-1]["n"] + 1:
            tutup(blok)
            blok = []
        t = rapikan_tanggal(r["cells"][idx["date"]] if "date" in idx else "") or (blok[-1]["t"] if blok else "")
        blok.append(dict(n=r["row"], t=t, a=ambil("account"), k=ambil("description"), d=d, c=c))
    tutup(blok)
    return hasil


def susun_dokumen(module: str, bagian: Dict[str, Any], mapping: Dict[str, str], bawaan: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[int]]:
    """(dokumen siap validasi modul, nomor baris yang dilewati karena bukan transaksi)."""
    wajib, tambahan = FIELDS[module]
    if not isinstance(mapping, dict) or set(mapping) - set(wajib + tambahan) - {"reader_problem", "reader_note"}:
        raise ValueError("Unknown column mapping.")
    tetap = {f: h[1:].strip() for f, h in mapping.items() if isinstance(h, str) and h.startswith("=")}  # satu nilai untuk semua baris
    semua_peta, mapping = mapping, {f: h for f, h in mapping.items() if f not in tetap}
    if any(h not in bagian["headers"] for h in mapping.values()):
        raise ValueError("A mapped column no longer exists in the file.")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("One column cannot be used for two fields.")
    kurang = kolom_kurang(module, semua_peta)
    if kurang:
        raise ValueError(f"{bagian['sheet']}: choose a column for " + ", ".join(k.replace("_", " ") for k in kurang) + ".")
    idx = {f: bagian["headers"].index(h) for f, h in mapping.items()}
    semua = p.SCHEMAS[module][0] + p.SCHEMAS[module][1]
    kepala = [k for k in ("reference", "date") + tuple(p.GROUP_HEADER.get(module, ())) + ("customer_name", "party", "invoice_number") if k in idx]
    # Akun bank & akun lawan ada di tiap baris Cash & Bank, jadi tidak pernah diwarisi.
    isi_baris = {"sales": ("product", "description", "amount"), "purchase": ("description", "expense_account", "amount"), "journal-entry": ("account", "debit_account")}
    baris, lewat, asal, sebelum = [], [], {}, None
    dua_sisi = "debit_account" in idx and "credit_account" in idx
    nomor = _jurnal_tanpa_nomor(bagian["rows"], idx) if module == "journal-entry" and "reference" not in idx and not dua_sisi else None
    nomor_kas: Dict[str, int] = {}
    for r in bagian["rows"]:
        v = {f: r["cells"][i] for f, i in idx.items()}
        if nomor is not None:
            v["reference"] = nomor.get(r["row"], "")
        if "dc" in v or "amount" in v and module == "journal-entry":
            _sisi(v)
        pertama = next((c for c in r["cells"] if c), "")
        kosong = not v.get("reference") and not v.get("date")
        uang = [k for k in UANG if k in v]
        bersih = {k: rapikan_uang(v[k]) for k in uang}
        if module in ("sales", "purchase"):
            _nominal(v, bersih)
            uang = [k for k in ("amount",) if bersih.get(k)] or uang
        elif module == "bank-cash" and bersih.get("amount", "").lstrip("(").startswith("-") or module == "bank-cash" and bersih.get("amount", "").startswith("("):
            bersih["amount"] = rapikan_uang(re.sub(r"[()\-]", "", bersih["amount"]))
            v["direction"] = v.get("direction") or "payment"
        elif module == "bank-cash" and bersih.get("amount") and "direction" not in idx and "amount_in" not in idx:
            v["direction"] = "receipt"
        tanpa_nilai = all(re.fullmatch(r"0*(\.0*)?", bersih[k]) for k in uang)
        if (_JUMLAH.match(pertama) and not TANGGAL.fullmatch(rapikan_tanggal(v.get("date", "")))) or (kosong and (sebelum is None or not any(v.get(k) for k in isi_baris.get(module, ())) or tanpa_nilai)) \
                or (module == "journal-entry" and tanpa_nilai):
            lewat.append(r["row"])
            continue
        if module in isi_baris and sebelum is not None and not bagian.get("entries") and (not v.get("reference") or v["reference"] == sebelum.get("reference")):
            for k in kepala + (["tax_code"] if not v.get("tax_amount") else []):
                v[k] = v.get(k) or sebelum.get(k, "")
        sebelum = dict(v)
        if any(tetap.values()):
            v.update({f: x for f, x in tetap.items() if x and not v.get(f)})
        v.update(bersih)
        for k in ("date", "due_date"):
            if v.get(k):
                v[k] = rapikan_tanggal(v[k])
        for k in v:
            v[k] = str(v[k])
        catatan, peringatan = [], []
        if nomor is not None:
            catatan.append("The file has no voucher number: lines were grouped until debit equals credit, and the app created the number.")
        if dua_sisi and not v.get("reference"):
            v["reference"] = _nomor_isi("JV", v.get("date", ""), [v.get(x, "") for x in ("date", "debit_account", "credit_account", "amount", "description")], nomor_kas)
            catatan.append("The file has no voucher number, so the app created one.")
        if module == "journal-entry":
            v["reference"] = _nomor_jurnal(v.get("reference", ""), v.get("date", ""))
        if module == "bank-cash":
            masuk, keluar = Decimal(0), Decimal(0)
            try:
                masuk, keluar = Decimal(v.get("amount_in") or 0), Decimal(v.get("amount_out") or 0)
            except InvalidOperation:
                pass
            if not v.get("amount") and (masuk > 0) != (keluar > 0):
                v["amount"], v["direction"] = (v["amount_in"], "receipt") if masuk > 0 else (v["amount_out"], "payment")
            v["direction"] = _arah(v.get("direction", ""))
            if not v.get("description"):
                v["description"] = v.get("counterparty") or ("Money in" if v["direction"] == "receipt" else "Money out")
            if not v.get("reference"):
                v["reference"] = _nomor_isi("CB", v.get("date", ""), [v.get(x, "") for x in ("date", "bank_account", "offset_account", "direction", "amount", "description")], nomor_kas)
                catatan.append("The file has no document number, so the app created one.")
        if module in ("sales", "purchase"):
            if bersih.get("amount", "").startswith(("-", "(")) and not v.get("reader_problem"):
                v["reader_problem"] = "Negative amount (refund or return). Enter it on the page itself."
            v["tax_code"] = _pajak(v.get("tax_code", "")) or ("non_ppn" if "tax_amount" in idx else "")
            if not v.get("reference"):
                kunci = ("date", "customer_name", "customer_code", "product", "description", "amount") if module == "sales" else ("date", "vendor", "description", "amount")
                v["reference"] = _nomor_isi("SI" if module == "sales" else "PB", v.get("date", ""), [v.get(x, "") for x in kunci], nomor_kas)
                catatan.append("The file has no document number, so the app created one.")
        _lengkapi(module, v, bawaan, catatan, peringatan)
        asal[r["row"]] = dict(tax=v.get("tax_amount", ""), masalah=v.get("reader_problem", ""), pesan=v.get("reader_note", ""), name=v.get("customer_name", ""), code=v.get("customer_code", ""), party=v.get("party", ""), akun=v.get("account_name", ""), inv=v.get("invoice_number", ""),
                              catatan=catatan, peringatan=peringatan)
        if module == "sales" and not v.get("customer_code"):
            v["customer_code"] = "-" if v.get("customer_name") else ""
        for x in _pecah_dua_sisi(module, v):
            baris.append(dict(row=r["row"], cells=[x.get(k, "") for k in semua]))
    if not baris:
        return [], lewat
    if "tax_account" in semua:  # sebagian baris kena pajak, sebagian tidak: akun pajaknya tetap satu per dokumen
        ir, it = semua.index("reference"), semua.index("tax_account")
        akun_pajak = {b["cells"][ir]: b["cells"][it] for b in baris if b["cells"][it]}
        for b in baris:
            b["cells"][it] = akun_pajak.get(b["cells"][ir], "")
    dokumen = p.mapped_groups(module, dict(headers=list(semua), rows=baris), {k: k for k in semua}, MAX_DOCS, MAX_LINES)
    for g in dokumen:
        cat, per, masalah = [], [], []
        for r in g["rows"]:
            a = asal[r["row"]]
            cat += a["catatan"]
            per += a["peringatan"] + ([a["pesan"]] if a["pesan"] else [])
            if a["masalah"]:
                masalah.append(a["masalah"])
            if module in ("sales", "purchase"):
                r["values"]["tax_amount"] = a["tax"]
            if module == "sales":
                r["values"]["customer_code"], r["values"]["customer_name"] = a["code"], a["name"]
            if module == "journal-entry":
                r["values"].update(party=a["party"], invoice_number=a["inv"], account_name=a["akun"])
        if module == "sales" and len({(r["values"]["customer_code"], r["values"]["customer_name"]) for r in g["rows"]}) > 1:
            g["errors"].append("Lines with this document number have different customers.")
        kosong = {m.groups() for m in (re.fullmatch(r"(Row \d+): (\w+) is required\.", e) for e in g["errors"]) if m}
        g["errors"] = [e for e in g["errors"] if not ((m := re.match(r"(Row \d+) (\w+): Use ", e)) and m.groups() in kosong)]
        # Masalah dari pembaca format menjelaskan sebabnya; pesan turunannya (nominal kosong, dsb.) tidak perlu.
        g["errors"] = list(dict.fromkeys(masalah or [pesan(e) for e in g["errors"]]))
        g["warnings"] = list(dict.fromkeys(g["warnings"] + per))
        g["notes"] = list(dict.fromkeys(cat))
    return dokumen, lewat


def kolom_kurang(module: str, mapping: Dict[str, str]) -> List[str]:
    kurang = [k for k in FIELDS[module][0] if not mapping.get(k) or mapping[k] == "="]
    if module in ("sales", "purchase") and ("total_amount" in mapping or {"quantity", "unit_price"} <= set(mapping)):
        kurang = [k for k in kurang if k != "amount"]
    if module == "journal-entry":
        if {"debit_account", "credit_account", "amount"} <= set(mapping):
            kurang = [k for k in kurang if k == "date"]
        elif {"amount", "dc"} <= set(mapping):
            kurang = [k for k in kurang if k not in ("debit", "credit")]
    if module == "bank-cash" and not ("amount" in mapping or {"amount_in", "amount_out"} & set(mapping)):
        kurang.append("amount")
    return kurang
