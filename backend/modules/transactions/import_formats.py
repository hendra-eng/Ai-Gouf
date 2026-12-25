"""Import Center: mencoba semua cara membaca satu file, lalu menyerahkan hasilnya sebagai tabel biasa.

Urutan:
  1. Template milik perusahaan ini (Settings / seed per klien) untuk Sales, Purchase, Journal Entry.
  2. Pustaka format bersama (import_format_library.json): resep semua klien tanpa akun dan nama kliennya, sehingga laporan
     dengan bentuk yang sama terbaca untuk perusahaan mana pun.
  3. Rekening koran / buku kas (PDF, Excel, CSV) -> Cash & Bank > Source Data.
  4. Pembaca umum: sheet transaksi apa pun (import_package_policy) dan laporan keuangan (import_reports).

Satu file bisa terbaca dengan lebih dari satu cara; tiap cara menjadi satu "reading" dan pengguna bisa menggantinya.
Tidak ada yang disimpan di sini.
"""
from __future__ import annotations

import json
import threading
import time
from collections import OrderedDict
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..logging_config import get_module_logger
from . import bank_statement_extractor as bx
from . import import_package_policy as k
from . import import_reports as lap
from . import journal_entry_import_v1 as je
from . import purchase_import_v1 as pb
from . import sales_import_v1 as sl

logger = get_module_logger("transactions_import_formats")
PUSTAKA: List[Dict[str, Any]] = json.loads((Path(__file__).parent / "import_format_library.json").read_text(encoding="utf-8"))
JENIS = {
    "monthly_daily_matrix": "Daily sales recap", "monthly_rent_roll": "Monthly rent list", "multi_sheet_line_items": "Sales notes per customer",
    "monthly_block_invoice_register": "Invoice register", "flat_grouped_by_key": "Sales detail report", "category_summary": "Sales by category",
    "sectioned_by_customer_header": "Sales by customer", "grouped_invoice_report": "Sales invoice report", "grouped_invoice_report_pdf": "Sales invoice report (PDF)",
    "daily_channel_recap": "Hotel channel recap", "monthly_income_list": "Guest income list",
    "monthly_petty_cash_ledger": "Petty cash expenses", "flat_grouped_purchase_report": "Purchase detail report", "grouped_purchase_report": "Purchase invoice report",
    "blank_separated_journal": "Adjustment journal", "flat_grouped_by_voucher": "Journal by voucher", "month_matrix_journal": "Payroll journal",
}
BANK = "bank-feed"


def _sintetis(id_: str, sheet: str, module: str, headers: List[str], fields: List[str], isi: List[List[Any]], catatan: str) -> Dict[str, Any]:
    rows = [dict(row=n, cells=[c if isinstance(c, str) else k._sel(c) for c in r]) for n, r in enumerate(isi, 1)]
    kosong = k._kolom_kosong(headers, rows)
    return dict(id=id_, sheet=sheet, module=module, split=None, reason=None, header_row=None, headers=headers, rows=rows, kosong=kosong, sig=k.sidik([sheet, *headers]),
                mapping={f: h for f, h in zip(fields, headers) if h not in kosong or f in k.FIELDS[module][0]}, csv=False, note=catatan, entries=True)


def _dari_sales(hasil: List[Dict[str, Any]], label: str, asal: str) -> Optional[Dict[str, Any]]:
    isi = []
    for r in hasil:
        dpp, ppn = Decimal(str(r.get("dpp") or 0)), Decimal(str(r.get("ppn") or 0))
        sah, info = r.get("is_valid"), str(r.get("validation_notes") or "")
        if not dpp and not ppn and sah:
            continue
        isi.append([r.get("tanggal"), str(r.get("no_invoice") or ""), str(r.get("nama_customer") or ""), str(r.get("cabang") or ""), f"Sales {r.get('no_invoice') or ''}".strip(),
                    dpp, ppn, "" if sah else (info or "This entry could not be read."), info if sah else ""])
    return _sintetis("sales", label, "sales", ["Date", "Reference", "Customer", "Branch", "Description", "Amount", "Tax Amount", "Problem", "Reader Note"],
                     ["date", "reference", "customer_name", "branch", "description", "amount", "tax_amount", "reader_problem", "reader_note"], isi, asal) if isi else None


def _dari_purchase(hasil: List[Dict[str, Any]], label: str, asal: str, resep: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    isi = []
    ap = resep.get("ap_account") or {}
    for t in hasil:
        masalah = " ".join(t.get("errors") or [])
        for l in t.get("lines") or [{}]:
            pajak = Decimal(str(l.get("tax_amount") or 0))
            nilai = Decimal(str(l.get("total") or 0)) - pajak
            if not nilai and not masalah:
                continue
            isi.append([t.get("purchase_date"), str(t.get("purchase_no") or ""), str(t.get("vendor_name") or ""), str(t.get("invoice_number") or ""), str(l.get("description") or t.get("description") or ""),
                        nilai, pajak, str(l.get("account_code") or ""), str((t.get("ap_account") or ap).get("account_code") or ""), str(t.get("dept") or ""), t.get("due_date"), masalah, " ".join(t.get("warnings") or [])])
    return _sintetis("purchase", label, "purchase", ["Date", "Reference", "Vendor", "Vendor Invoice", "Description", "Amount", "Tax Amount", "Expense Account", "Payable Account", "Branch", "Due Date", "Problem", "Reader Note"],
                     ["date", "reference", "vendor", "invoice_number", "description", "amount", "tax_amount", "expense_account", "ap_account", "branch", "due_date", "reader_problem", "reader_note"], isi, asal) if isi else None


def _dari_jurnal(groups: List[Dict[str, Any]], label: str, asal: str) -> Optional[Dict[str, Any]]:
    isi = []
    for g in groups:
        # Seimbang / jumlah baris / akun kosong diperiksa lagi oleh Import Center dengan kalimat yang sama untuk semua file.
        masalah = " ".join(e for e in g.get("errors") or [] if not e.startswith(("Not balanced", "Minimum", "Date could not")))
        for l in g.get("lines") or []:
            d, c = Decimal(str(l.get("debit") or 0)), Decimal(str(l.get("credit") or 0))
            if not d and not c:
                continue
            if d < 0 or c < 0:  # koreksi dengan tanda minus = sisi sebaliknya
                d, c = max(d, Decimal(0)) + max(-c, Decimal(0)), max(c, Decimal(0)) + max(-d, Decimal(0))
            isi.append([g.get("entry_date"), str(g.get("je_number") or ""), str(l.get("account_code") or ""), str(l.get("account_name") or ""), str(l.get("description") or g.get("description") or ""),
                        d, c, *[str(l.get(x) or "") for x in ("branch", "department", "project", "cost_center")], masalah])
    return _sintetis("journal", label, "journal-entry", ["Date", "Reference", "Account", "Account Name", "Description", "Debit", "Credit", "Branch", "Department", "Project", "Cost Center", "Problem"],
                     ["date", "reference", "account", "account_name", "description", "debit", "credit", "branch", "department", "project", "cost_center", "reader_problem"], isi, asal) if isi else None


def _dari_template(raw: bytes, filename: str, cid: str) -> List[Dict[str, Any]]:
    jenis = sl._detect_file_type(filename)
    bacaan = []
    for modul, mod in (("journal-entry", je), ("sales", sl), ("purchase", pb)):
        for sumber in ("company", "library"):
            try:
                kandidat = mod._kandidat_template(cid, jenis) if sumber == "company" else \
                    [dict(t, id=f"library-{i}", client_id=None) for i, t in enumerate(PUSTAKA) if t["module"] == modul and t["file_type"] == jenis]
                cocok = mod._cocokkan_template(raw, jenis, cid, kandidat) if kandidat else None
                if not cocok:
                    continue
                template, rows = cocok
                resep = template.get("mapping_rules") or {}
                label = JENIS.get(resep.get("format_type"), "Known report")
                asal = "Uses the template saved for this company." if sumber == "company" else "Matches a report format the app already knows."
                if modul == "journal-entry":
                    b = _dari_jurnal(je._ekstrak_dengan_sheet_tambahan(raw, jenis, rows, template)["groups"], label, asal)
                elif modul == "sales":
                    b = _dari_sales(sl._ekstrak_dengan_template(rows, template, filename), label, asal)
                else:
                    b = _dari_purchase(pb._ekstrak_dengan_template(rows, template, filename), label, asal, resep)
                if b:
                    bacaan.append(dict(id=f"{modul}", label=label, note=asal, sections=[b]))
                    break
            except Exception as e:  # satu resep yang gagal tidak boleh menggagalkan cara baca lain
                logger.warning("Format %s/%s gagal untuk %s: %s", modul, sumber, filename, e)
    return bacaan


def _rekening(raw: bytes, filename: str, cid: str) -> Optional[Dict[str, Any]]:
    from .bank_cash_willi import _template_aktif
    milik = _template_aktif(cid)
    ada = {t.get("column_signature_hash") for t in milik}
    h = bx.ekstrak_rekening_koran(raw, filename, [*milik, *(dict(t, id=None) for t in PUSTAKA if t["module"] == "bank" and t["column_signature_hash"] not in ada)])
    if h is None or not h.baris:
        return None
    v = h.validasi
    baris = [b for b in h.baris if b.tanggal and (b.debit or b.credit)]
    if len(baris) < 1 or (h.file_type != "PDF" and v.get("status") != "verified"):
        return None  # Excel/CSV tanpa saldo yang cocok lebih aman dibaca sebagai tabel biasa
    headers = ["Date", "Description", "Money out", "Money in", "Balance"]
    rows = [dict(row=n, cells=[k._sel(c) for c in (b.tanggal, b.keterangan, b.debit, b.credit, b.saldo)]) for n, b in enumerate(baris, 1)]
    nama = " ".join(x for x in (h.bank or "Bank statement", h.no_rekening) if x)
    b = dict(id="statement", sheet=nama, module=BANK, split=None, reason=None, header_row=None, headers=headers, rows=rows, kosong=frozenset(), sig=k.sidik([BANK, h.no_rekening or nama]),
             mapping={}, csv=False, entries=True, statement=h,
             note="Running balance checked against every line." if v.get("status") == "verified" else "The balance could not be fully checked. Compare the total with the statement.")
    return dict(id=BANK, label="Cash book" if h.bank in ("Kas Kecil", "Petty Cash") or h.file_type == "Excel" and not h.no_rekening else "Bank statement", note=b["note"], sections=[b])


def _pdf_tabel(raw: bytes) -> List[Dict[str, Any]]:
    """PDF tanpa format yang dikenal: tabel bergaris (atau teks yang sejajar) digabung menurut jumlah kolomnya."""
    import io
    import pdfplumber
    per: Dict[int, List[List[str]]] = {}
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        for hal in pdf.pages[:200]:
            tabel = hal.extract_tables() or [t for t in [hal.extract_table({"vertical_strategy": "text", "horizontal_strategy": "text"})] if t]
            for t in tabel:
                for r in t:
                    per.setdefault(len(r), []).append([" ".join(str(c or "").split()) for c in r])
    return [dict(name=f"PDF table {i}", hidden=False, rows=k._baris(r), error=None, csv=False) for i, (_, r) in enumerate(sorted(per.items(), key=lambda x: -len(x[1])), 1) if len(r) > 2]


def _umum(raw: bytes, filename: str) -> Dict[str, Any]:
    sheets = _pdf_tabel(raw) if filename.lower().endswith(".pdf") else k.baca_file(raw, filename)
    if not sheets:
        raise ValueError("No table could be read from this PDF. If it is a scan, upload the Excel version.")
    bagian = lap.baca_laporan(sheets, k.kenali(sheets), filename)
    laporan = any(b.get("report") and b["module"] for b in bagian)
    return dict(id="sheets", label="Financial report" if laporan else "Sheets in the file", note="The app looks for transaction columns on every sheet.", sections=bagian)


def _lengkap(r: Dict[str, Any]) -> int:
    return sum(len(b["rows"]) for b in r["sections"] if b["module"] == BANK or b["module"] and not k.kolom_kurang(b["module"], b["mapping"]))


def _baca(raw: bytes, filename: str, cid: str) -> List[Dict[str, Any]]:
    nama = filename
    if filename.lower().endswith(".xls") and not raw.lstrip()[:1] == b"<":
        raw, nama = sl._pastikan_xlsx(raw), filename + "x"
    token = sl.cache_sheet.set({})
    try:
        ext = Path(nama).suffix.lower()
        bacaan = _dari_template(raw, nama, cid) if ext in (".xlsx", ".xlsm", ".csv", ".txt", ".pdf") else []
        galat = None
        umum = None
        if ext != ".pdf" or not bacaan:
            if ext != ".pdf":
                try:
                    umum = _umum(raw, nama)
                except ValueError as e:
                    galat = e
            # Pembaca rekening koran cukup berat untuk workbook besar: lewati bila file sudah jelas berisi jurnal / transaksi lengkap.
            jelas = any(r["id"] in ("journal-entry", "sales") for r in bacaan) or umum and not bacaan and _lengkap(umum)
            if ext in (".pdf", ".csv", ".xlsx", ".xlsm") and not jelas:
                try:
                    r = _rekening(raw, nama, cid)
                    if r:
                        bacaan.append(r)
                except bx.EkstraksiGagal as e:
                    galat = galat or ValueError(str(e))
                except Exception as e:
                    logger.warning("Rekening koran gagal dibaca (%s): %s", filename, e)
            if ext == ".pdf" and not bacaan:
                try:
                    umum = _umum(raw, nama)
                except Exception as e:
                    galat = galat or (e if isinstance(e, ValueError) else ValueError("No table could be read from this PDF. If it is a scan, upload the Excel version."))
        if umum and (_lengkap(umum) or not bacaan):
            # Sheet transaksi lengkap milik format Import Center sendiri (template) tetap diutamakan.
            sendiri = sum(1 for b in umum["sections"] if b["module"] and not b.get("report") and not k.kolom_kurang(b["module"], b["mapping"]))
            bacaan.insert(0 if sendiri >= 2 and not any(r["id"] != BANK for r in bacaan) else len(bacaan), umum)
        if not bacaan:
            raise galat or ValueError("Nothing could be read from this file.")
        if any(r["id"] == "journal-entry" for r in bacaan):
            # Daftar jurnal: pemilahan ke Sales / Purchase sudah dilakukan per jurnal, jadi jurnal didahulukan.
            bacaan.sort(key=lambda r: r["id"] != "journal-entry")
        for r in bacaan:
            for b in r["sections"]:
                b["id"] = f"{r['id']}|{b['id']}"
        return bacaan
    finally:
        sl.cache_sheet.reset(token)


# ------------------------------------------------------------------ hasil baca disimpan sebentar
_SIMPAN: "OrderedDict[str, Any]" = OrderedDict()
_KUNCI = threading.Lock()
_UMUR, _MAKS = 20 * 60, 4


class SedangDibaca(Exception):
    pass


def baca(raw: bytes, filename: str, cid: str, segar: bool = False, tunggu: float = 240) -> List[Dict[str, Any]]:
    """Hasil _baca, dipakai bersama oleh inspect -> stage -> check again. Permintaan kedua untuk file yang sama menunggu yang pertama."""
    kunci = f"{cid}:{sha256(raw).hexdigest()}:{filename}"
    with _KUNCI:
        for a in [a for a, x in _SIMPAN.items() if time.time() - x["t"] > _UMUR and x["siap"].is_set()]:
            _SIMPAN.pop(a)
        x = _SIMPAN.get(kunci)
        pemilik = x is None or segar and x["siap"].is_set()
        if pemilik:
            x = _SIMPAN[kunci] = dict(t=time.time(), siap=threading.Event(), hasil=None, galat=None)
            while len(_SIMPAN) > _MAKS:
                _SIMPAN.pop(next(iter(_SIMPAN)))
    if pemilik:
        try:
            x["hasil"] = _baca(raw, filename, cid)
        except ValueError as e:
            x["galat"] = e
        except Exception as e:
            logger.exception("File Import Center gagal dibaca")
            x["galat"] = ValueError("This file could not be read. Open it, save it again, then retry.")
        finally:
            x["siap"].set()
    elif not x["siap"].wait(tunggu):
        raise SedangDibaca()
    if x["galat"]:
        with _KUNCI:
            if _SIMPAN.get(kunci) is x:
                _SIMPAN.pop(kunci)
        raise x["galat"]
    return x["hasil"]


def jangkauan(r: Dict[str, Any]) -> Optional[List[str]]:
    """Tanggal pertama & terakhir di semua bagian yang dipakai."""
    t = []
    for b in r["sections"]:
        h = "Date" if b["module"] == BANK else b["mapping"].get("date") if b["module"] else None
        if h in b["headers"]:
            i = b["headers"].index(h)
            t += [v for v in (k.rapikan_tanggal(x["cells"][i]) for x in b["rows"]) if k.TANGGAL.fullmatch(v)]
    return [min(t), max(t)] if t else None
