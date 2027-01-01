"""
modules/transactions/journal_entry_import_v1.py
==================================================
Upload file laporan jurnal (CSV/Excel) + ekstraksi otomatis lewat Journal
Entry Import Template -- versi Journal Entry dari
modules/transactions/sales_import_v1.py (bentuk & alur SENGAJA dibuat
separarel mungkin dengan modul itu, lihat root/SALES_IMPORT_TEMPLATES.md
untuk konsep templatenya secara umum). Endpoint tunggal:

    POST /api/v1/transactions/journal-entries/import/upload
    (multipart/form-data: file, management_client_id)

Alur (ringkas):

    1. Baca file mentah (bytes), tentukan file_type dari ekstensi.
    2. Ambil semua template AKTIF milik (management_client_id, file_type)
       dari financial_transaction_journal_entry_import_templates.
    3. Untuk tiap kandidat template: decode file pakai
       encoding+delimiter/sheet_name template itu, ambil baris di posisi
       header_row_index-nya, hash (SHA-256, dinormalisasi) -- kalau SAMA
       dengan column_signature_hash template, itu templatenya. Fungsi baca
       file & hash-nya DIPAKAI ULANG dari sales_import_v1 (algoritma sama
       persis, tidak ada alasan duplikasi).
    4. KETEMU template -> ekstrak baris pakai resep mapping_rules
       (format_type 'flat_grouped_by_voucher': baris-baris dengan nilai
       kolom kunci -- biasanya VOUCHER -- yang sama digabung jadi 1
       journal entry multi-baris), lalu CATAT file ke
       financial_transaction_journal_entry_source_files + 1 baris staging
       per journal entry ke ..._source_rows (header + semua baris
       debit/kredit disimpan di kolom payload). Draft BELUM dibuat --
       sama seperti Sales, user yang memutuskan lewat tombol "Create
       Journal" (POST /source-files/{id}/promote-to-journals di
       journal_entry_v1.py -> dbc.promote_je_rows_to_drafts), supaya data
       yang belum ditinjau (tidak seimbang / dobel) tidak langsung
       mencemari JE Transaction.
    5. TIDAK ketemu template -> file Excel/CSV dibaca otomatis oleh
       je_workbook.py: semua sheet berisi jurnal (mis. "GL" + "ADJ") jadi
       journal entry, bernomor otomatis format JE-YYYY-MM-00001. Jurnal
       yang sudah pernah masuk dari file sebelumnya dilewati, jadi file
       kumulatif (Jan-Nov, lalu Jan-Des) aman di-upload tiap bulan.
       File lain (PDF dsb.) tetap template_matched=false.

File TIDAK disimpan ke disk -- diproses di memory saja, konsisten dengan
sales_import_v1.py.
"""

from __future__ import annotations

import json
import re
import time
from calendar import monthrange
from collections import Counter
from datetime import date, datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from starlette.concurrency import run_in_threadpool

import db_client as dbc
from .final_access import require_company, source_access, sales_row_access
from ..api_response import gagal, sukses
from ..auth.v1 import get_current_user_v1
from ..logging_config import get_module_logger
from .. import document_files
from . import import_package_policy, je_besar, je_companion_v1, je_file, je_workbook
from . import duplicate_guard as ganda, journal_versions as jv, newer_version as versi
from .journal_entry_v1 import _require_level_v1  # dependency level-3 yang sama, hindari duplikasi
from .sales_import_v1 import (  # algoritma baca-file & signature SAMA PERSIS, tidak ada alasan duplikasi
    MAX_UPLOAD_BYTES,
    _ambil_kolom,
    _baca_excel_baris,
    _baca_file_jadi_baris,
    _detect_file_type,
    _hash_baris,
    _label_periode,
    _nama_sheet_excel,
    _parse_angka,
    _parse_tanggal,
    _periode_filter_dari_nama_file,
    ringkas_import_template,
)

logger = get_module_logger("transactions_journal_entry_import_v1")

router = APIRouter(prefix="/api/v1/transactions/journal-entries", tags=["transactions-journal-entry-v1"])

_BULAN_ID = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


# ============================================================
# 1) Cocokkan file ke template yang sudah ada (versi sederhana dari
#    sales_import_v1._cocokkan_template -- belum ada kebutuhan varian
#    "Multi" untuk Journal Entry sejauh ini, tinggal ditambah kalau perlu).
# ============================================================

def _kandidat_template(management_client_id: str, file_type: str) -> List[Dict[str, Any]]:
    return [
        t for t in dbc.list_je_import_templates(client_id=management_client_id, hanya_aktif=True)
        if t.get("file_type") == file_type
    ]


def _cocokkan_template(content: bytes, file_type: str, management_client_id: str, kandidat: Optional[List[Dict[str, Any]]] = None) -> Optional[Tuple[Dict[str, Any], List[List[str]]]]:
    for template in (_kandidat_template(management_client_id, file_type) if kandidat is None else kandidat):
        mapping_rules = template.get("mapping_rules") or {}
        encoding = mapping_rules.get("encoding", "utf-8")
        delimiter = mapping_rules.get("delimiter", ",")
        try:
            rows = _baca_file_jadi_baris(content, file_type, encoding, delimiter, template.get("sheet_name"), mapping_rules.get("quoted_fields", False))
        except Exception as e:
            logger.warning(f"Gagal decode file pakai template {template['id']}: {e}")
            continue
        idx = template["header_row_index"] - 1
        if idx < 0 or idx >= len(rows):
            continue
        # sel kosong di ujung baris header (lebar sheet Excel bisa berubah) tidak ikut di-hash
        header_terpangkas = list(rows[idx])
        while header_terpangkas and not (header_terpangkas[-1] or "").strip():
            header_terpangkas.pop()
        sig = template["column_signature_hash"]
        if _hash_baris(rows[idx]) == sig or _hash_baris(header_terpangkas) == sig:
            return template, rows
    return None


# ============================================================
# 2) Ekstraksi: format_type 'flat_grouped_by_voucher' -- tabel flat,
#    baris-baris dengan nilai kolom kunci (mapping_rules.columns.voucher)
#    yang sama digabung jadi 1 journal entry multi-baris.
# ============================================================

def _cari_kolom(header: List[str], nama: str) -> Optional[int]:
    """Cari index kolom via NAMA (dinormalisasi trim+collapse-spasi+lower),
    bukan posisi -- lebih kebal terhadap file berikutnya yang urutan
    kolomnya sedikit berubah selama nama headernya tetap sama."""
    target = " ".join(nama.strip().lower().split())
    for i, h in enumerate(header):
        if " ".join((h or "").strip().lower().split()) == target:
            return i
    return None


def _parse_flat_grouped_by_voucher(rows: List[List[str]], template: Dict[str, Any]) -> Dict[str, Any]:
    """Kembalikan {"groups": [...], "skipped_no_key": int, "skipped_zero_lines": int} -- lihat
    docstring modul untuk penjelasan format_type ini. Tiap group:
    {je_number, entry_date, description, source_type, lines: [...],
    total_debit, total_credit, balanced, errors: [...], notes?}.

    Opsi resep (mapping_rules) -- SEMUA opsional, tanpa opsi perilaku sama seperti versi lama:
      - round_decimals: bulatkan debit/kredit PER BARIS ke N desimal (mis. 2).
      - skip_zero_lines: baris debit=kredit=0 dilewati; voucher yang semua barisnya 0 dilewati.
      - split_by_date: voucher yang dipakai ulang di beberapa TANGGAL dan seimbang per tanggal
        dipecah jadi 1 jurnal per tanggal (je_number = <voucher>-<YYYYMMDD>). Kalau tidak seimbang
        per tanggal, tetap 1 jurnal bertanggal paling akhir + catatan.
      - balance_tolerance: toleransi selisih debit-kredit (default 0.01).
    Baris TANPA voucher yang bernilai (debit/kredit != 0) tidak dibuang diam-diam: dimunculkan
    sebagai baris staging TIDAK VALID (je_number kosong) supaya terlihat di File Preview dan
    status file jadi 'Needs Review'. Baris tanpa voucher dan tanpa nominal (judul, catatan) dilewati."""
    recipe = template["mapping_rules"]
    kolom = recipe["columns"]
    header_idx = template["header_row_index"] - 1
    data_idx = template["data_start_row_index"] - 1
    if header_idx < 0 or header_idx >= len(rows):
        return {"groups": [], "skipped_no_key": 0, "skipped_zero_lines": 0}
    header = rows[header_idx]

    idx = {key: _cari_kolom(header, nama) for key, nama in kolom.items()}
    key_field = recipe.get("je_number_source", "voucher")
    i_key = idx.get(key_field)
    if i_key is None:
        raise ValueError(f"Kolom kunci '{kolom.get(key_field)}' (field '{key_field}') tidak ditemukan di header file.")

    number_format = recipe.get("number_format", {})
    i_tanggal = idx.get(recipe.get("entry_date_source", "tanggal"))
    i_deskripsi = idx.get(recipe.get("description_source", "deskripsi"))
    i_deskripsi_fallback = idx.get(recipe.get("description_fallback_source", ""))
    i_akun_kode = idx.get(recipe.get("account_code_source", "kode_akun"))
    i_akun_nama = idx.get(recipe.get("account_name_source", "akun_deskripsi"))
    i_debit = idx.get(recipe.get("debit_source", "debit"))
    i_credit = idx.get(recipe.get("credit_source", "credit"))
    i_cost_center = idx.get(recipe.get("cost_center_source", ""))
    i_dimensi = {k: idx.get(recipe.get(f"{k}_source", "")) for k in ("branch", "department", "project")}

    desimal_baris = int(recipe["round_decimals"]) if recipe.get("round_decimals") is not None else None
    desimal_total = desimal_baris if desimal_baris is not None else 2
    skip_zero = bool(recipe.get("skip_zero_lines", False))
    split_by_date = bool(recipe.get("split_by_date", False))
    toleransi = float(recipe.get("balance_tolerance", 0.01))
    date_format = recipe.get("date_format", "YYYY-MM-DD")
    min_lines = recipe.get("min_lines_per_group", 2)

    def angka(s: str) -> float:
        v = _parse_angka(s, number_format)
        return round(v, desimal_baris) if desimal_baris is not None else v

    # item = (nomor_baris_excel, tanggal_mentah, line)
    groups: "Dict[str, Dict[str, Any]]" = {}
    tanpa_key: List[Tuple[int, str, str, Dict[str, Any]]] = []
    skipped_no_key = 0
    skipped_zero = 0
    for i in range(data_idx, len(rows)):
        row = rows[i]
        no_baris = i + 1
        if all((c or "").strip() == "" for c in row):
            continue
        key = _ambil_kolom(row, i_key + 1) if i_key is not None else ""
        tanggal_raw = _ambil_kolom(row, i_tanggal + 1) if i_tanggal is not None else ""
        deskripsi_baris = (_ambil_kolom(row, i_deskripsi + 1) if i_deskripsi is not None else "") or ""
        line = {
            "account_code": _ambil_kolom(row, i_akun_kode + 1) if i_akun_kode is not None else "",
            "account_name": (_ambil_kolom(row, i_akun_nama + 1) if i_akun_nama is not None else "") or None,
            "description": deskripsi_baris or None,
            "debit": angka(_ambil_kolom(row, i_debit + 1) if i_debit is not None else ""),
            "credit": angka(_ambil_kolom(row, i_credit + 1) if i_credit is not None else ""),
            "cost_center": (_ambil_kolom(row, i_cost_center + 1) if i_cost_center is not None else "") or None,
            **{k: _ambil_kolom(row, i + 1).strip()[:150] or None for k, i in i_dimensi.items() if i is not None},
        }
        if not key:
            skipped_no_key += 1
            if line["debit"] != 0 or line["credit"] != 0:
                tanpa_key.append((no_baris, tanggal_raw, deskripsi_baris, line))
            continue
        if skip_zero and line["debit"] == 0 and line["credit"] == 0:
            skipped_zero += 1
            continue
        g = groups.get(key)
        if g is None:
            g = groups[key] = {
                "je_number": key,
                "description": deskripsi_baris
                    or (_ambil_kolom(row, i_deskripsi_fallback + 1) if i_deskripsi_fallback is not None else ""),
                "source_type": recipe.get("source_type_default", "Import"),
                "items": [],
            }
        g["items"].append((no_baris, tanggal_raw, line))

    def susun(je_number: str, description: str, source_type: str, entry_date: Optional[date],
              lines: List[Dict[str, Any]], notes: Optional[str]) -> Dict[str, Any]:
        total_debit = round(sum(l["debit"] for l in lines), desimal_total)
        total_credit = round(sum(l["credit"] for l in lines), desimal_total)
        errors = []
        if entry_date is None:
            errors.append("Date could not be read.")
        if len(lines) < min_lines:
            errors.append(f"Minimum {min_lines} lines per journal entry.")
        if any(not l["account_code"] for l in lines):
            errors.append("There is a line without an account code.")
        if any(l["debit"] > 0 and l["credit"] > 0 for l in lines):
            errors.append("There is a line with both debit & credit filled in.")
        balanced = abs(total_debit - total_credit) < toleransi and total_debit > 0
        if not balanced:
            errors.append(f"Not balanced (Debit {total_debit:,.2f} != Credit {total_credit:,.2f}).")
        hasil_group = {
            "je_number": je_number,
            "entry_date": entry_date,
            "description": description or None,
            "source_type": source_type,
            "lines": lines,
            "total_debit": total_debit,
            "total_credit": total_credit,
            "balanced": balanced and not errors,
            "errors": errors,
        }
        if notes:
            hasil_group["notes"] = notes
        return hasil_group

    def rentang(items: List[Tuple[int, str, Dict[str, Any]]]) -> str:
        a, b = items[0][0], items[-1][0]
        return f"row {a}" if a == b else f"rows {a}-{b}"

    hasil: List[Dict[str, Any]] = []
    for je_number, g in groups.items():
        items = g["items"]
        if not items:
            continue
        # tanggal per baris
        tgl = [_parse_tanggal(it[1], date_format) for it in items]
        per_tanggal: "Dict[Any, List[Tuple[int, str, Dict[str, Any]]]]" = {}
        for it, d in zip(items, tgl):
            per_tanggal.setdefault(d, []).append(it)

        def seimbang(sub: List[Tuple[int, str, Dict[str, Any]]]) -> bool:
            return abs(sum(x[2]["debit"] for x in sub) - sum(x[2]["credit"] for x in sub)) <= toleransi

        tanggal_ada = [d for d in per_tanggal if d is not None]
        if split_by_date and len(tanggal_ada) > 1:
            if None not in per_tanggal and all(seimbang(v) for v in per_tanggal.values()):
                for d, sub in per_tanggal.items():  # urutan kemunculan di file
                    hasil.append(susun(
                        f"{je_number}-{d.strftime('%Y%m%d')}", g["description"], g["source_type"], d,
                        [x[2] for x in sub],
                        f"Voucher used on {len(per_tanggal)} different dates and is balanced per date; "
                        f"split into {len(per_tanggal)} journal entries | Source: {rentang(sub)}",
                    ))
                continue
            hasil.append(susun(
                je_number, g["description"], g["source_type"], max(tanggal_ada), [x[2] for x in items],
                "Voucher has different dates but is not balanced per date; kept as 1 journal entry dated "
                + max(tanggal_ada).isoformat() + f" | Source: {rentang(items)}",
            ))
            continue
        # perilaku lama: tanggal = tanggal baris pertama voucher
        hasil.append(susun(je_number, g["description"], g["source_type"], tgl[0], [x[2] for x in items], None))

    # baris bernilai tanpa voucher -> baris staging TIDAK VALID (terlihat di File Preview)
    run: List[Tuple[int, str, str, Dict[str, Any]]] = []
    runs: List[List[Tuple[int, str, str, Dict[str, Any]]]] = []
    for it in tanpa_key:
        if run and it[0] != run[-1][0] + 1:
            runs.append(run)
            run = []
        run.append(it)
    if run:
        runs.append(run)
    for r in runs:
        lines = [x[3] for x in r]
        total_debit = round(sum(l["debit"] for l in lines), desimal_total)
        total_credit = round(sum(l["credit"] for l in lines), desimal_total)
        rng = f"row {r[0][0]}" if len(r) == 1 else f"rows {r[0][0]}-{r[-1][0]}"
        hasil.append({
            "je_number": "",
            "entry_date": _parse_tanggal(r[0][1], date_format),
            "description": r[0][2] or None,
            "source_type": recipe.get("source_type_default", "Import"),
            "lines": lines,
            "total_debit": total_debit,
            "total_credit": total_credit,
            "balanced": False,
            "errors": [f"{rng.capitalize()} have an amount but no voucher; skipped (add a voucher in the file to import)."],
            "notes": f"Source: {rng}",
        })
    return {"groups": hasil, "skipped_no_key": skipped_no_key, "skipped_zero_lines": skipped_zero}


# ============================================================
# 2b) Ekstraksi: format_type 'blank_separated_journal' -- TIDAK ada kolom
#     voucher. Satu jurnal = blok baris berurutan yang dipisah baris KOSONG;
#     baris judul (kolom pertama terisi, kode akun kosong) = nama jurnal.
#     Contoh: AADL "Adjustment Journal" (kolom dibaca lewat POSISI karena label
#     header di file tidak sejajar dengan isi kolomnya).
#     Aturan resep (mapping_rules; posisi kolom 1-based di "columns"):
#       - blok tanpa judul memakai judul blok sebelumnya (lanjutan jurnal yang sama)
#       - split_by_date: blok berisi beberapa tanggal DAN seimbang per tanggal -> dipecah
#         jadi 1 jurnal per tanggal; kalau tidak seimbang per tanggal tetap 1 jurnal
#         bertanggal paling akhir + catatan
#       - baris bernilai 0/kosong dilewati (skip_zero_lines); jurnal yang semua barisnya 0 dilewati
#       - nomor jurnal: <je_number_prefix>-<YYYYMM tanggal jurnal>-<urut per bulan>
#       - toleransi selisih debit-kredit: balance_tolerance (default 0.01)
# ============================================================

def _parse_blank_separated_journal(rows: List[List[str]], template: Dict[str, Any]) -> Dict[str, Any]:
    recipe = template["mapping_rules"]
    kol = recipe["columns"]
    data_idx = max(template["data_start_row_index"] - 1, 0)
    number_format = recipe.get("number_format", {})
    date_format = recipe.get("date_format", "YYYY-MM-DD")
    prefix = recipe.get("je_number_prefix", "JE")
    toleransi = float(recipe.get("balance_tolerance", 0.01))
    desimal = int(recipe.get("round_decimals", 2))
    min_lines = int(recipe.get("min_lines_per_group", 2))

    def sel(row: List[str], kunci: str) -> str:
        return _ambil_kolom(row, kol[kunci]) if kunci in kol else ""

    # 1) pecah jadi blok (judul, [(nomor_baris, baris)])
    blok: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    judul_terakhir: Optional[str] = None
    for i in range(data_idx, len(rows)):
        row = rows[i]
        if all((c or "").strip() == "" for c in row):
            cur = None
            continue
        judul, kode = sel(row, "judul"), sel(row, "kode_akun")
        if judul and not kode:
            judul_terakhir = " ".join(judul.split())
            cur = {"judul": judul_terakhir, "tanpa_judul": False, "baris": []}
            blok.append(cur)
            continue
        if cur is None:
            cur = {"judul": judul_terakhir, "tanpa_judul": judul_terakhir is not None, "baris": []}
            blok.append(cur)
        cur["baris"].append((i + 1, row))

    # 2) tiap blok -> 1+ jurnal
    skipped = 0
    mentah: List[Dict[str, Any]] = []
    for b in blok:
        baris_ok: List[Tuple[int, Optional[date], Dict[str, Any]]] = []
        for no_baris, row in b["baris"]:
            debit = round(_parse_angka(sel(row, "debit"), number_format), desimal)
            credit = round(_parse_angka(sel(row, "credit"), number_format), desimal)
            if debit == 0 and credit == 0 and recipe.get("skip_zero_lines", True):
                skipped += 1
                continue
            raw_tgl = sel(row, "tanggal")
            tanggal = _parse_tanggal(raw_tgl[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", raw_tgl) else raw_tgl, date_format) if raw_tgl else None
            baris_ok.append((no_baris, tanggal, {
                "account_code": sel(row, "kode_akun"),
                "account_name": sel(row, "akun_deskripsi") or None,
                "description": sel(row, "deskripsi") or None,
                "debit": debit,
                "credit": credit,
                "cost_center": None,
            }))
        if not baris_ok:
            continue
        per_tanggal: "Dict[Any, List[Tuple[int, Optional[date], Dict[str, Any]]]]" = {}
        for item in baris_ok:
            per_tanggal.setdefault(item[1], []).append(item)

        def seimbang(items: List[Tuple[int, Optional[date], Dict[str, Any]]]) -> bool:
            return abs(sum(x[2]["debit"] for x in items) - sum(x[2]["credit"] for x in items)) <= toleransi

        catatan_blok: List[str] = []
        if b["tanpa_judul"]:
            catatan_blok.append("Block has no title row; the previous title was used.")
        if len(per_tanggal) > 1 and recipe.get("split_by_date", True) and all(seimbang(v) for v in per_tanggal.values()) and None not in per_tanggal:
            kelompok = [sorted(v, key=lambda x: x[0]) for _, v in sorted(per_tanggal.items(), key=lambda kv: kv[1][0][0])]
            catatan_blok.append(f"Block has {len(per_tanggal)} different dates and is balanced per date; split into {len(per_tanggal)} journal entries.")
        else:
            kelompok = [baris_ok]
            tanggal_ada = [d for d in per_tanggal if d is not None]
            if len(tanggal_ada) > 1:
                catatan_blok.append("Block has different dates but is not balanced per date; kept as 1 journal entry dated " + max(tanggal_ada).isoformat() + ".")

        for items in kelompok:
            tanggal_ada = [x[1] for x in items if x[1] is not None]
            entry_date = max(tanggal_ada) if tanggal_ada else None
            lines = [x[2] for x in items]
            total_debit = round(sum(l["debit"] for l in lines), desimal)
            total_credit = round(sum(l["credit"] for l in lines), desimal)
            deskripsi = b["judul"] or next((l["description"] for l in lines if l["description"]), None)
            errors: List[str] = []
            if entry_date is None:
                errors.append("Date could not be read.")
            if len(lines) < min_lines:
                errors.append(f"Minimum {min_lines} lines per journal entry.")
            if any(not l["account_code"] for l in lines):
                errors.append("There is a line without an account code.")
            if any(l["debit"] > 0 and l["credit"] > 0 for l in lines):
                errors.append("There is a line with both debit & credit filled in.")
            balanced = abs(total_debit - total_credit) <= toleransi and total_debit > 0
            if not balanced:
                errors.append(f"Not balanced (Debit {total_debit:,.2f} != Credit {total_credit:,.2f}).")
            no_awal, no_akhir = items[0][0], items[-1][0]
            catatan = [*catatan_blok, f"Source: rows {no_awal}-{no_akhir}" if no_awal != no_akhir else f"Source: row {no_awal}"]
            mentah.append({
                "je_number": "",
                "entry_date": entry_date,
                "description": deskripsi,
                "source_type": recipe.get("source_type_default", "Import"),
                "lines": lines,
                "total_debit": total_debit,
                "total_credit": total_credit,
                "balanced": balanced and not errors,
                "errors": errors,
                "notes": " | ".join(catatan),
            })

    # 3) nomor jurnal: <prefix>-<YYYYMM>-<urut per bulan> (urutan kemunculan di file)
    urut: Dict[str, int] = {}
    for g in mentah:
        periode = g["entry_date"].strftime("%Y%m") if g["entry_date"] else "NODATE"
        urut[periode] = urut.get(periode, 0) + 1
        g["je_number"] = f"{prefix}-{periode}-{urut[periode]:03d}"
    return {"groups": mentah, "skipped_no_key": skipped, "skipped_zero_lines": skipped}


# ============================================================
# 2c) Ekstraksi: format_type 'month_matrix_journal' -- rekap bulanan berbentuk
#     MATRIKS (mis. blok "JURNAL GAJI" SAU): kolom A = nama akun (label), kolom
#     berikutnya berpasangan DEBIT / KREDIT per bulan; baris header (header_row_index)
#     memuat teks DEBIT/KREDIT, baris sesudahnya (header_row_index + 1) memuat nomor
#     bulan 1-12. Tidak ada kolom tanggal/kode akun di file -> resep yang memberinya:
#       - year: tahun jurnal (kalau kosong diambil dari 4 digit di nama sheet, mis. "... 2026")
#       - entry_date_rule: 'month_end' (satu-satunya yang didukung) -> tanggal = akhir bulan
#       - label_column: posisi kolom label (1-based, default 1)
#       - account_map: {"<LABEL>": {"code": "...", "name": "..."}}; kunci boleh
#         "<LABEL PERTAMA BLOK>|<LABEL>" untuk label yang sama di blok berbeda (mis. "UTANG ").
#         Pencarian tidak peka huruf besar/kecil & spasi. Label tanpa pemetaan -> baris tanpa
#         kode akun -> jurnal TIDAK VALID (terlihat di File Preview), bukan hilang diam-diam.
#     Blok = baris-baris berurutan yang labelnya terisi; label kosong = pemisah blok. 1 blok x 1 bulan
#     = 1 jurnal (baris bernilai 0/kosong dilewati; blok-bulan yang semuanya 0 tidak dibuat jurnal).
#     Nomor jurnal: <je_number_prefix>-<YYYYMM>-<urut blok 2 digit>. Baris tanpa label tetapi
#     bernilai muncul sebagai baris staging TIDAK VALID.
# ============================================================

def _parse_month_matrix_journal(rows: List[List[str]], template: Dict[str, Any]) -> Dict[str, Any]:
    recipe = template["mapping_rules"]
    header_idx = template["header_row_index"] - 1
    data_idx = max(template["data_start_row_index"] - 1, 0)
    if header_idx < 0 or header_idx + 1 >= len(rows):
        return {"groups": [], "skipped_no_key": 0, "skipped_zero_lines": 0}
    number_format = recipe.get("number_format", {})
    desimal = int(recipe.get("round_decimals", 2))
    toleransi = float(recipe.get("balance_tolerance", 0.01))
    min_lines = int(recipe.get("min_lines_per_group", 2))
    prefix = recipe.get("je_number_prefix", "JE")
    source_type = recipe.get("source_type_default", "Import")
    label_col = int(recipe.get("label_column", 1))
    judul = recipe.get("description_prefix", "Journal")

    tahun = recipe.get("year")
    if tahun is None:
        m = re.search(r"(20\d{2})", template.get("sheet_name") or "")
        tahun = int(m.group(1)) if m else None
    if tahun is None:
        raise ValueError("Tahun jurnal tidak diketahui: isi mapping_rules.year atau pakai nama sheet yang memuat tahun.")
    tahun = int(tahun)

    def norm(t: str) -> str:
        return " ".join((t or "").strip().lower().split())

    # peta bulan -> {"debit": idx0, "credit": idx0}
    header, baris_bulan = rows[header_idx], rows[header_idx + 1]
    kolom_bulan: Dict[int, Dict[str, int]] = {}
    for j, sel in enumerate(header):
        jenis = {"debit": "debit", "kredit": "credit", "credit": "credit"}.get(norm(sel))
        if jenis is None or j >= len(baris_bulan):
            continue
        try:
            bulan = int(float((baris_bulan[j] or "").strip()))
        except ValueError:
            continue
        if 1 <= bulan <= 12:
            kolom_bulan.setdefault(bulan, {})[jenis] = j
    kolom_bulan = {b: c for b, c in kolom_bulan.items() if "debit" in c and "credit" in c}

    akun_map = {norm(k): v for k, v in (recipe.get("account_map") or {}).items()}

    def cari_akun(blok_pertama: str, label: str) -> Optional[Dict[str, str]]:
        return akun_map.get(norm(blok_pertama) + "|" + norm(label)) or akun_map.get(norm(label))

    def angka(row: List[str], j: int) -> float:
        return round(_parse_angka(_ambil_kolom(row, j + 1), number_format), desimal)

    # 1) blok berurutan berdasarkan label terisi
    blok: List[List[Tuple[int, List[str], str]]] = []
    cur: Optional[List[Tuple[int, List[str], str]]] = None
    tanpa_label: List[Tuple[int, List[str]]] = []
    for i in range(data_idx, len(rows)):
        row = rows[i]
        label = _ambil_kolom(row, label_col)
        if not label:
            cur = None
            nilai = any(angka(row, j) != 0 for c in kolom_bulan.values() for j in c.values())
            if nilai:
                tanpa_label.append((i + 1, row))
            continue
        if cur is None:
            cur = []
            blok.append(cur)
        cur.append((i + 1, row, label))

    # 2) tiap blok x bulan -> 1 jurnal
    hasil: List[Dict[str, Any]] = []
    skipped_zero = 0
    for no_blok, b in enumerate(blok, start=1):
        pertama = b[0][2]
        for bulan in sorted(kolom_bulan):
            c = kolom_bulan[bulan]
            lines: List[Dict[str, Any]] = []
            for no_baris, row, label in b:
                debit, credit = angka(row, c["debit"]), angka(row, c["credit"])
                if debit == 0 and credit == 0:
                    skipped_zero += 1
                    continue
                akun = cari_akun(pertama, label)
                lines.append({
                    "account_code": (akun or {}).get("code", ""),
                    "account_name": (akun or {}).get("name") or label.strip(),
                    "description": label.strip(),
                    "debit": debit,
                    "credit": credit,
                    "cost_center": None,
                })
                lines[-1]["_row"] = no_baris
                lines[-1]["_label"] = label.strip()
            if not lines:
                continue
            tgl = date(tahun, bulan, monthrange(tahun, bulan)[1])
            total_debit = round(sum(l["debit"] for l in lines), desimal)
            total_credit = round(sum(l["credit"] for l in lines), desimal)
            errors: List[str] = []
            tanpa_akun = [l["_label"] for l in lines if not l["account_code"]]
            if tanpa_akun:
                errors.append("There is a line without an account code (no account_map entry for: " + ", ".join(tanpa_akun) + ").")
            if len(lines) < min_lines:
                errors.append(f"Minimum {min_lines} lines per journal entry.")
            if any(l["debit"] > 0 and l["credit"] > 0 for l in lines):
                errors.append("There is a line with both debit & credit filled in.")
            balanced = abs(total_debit - total_credit) <= toleransi and total_debit > 0
            if not balanced:
                errors.append(f"Not balanced (Debit {total_debit:,.2f} != Credit {total_credit:,.2f}).")
            rng = f"rows {b[0][0]}-{b[-1][0]}" if b[0][0] != b[-1][0] else f"row {b[0][0]}"
            for l in lines:
                l.pop("_row", None)
                l.pop("_label", None)
            hasil.append({
                "je_number": f"{prefix}-{tahun}{bulan:02d}-{no_blok:02d}",
                "entry_date": tgl,
                "description": f"{judul} {tahun}-{bulan:02d} - {pertama.strip()}",
                "source_type": source_type,
                "lines": lines,
                "total_debit": total_debit,
                "total_credit": total_credit,
                "balanced": balanced and not errors,
                "errors": errors,
                "notes": f"Source: {rng}, month {bulan}",
            })

    # 3) baris tanpa label tetapi bernilai -> staging TIDAK VALID
    for no_baris, row in tanpa_label:
        hasil.append({
            "je_number": "",
            "entry_date": None,
            "description": None,
            "source_type": source_type,
            "lines": [],
            "total_debit": 0.0,
            "total_credit": 0.0,
            "balanced": False,
            "errors": [f"Row {no_baris} has an amount but no account label; skipped."],
            "notes": f"Source: row {no_baris}",
        })
    return {"groups": hasil, "skipped_no_key": 0, "skipped_zero_lines": skipped_zero}


def _ekstrak_dengan_template(rows: List[List[str]], template: Dict[str, Any]) -> Dict[str, Any]:
    mapping_rules = template.get("mapping_rules") or {}
    format_type = mapping_rules.get("format_type")
    if format_type == "flat_grouped_by_voucher":
        return _parse_flat_grouped_by_voucher(rows, template)
    if format_type == "blank_separated_journal":
        return _parse_blank_separated_journal(rows, template)
    if format_type == "month_matrix_journal":
        return _parse_month_matrix_journal(rows, template)
    raise ValueError(f"format_type '{format_type}' belum didukung parser Journal Entry Import.")


def _header_cocok_template(rows: List[List[str]], template: Dict[str, Any]) -> bool:
    """Header sheet tambahan harus sama dengan header template (aturan hash yang sama dengan
    _cocokkan_template: sel kosong di ujung header tidak ikut di-hash)."""
    idx = template["header_row_index"] - 1
    if idx < 0 or idx >= len(rows):
        return False
    header_terpangkas = list(rows[idx])
    while header_terpangkas and not (header_terpangkas[-1] or "").strip():
        header_terpangkas.pop()
    sig = template["column_signature_hash"]
    return _hash_baris(rows[idx]) == sig or _hash_baris(header_terpangkas) == sig


def _ekstrak_dengan_sheet_tambahan(content: bytes, file_type: str, rows: List[List[str]], template: Dict[str, Any]) -> Dict[str, Any]:
    """_ekstrak_dengan_template + opsi resep 'extra_sheets' (hanya Excel). Tiap entri:
        {"sheet_name": "...", "je_number_prefix": "PRB-", "source_type": "Import - Pribadi"}
    Sheet itu HARUS berheader sama dengan template (hash) -- diekstrak dengan resep yang sama; nomor
    jurnal diberi awalan (mencegah je_number ganda dengan sheet utama), source_type & catatan bisa
    diganti. Sheet yang tidak ada di file dilewati (opsional); sheet ada tapi header beda -> 1 baris
    staging TIDAK VALID (status file jadi 'Needs Review'), bukan hilang diam-diam."""
    hasil = _ekstrak_dengan_template(rows, template)
    rules = template.get("mapping_rules") or {}
    extra = rules.get("extra_sheets") or []
    if not extra or file_type != "Excel":
        return hasil
    ada = set(_nama_sheet_excel(content))
    for ex in extra:
        nama = ex.get("sheet_name")
        if not nama or nama not in ada:
            continue
        rows2 = _baca_excel_baris(content, nama)
        if not _header_cocok_template(rows2, template):
            hasil["groups"].append({
                "je_number": "", "entry_date": None, "description": f"Sheet '{nama}'",
                "source_type": rules.get("source_type_default", "Import"), "lines": [],
                "total_debit": 0.0, "total_credit": 0.0, "balanced": False,
                "errors": [f"Sheet '{nama}' skipped: its header differs from the template."],
                "notes": f"Sheet: {nama}",
            })
            continue
        sub = _ekstrak_dengan_template(rows2, template)
        awalan = ex.get("je_number_prefix", "")
        for g in sub["groups"]:
            if g.get("je_number"):
                g["je_number"] = awalan + g["je_number"]
            if ex.get("source_type"):
                g["source_type"] = ex["source_type"]
            g["notes"] = " | ".join(x for x in (g.get("notes"), f"Sheet: {nama}") if x)
        hasil["groups"].extend(sub["groups"])
        hasil["skipped_no_key"] = hasil.get("skipped_no_key", 0) + sub.get("skipped_no_key", 0)
        hasil["skipped_zero_lines"] = hasil.get("skipped_zero_lines", 0) + sub.get("skipped_zero_lines", 0)
    return hasil


def _period_label(d: date) -> str:
    return f"{_BULAN_ID[d.month - 1]} {d.year}"


# ------------------------------------------------------------
# FILTER PERIODE DARI NAMA FILE (resep: filter_periode_nama_file = "jika_ada" / true)
# Port dari Sales/Purchase (sales_import_v1._saring_periode_nama_file) -- konsepnya sama: file jurnal boleh
# memuat banyak bulan, tapi yang diambil hanya jurnal yang tanggalnya di periode yang tertulis di NAMA FILE
# (mis. SAU_Jurnal_Kas_Kasir_202608_Mega.xlsx -> hanya Agustus 2026). Format nama yang dikenali sama dengan
# Sales (_periode_filter_dari_nama_file): 202608, 2026-08, Agustus_2026, 20260801-20260815, 15-08-2026, dst.
# ------------------------------------------------------------

def _saring_periode_nama_file(groups: List[Dict[str, Any]], mapping_rules: Dict[str, Any],
                              file_name: Optional[str]) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Resep filter_periode_nama_file:
      - tidak ada / false  -> semua jurnal diambil (perilaku lama), info None.
      - "jika_ada"         -> nama file memuat periode: hanya jurnal bertanggal di periode itu yang diambil;
                              nama file TANPA periode: semua jurnal diambil, info None.
      - true (ketat)       -> nama file wajib memuat periode, kalau tidak ValueError (tidak ada yang diimpor).
    Return (jurnal_terpilih, info); info = {label, awal, akhir, diambil, dilewati, total_di_file}.
    ValueError (tampil apa adanya ke user, file tersimpan sbg 'Failed'): mode ketat tanpa periode di nama file,
    atau tidak satu pun jurnal jatuh di periode itu (kemungkinan bulan di nama file salah).
    Jurnal tanpa tanggal tetap dibawa (sudah ditandai tidak valid oleh parser, bukan hilang diam-diam)."""
    flag = (mapping_rules or {}).get("filter_periode_nama_file")
    if not flag:
        return groups, None
    jika_ada = isinstance(flag, str) and flag.strip().lower() in ("jika_ada", "jika-ada", "if_present")
    p = _periode_filter_dari_nama_file(file_name)
    if p is None and jika_ada:
        return groups, None
    if p is None:
        raise ValueError(
            "The file name has no period, so nothing was imported (to avoid duplicates with other months). "
            "Rename the file and upload again, e.g. KODE_JURNAL_202608.xlsx (one month) or "
            "KODE_JURNAL_20260801-20260815.xlsx (date range)."
        )

    def _tgl(g: Dict[str, Any]) -> Optional[date]:
        d = g.get("entry_date")
        return d.date() if isinstance(d, datetime) else d

    terpilih = [g for g in groups if _tgl(g) is None or p["awal"] <= _tgl(g) <= p["akhir"]]
    dilewati = len(groups) - len(terpilih)
    label = _label_periode(p)
    if groups and not terpilih:
        raise ValueError(
            f"No journal entries in period {label} (from the file name); {dilewati} entries in this file are "
            "outside that period. Check that the month in the file name is correct, and that the file name has no "
            "other date in it (e.g. the date the file was created), because that date is read as the period."
        )
    return terpilih, {
        "label": label, "awal": p["awal"].isoformat(), "akhir": p["akhir"].isoformat(),
        "diambil": len(terpilih), "dilewati": dilewati, "total_di_file": len(groups),
    }


# ============================================================
# 3) Tanpa template: baca otomatis (je_workbook) + cocokkan dengan jurnal yang sudah pernah masuk
# ============================================================

PENUTUP = "the app (closing entry, the app moves profit to equity itself)"


def _baca_otomatis(content: bytes, filename: str, pilihan: Optional[List[str]] = None) -> Dict[str, Any]:
    """`content` sudah lewat je_file.ke_xlsx. General Ledger Detail dari Xero dan buku besar yang terlalu besar dibaca je_besar."""
    bentuk = None if pilihan else je_besar.kenali(content)
    try:
        return je_besar.baca_terpisah(content, bentuk) if bentuk else je_workbook.baca(content, filename, pilihan)
    except import_package_policy.BarisTerlaluBanyak:
        return je_besar.baca_terpisah(content, "tabel")
    except ValueError:
        if bentuk != "xero" or len(content) > je_workbook.MAKS_MB * 1048576:
            raise
        return je_workbook.baca(content, filename)        # ada sheet Xero di file ini, tetapi buku besarnya berbentuk lain


def _penyama_akun(company: str) -> Callable[[Dict[str, Any]], str]:
    """baris jurnal -> kode akun yang bisa dibandingkan antara file dan jurnal tersimpan.

    Jurnal tersimpan memakai acc_no (140008), file memakai kode klien (000.11005101) atau kode yang dipetakan pengguna. Urutannya
    sama dengan saat upload: kode tampilan, acc_no atau source_acc_no, lalu pemetaan permanen."""
    peta = {k: v[0].lower() for k, v in dbc.peta_kode_ke_acc_no(company).items()}
    acc_no = set(peta.values())
    tampil = {v.lower(): k.lower() for k, v in dbc.peta_kode_tampil(company).items() if k.lower() in acc_no}
    alias = {k: str(v["acc_no"]).lower() for k, v in dbc.peta_alias_coa(company).items()}

    def akun(l: Dict[str, Any], tersimpan: bool = False) -> str:
        asli = str(l.get("original_account_code") or "").strip().lower()
        kode = asli or str(l.get("account_code") or "").strip().lower()
        if tersimpan and not asli and kode in acc_no:             # sudah acc_no, walau kebetulan sama dengan kode tampilan akun lain
            return kode
        return tampil.get(kode) or peta.get(kode) or alias.get(kode) or kode
    return akun


def _lengkapi_dari_lama(g: Dict[str, Any], lama: Dict[str, Any], samakan: Callable[..., str]) -> None:
    """Keterangan, nama, dan nomor voucher yang kosong di versi baru diambil dari versi lama."""
    if not any(l.get("description") for l in g["lines"]):      # tanpa keterangan, judulnya hanya nama sheet
        g["description"] = lama.get("description") or g.get("description")
    g["reference"] = g.get("reference") or lama.get("reference")
    baris_lama = [(samakan(l, True), l) for l in lama.get("lines") or []]
    baris_baru = [(samakan(l), l) for l in g["lines"]]
    sekali = lambda ls: {a for a, n in Counter(a for a, _ in ls).items() if n == 1}  # noqa: E731
    satu = {a: l for a, l in baris_lama if a in sekali(baris_baru) & sekali(baris_lama)}
    stok: Dict[Any, List[Dict[str, Any]]] = {}
    kunci = lambda akun, l: (akun, round(float(l.get("debit") or 0), 2), round(float(l.get("credit") or 0), 2))  # noqa: E731
    for akun, l in baris_lama:
        stok.setdefault(kunci(akun, l), []).append(l)
    for akun, l in baris_baru:
        x = stok.get(kunci(akun, l))
        a = x.pop(0) if x else satu.get(akun)         # nilainya berubah: dikenali dari akunnya, asal akun itu hanya sekali
        if a:
            for k in ("description", "party", "cost_center", "branch", "department", "project"):
                if not l.get(k) and a.get(k):
                    l[k] = a[k]


def _sudah_disunting(r: Any, p: Dict[str, Any], lines: List[Dict[str, Any]]) -> bool:
    """Draft yang isinya (termasuk akun dan uraian barisnya) sudah dikoreksi orang di aplikasi: koreksinya tidak boleh hilang tertimpa file."""
    isi = lambda ls: sorted((str(l.get("account_code") or "").strip().lower(), round(float(l.get("debit") or 0), 2), round(float(l.get("credit") or 0), 2), jv.rapi(l.get("description"))) for l in ls)  # noqa: E731
    total = sum(float(l.get("debit") or 0) for l in p.get("lines") or [])
    return (isi(lines) != isi(p.get("lines") or []) or abs(float(r.total_debit or 0) - total) >= 0.01 or str(r.entry_date or "")[:10] != str(p.get("entry_date") or r.tanggal or "")[:10]
            or jv.rapi(r.description) != jv.rapi(p.get("description")))


def _jurnal_tersimpan(company: str, hari: List[Any], akun: Callable[..., str]) -> Tuple[List[jv.Jurnal], List[str], Dict[str, str]]:
    """(semua baris Source Data yang masih berlaku + jurnal yang diketik atau dari halaman lain, nomor jurnal yang versi barunya sudah ada di Source Data, diputuskan atau belum,
    sidik -> nomor jurnal yang draft-nya sudah dihapus). Jurnal yang draft-nya sudah dihapus dianggap belum pernah masuk."""
    F, R, D = dbc.JournalEntrySourceFile, dbc.JournalEntrySourceRow, dbc.JournalEntryDraft
    with dbc.SessionLocal() as s:
        rows = s.query(R.id, R.source_file_id, R.payload, R.tanggal, R.je_number, R.is_valid, R.draft_id, D.status, D.total_debit, D.entry_date, D.description).join(F, F.id == R.source_file_id).outerjoin(D, D.id == R.draft_id).filter(
            F.management_client_id == company, F.deleted_at.is_(None), R.deleted_at.is_(None), (R.draft_id.is_(None)) | (D.deleted_at.is_(None))).all()
        sidik = R.payload["fingerprint"].astext
        dihapus = {k: no for k, no in s.query(sidik, D.je_number).join(F, F.id == R.source_file_id).join(D, D.id == R.draft_id).filter(
            F.management_client_id == company, F.deleted_at.is_(None), R.deleted_at.is_(None), D.deleted_at.isnot(None), sidik.isnot(None)).all()}
        L = dbc.JournalEntryDraftLine
        isi_draft = ganda._baris_per(s, L, L.draft_id, [r.draft_id for r in rows if r.draft_id and (r.status or "").lower() in versi.BISA_DIGANTI], L.deleted_at.is_(None))
        luar = ganda.jurnal_tersimpan(s, company, hari, hanya_luar=True)
    hasil, terjawab = luar, []
    for r in rows:
        p = r.payload or {}
        lines = p.get("lines") or []
        if p.get("version_of"):
            terjawab.append(str(p["version_of"].get("number") or ""))
        hasil.append(jv.buat(
            r, r.tanggal, lines, lambda l: akun(l, True), voucher=p.get("reference") or ("" if p.get("auto_number") else r.je_number), sidik=p.get("fingerprint"),
            berkas=str(r.source_file_id), nomor=r.je_number or "", dipakai=bool(r.is_valid or r.draft_id),
            terkunci=r.draft_id is not None and (r.status or "").lower() not in versi.BISA_DIGANTI, dikeluarkan=bool(p.get("left_out")) and p.get("left_out") != PENUTUP,
            gugur=(r.status or "").lower() in ganda._MATI and (r.status or "").lower() not in versi.BISA_DIGANTI,
            disunting=str(r.draft_id) in isi_draft and _sudah_disunting(r, p, isi_draft[str(r.draft_id)]),
            punya_aset=any((l.get("asset_link") or {}).get("action") not in (None, "skipped") for l in lines)))
    return hasil, terjawab, dihapus


def _saring_sudah_masuk(groups: List[Dict[str, Any]], company: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], int, Dict[str, List[Any]]]:
    """(jurnal yang diproses, jurnal yang sudah masuk, jumlah yang tidak menggantikan karena yang tersimpan lebih lengkap,
    {"hilang": jurnal di aplikasi yang tidak ada lagi di file ini, "kembali": nomor jurnal yang pernah dihapus dan sekarang muncul lagi}).

    Cara mengenali jurnal yang sama ada di journal_versions.py. Nasibnya:
      - isinya sama: dilewati
      - isinya berubah, versi lamanya belum approved / posted: diganti (g["replaces"]), kecuali versi barunya lebih kosong
      - isinya berubah, versi lamanya sudah approved / posted / dikeluarkan pengguna, atau pasangannya tidak pasti: ditahan
        (g["version_of"]) sampai pengguna memilih, supaya satu transaksi tidak tercatat dua kali"""
    akun = _penyama_akun(company)
    lama, terjawab, dihapus = _jurnal_tersimpan(company, [jv._tgl(g.get("entry_date")) for g in groups], akun)
    # Jurnal penutup tidak dibuat, jadi hanya dikenali kalau isinya persis sama.
    penutup = [g for g in groups if g.get("closing_entry")]
    sidik_lama = {l.sidik for l in lama if l.sidik}
    penutup_sama = [g for g in penutup if g.get("fingerprint") in sidik_lama]
    baru = [jv.buat(g, g.get("entry_date"), g["lines"], akun, voucher=g.get("reference") or ("" if g.get("auto_number") else g.get("je_number")),
                    sidik=g.get("fingerprint"), seimbang=bool(g.get("balanced"))) for g in groups if not g.get("closing_entry")]
    h = jv.cocokkan(baru, [l for l in lama if l.luar or (l.asal.payload or {}).get("left_out") != PENUTUP], terjawab)
    for b, l in h.ganti:
        g, r = b.asal, l.asal
        _lengkapi_dari_lama(g, r.payload, akun)
        g["replaces"] = (str(r.id), str(r.draft_id) if r.draft_id else None)
        g["replaces_number"] = r.je_number
        g["replaced"] = {"row_id": str(r.id), "number": r.je_number}
    for b, l in h.tahan:
        b.asal["version_of"] = {"number": l.nomor, "row_id": None if l.luar else str(l.asal.id), "draft_id": str(l.asal.id) if l.luar else str(l.asal.draft_id) if l.asal.draft_id else None,
                                "changes": h.susunan.get(id(b)) or jv.perubahan(b, l),
                                "status": "left out" if l.dikeluarkan else _status(l)}
    buang = {id(b.asal) for b in h.sama} | {id(b.asal) for b, _ in h.simpan} | {id(g) for g in penutup_sama}
    hilang = [{"je_number": l.nomor, "date": l.tanggal.isoformat() if l.tanggal else None, "description": (l.asal.payload or {}).get("description"),
               "amount": round(sum(n[0] for n in l.nilai), 2), "status": _status(l)} for l in h.hilang]
    sisa = [g for g in groups if id(g) not in buang]
    kembali = [dihapus[g["fingerprint"]] for g in sisa if g.get("fingerprint") in dihapus and not g.get("version_of")]
    boleh = {id(g) for g in sisa if not g.get("version_of") and not g.get("replaces")}
    kembar = [([b.asal for b in x], [l.nomor for l in y]) for x, y in jv.kembar([b for b in baru if id(b.asal) in boleh], lama)]
    return sisa, [b.asal for b in h.sama] + penutup_sama, len(h.simpan), {"hilang": hilang, "kembali": kembali, "kembar": kembar}


def _status(l: jv.Jurnal) -> str:
    return str(l.asal.status or "draft").lower() if l.luar or l.asal.draft_id else "not created"


def _catatan_kembali(nomor: List[str]) -> str:
    if not nomor:
        return ""
    n = len(nomor)
    return (f" {n:,} journal{'' if n == 1 else 's'} deleted in the app before {'is' if n == 1 else 'are'} back in this file: "
            + ", ".join(map(str, nomor[:5])) + (f" and {n - 5:,} more" if n > 5 else "") + ". Leave out the ones you do not need.")


def _catatan_hilang(hilang: List[Dict[str, Any]]) -> str:
    if not hilang:
        return ""
    n = len(hilang)
    return (f" {n:,} journal{'' if n == 1 else 's'} in the app {'is' if n == 1 else 'are'} no longer in this file: "
            + ", ".join(str(x["je_number"]) for x in hilang[:5]) + (f" and {n - 5:,} more" if n > 5 else "") + ". Nothing was deleted.")


def _tahan_yang_batal_diganti(groups: List[Dict[str, Any]], source_file_id: str) -> int:
    """Versi lamanya di-approve orang lain tepat saat file ini diproses, jadi tidak jadi diganti: versi barunya ikut ditahan."""
    dicari = {g["replaces"][0]: g for g in groups if g.get("replaces")}
    if not dicari:
        return 0
    R, D = dbc.JournalEntrySourceRow, dbc.JournalEntryDraft
    n = 0
    with dbc.SessionLocal() as s:
        for rid, no, status in s.query(R.id, R.je_number, D.status).outerjoin(D, D.id == R.draft_id).filter(R.id.in_(list(dicari)), R.deleted_at.is_(None)).all():
            g = dicari[str(rid)]
            for r in s.query(R).filter(R.source_file_id == source_file_id, R.je_number == g["je_number"], R.deleted_at.is_(None)).all():
                v = {"number": no, "row_id": str(rid), "changes": "", "status": str(status or "draft").lower()}
                r.payload = {**{k: x for k, x in (r.payload or {}).items() if k != "replaced"}, "version_of": v}
                r.is_valid, r.validation_notes = False, dbc.je_catatan_versi(v)
                n += 1
        s.commit()
    return n


def _buang_yang_sudah_ada(groups: List[Dict[str, Any]], lewat: List[Dict[str, Any]], company: str) -> Tuple[List[Dict[str, Any]], List[Any]]:
    """`lewat` = jurnal yang sudah dikenali dari file sebelumnya: ikut dibandingkan lebih dulu supaya pasangannya di aplikasi tidak
    dipakai untuk menolak jurnal baru yang kebetulan kembar (mis. dua biaya admin di hari yang sama)."""
    asli, groups = len(groups), [*lewat, *groups]
    with dbc.SessionLocal() as s:
        kelas = ganda.kelas_akun(s, company)
        alias = {k: str(v["acc_no"]) for k, v in dbc.peta_alias_coa(company).items()}
        kode = {**{k: v[0] for k, v in dbc.peta_kode_ke_acc_no(company, session=s).items()}, **{v.lower(): k for k, v in dbc.peta_kode_tampil(company).items()}}
        def acc(x: Any) -> str:
            x = str(x or "").strip().lower()
            return kode.get(x) or alias.get(x) or x
        idx = [i for i, g in enumerate(groups) if g.get("balanced") and g.get("entry_date") and not g.get("replaces") and not g.get("version_of")]
        dok = [ganda.dok_jurnal(groups[i].get("je_number"), groups[i]["entry_date"], groups[i].get("description"),
                                [dict(l, account_code=acc(l.get("account_code"))) for l in groups[i]["lines"]], kelas, groups[i].get("reference")) for i in idx]
        ada = ganda.sudah_ada(s, company, dok, kelas)
    awal = len(groups) - asli
    buang = {idx[i]: d for i, d in ada.items() if idx[i] >= awal}
    return [g for i, g in enumerate(groups) if i >= awal and i not in buang], list(buang.values())


def _nomori(groups: List[Dict[str, Any]], company: str) -> None:
    """Nomor halaman Journal Entry (JE-YYYY-MM-00001), melanjutkan nomor terakhir bulan itu di draft maupun Source Data."""
    F, R, D = dbc.JournalEntrySourceFile, dbc.JournalEntrySourceRow, dbc.JournalEntryDraft
    akhir: Dict[str, int] = {}
    with dbc.SessionLocal() as s:
        for g in groups:
            if g["entry_date"] is None:
                continue
            awalan = g["entry_date"].strftime("JE-%Y-%m-")
            if awalan not in akhir:
                ada = [n for (n,) in s.query(D.je_number).filter(D.management_client_id == company, D.je_number.like(awalan + "%")).all()]
                ada += [n for (n,) in s.query(R.je_number).join(F, F.id == R.source_file_id).filter(
                    F.management_client_id == company, F.deleted_at.is_(None), R.je_number.like(awalan + "%")).all()]
                akhir[awalan] = max((int(n[len(awalan):]) for n in ada if n[len(awalan):].isdigit()), default=0)
            akhir[awalan] += 1
            g["je_number"] = f"{awalan}{akhir[awalan]:05d}"
            if str(g.get("replaces_number") or "").startswith(awalan):       # versi baru memakai nomor versi lamanya
                g["je_number"] = g["replaces_number"]
                akhir[awalan] -= 1


# ============================================================
# ENDPOINT
# ============================================================

@router.post(
    "/import/upload",
    summary="Upload file laporan jurnal (CSV/Excel) + ekstraksi otomatis pakai template -> dicatat di Source Data (khusus Supervisor ke atas)",
    responses={
        201: {"description": "File diproses -- lihat ringkasan created/skipped di response. template_matched=false berarti belum ada template yang cocok, TIDAK ada draft yang dibuat."},
        400: {"description": "Tipe file tidak didukung, atau file terlalu besar."},
        401: {"description": "Unauthorized."},
        403: {"description": "Forbidden."},
    },
)
async def upload_journal_entry_import(
    file: UploadFile = File(...),
    management_client_id: str = Form(..., description="ID management_clients -- klien yang laporannya sedang diupload, WAJIB."),
    sheets: Optional[str] = Form(None, description='Nama sheet jurnal pilihan pengguna, JSON array. Kosong = sheet GL dan ADJ.'),
    current_user: Dict[str, Any] = Depends(_require_level_v1(3)),
    _bergantian: None = Depends(ganda.unggah_bergantian),
):
    require_company(current_user,management_client_id,3)
    content = await file.read()
    if len(content) > je_besar.MAKS_MB * 1024 * 1024:
        return gagal(
            message=f"File size ({len(content) / (1024*1024):.1f} MB) exceeds the {je_besar.MAKS_MB} MB limit.",
            errors={"code": "FILE_TOO_LARGE"},
            status_code=400,
        )

    pilihan: List[str] = []
    if sheets:
        try:
            pilihan = [str(x)[:100] for x in json.loads(sheets)][:100]
        except (ValueError, TypeError):
            return gagal(message="The chosen sheets could not be read.", errors={"code": "INVALID_SHEETS"}, status_code=400)

    # Simpan file asli ke Documents (kegagalan di sini tidak menggagalkan upload). Upload ulang dengan pilihan sheet: sudah tersimpan.
    if not pilihan:
        await run_in_threadpool(
            document_files.simpan_file_dokumen_aman, management_client_id, file.filename or "file", content,
            "Other", "journal_import", None, document_files.user_label(current_user), "Processed", "journal-entry",
        )

    t0 = time.perf_counter()
    file_type = _detect_file_type(file.filename or "file")
    client_id = current_user.get("id")  # management_users.id -- pemilik draft yang dibuat (akun yang login)
    created_by_name = current_user.get("nama") or current_user.get("username")

    cocok = None
    try:
        if not pilihan and len(content) <= MAX_UPLOAD_BYTES:      # template dibuat untuk laporan kecil satu sheet
            cocok = await run_in_threadpool(_cocokkan_template, content, file_type, management_client_id)
    except Exception as e:
        logger.warning(f"Gagal mencocokkan template Journal Entry Import untuk file {file.filename}: {e}")

    otomatis: Optional[Dict[str, Any]] = None
    sudah_masuk, lewat, disimpan, info_versi = 0, [], 0, {"hilang": [], "kembali": [], "kembar": []}
    if cocok is None:
        try:
            content, nama_baca = await run_in_threadpool(je_file.ke_xlsx, content, file.filename or "file")   # .ods, .xlsb, PDF, dst. -> .xlsx
            otomatis = await run_in_threadpool(_baca_otomatis, content, nama_baca, pilihan or None)
            otomatis["groups"], lewat, disimpan, info_versi = await run_in_threadpool(_saring_sudah_masuk, otomatis["groups"], management_client_id)
            sudah_masuk = len(lewat)
            if not otomatis["groups"] and disimpan:
                return ganda.respon(f"Nothing was changed. The journals already in the app are the same or more complete ({sudah_masuk + disimpan:,}).{_catatan_hilang(info_versi["hilang"])}")
            if not otomatis["groups"]:
                return ganda.respon(f"{ganda.PESAN} Every journal in this file already exists ({sudah_masuk:,}).{_catatan_hilang(info_versi["hilang"])}")
        except je_workbook.PilihSheet as e:
            return gagal(message=str(e), errors={"code": "CHOOSE_SHEETS", "sheets": e.sheets}, status_code=409)
        except ValueError as e:
            return gagal(message=str(e), errors={"code": "NO_JOURNALS"}, status_code=400)
        except Exception as e:  # noqa: BLE001
            logger.exception(f"Gagal membaca otomatis file {file.filename}: {e}")
            return gagal(message="This file could not be read. Open it in Excel, save it again as .xlsx, then upload it again.",
                         errors={"code": "READ_FAILED"}, status_code=400)
        cocok = ({"id": None, "ai_confidence": round(100 * sum(g["balanced"] for g in otomatis["groups"]) / len(otomatis["groups"]), 2), "ai_model_version": None,
                  "mapping_rules": {"format_type": "journal_workbook", "sheets": otomatis["sheets"], "already_uploaded": sudah_masuk}}, [])

    if cocok is None:
        return sukses(
            data={"template_matched": False, "groups_detected": 0, "created": 0, "drafts": []},
            message=(
                "No matching column pattern template found for this client & file format -- "
                "no draft was created. Create a new template first (see "
                "backend/migrations/seed_template_sau_jurnal_kas_kasir_excel.sql as an example) "
                "before this file type can be extracted automatically."
            ),
            status_code=201,
        )

    template, rows = cocok
    currency = (template.get("mapping_rules") or {}).get("currency_default", "IDR")
    info_periode: Optional[Dict[str, Any]] = None
    try:
        # extra_sheets (mis. sheet 'Jurnal sales pribadi' SAU) ikut diekstrak dengan resep yang sama
        ekstrak = otomatis or await run_in_threadpool(_ekstrak_dengan_sheet_tambahan, content, file_type, rows, template)
        # resep filter_periode_nama_file: hanya jurnal yang masuk periode di NAMA FILE yang diambil (sama seperti Sales)
        ekstrak["groups"], info_periode = _saring_periode_nama_file(
            ekstrak["groups"], template.get("mapping_rules") or {}, file.filename)
    except Exception as e:
        logger.error(f"Gagal ekstraksi file {file.filename} pakai template {template['id']}: {e}")
        file_gagal = await run_in_threadpool(dbc.create_je_source_file, {
            "client_id": management_client_id,
            "management_client_id": management_client_id,
            "file_name": file.filename,
            "file_type": file_type,
            "status_ekstraksi": "Failed",
            "status_mapping": "Failed",
            "template_id": template["id"],
            "processed_by": created_by_name,
            "uploaded_by": client_id,
        }, client_id)
        return sukses(
            data={
                **(file_gagal or {}),
                "template_matched": True, "groups_detected": 0, "rows_extracted": 0, "created": 0, "drafts": [],
                "note": f"Template found but extraction failed: {e}",
            },
            message=f"Template found but extraction failed: {e}",
            status_code=201,
        )

    groups = ekstrak["groups"]
    if not otomatis:   # file bertemplate: aturan versi yang sama, dikenali dari nomor jurnal di file
        groups, lewat, disimpan, info_versi = await run_in_threadpool(_saring_sudah_masuk, groups, management_client_id)
        sudah_masuk = len(lewat)
        if not groups and disimpan:
            return ganda.respon(f"Nothing was changed. The journals already in the app are the same or more complete ({sudah_masuk + disimpan:,}).{_catatan_hilang(info_versi["hilang"])}")
        if not groups and sudah_masuk:
            return ganda.respon(f"{ganda.PESAN} Every journal in this file already exists ({sudah_masuk:,}).{_catatan_hilang(info_versi["hilang"])}")

    # Data yang sudah ada di aplikasi (halaman mana pun: Sales, Purchase, Cash & Bank, Other, jurnal manual) tidak diproses lagi.
    groups, ada = await run_in_threadpool(_buang_yang_sudah_ada, groups, lewat, management_client_id)
    if ada and not any(g.get("balanced") for g in groups):
        return ganda.respon(ganda.kalimat(ada, len(ada) + sudah_masuk))
    sudah_masuk += len(ada)
    if otomatis:
        await run_in_threadpool(_nomori, groups, management_client_id)
        template["mapping_rules"]["already_uploaded"] = sudah_masuk
        # Sheet COA dan TB di file yang sama: untuk akun baru, saldo awal, dan pencocokan (bukan jurnal).
        template["mapping_rules"]["companion"] = await run_in_threadpool(je_companion_v1.baca_aman, content, nama_baca)
        template["mapping_rules"]["companion_version"] = je_companion_v1.VERSI_BACA

    hilang, kembali = info_versi["hilang"], info_versi["kembali"]
    kembar = [{"date": x[0]["entry_date"].isoformat() if x[0].get("entry_date") else None, "description": x[0].get("description"), "amount": x[0].get("total_debit") or 0,
               "journals": [g.get("je_number") for g in x], "existing": y[:20]} for x, y in info_versi["kembar"]]
    if kembar:
        template = {**template, "mapping_rules": {**(template.get("mapping_rules") or {}), "twins": {"count": len(kembar), "groups": kembar[:200]}}}
    if hilang:
        template = {**template, "mapping_rules": {**(template.get("mapping_rules") or {}), "missing_in_file": {"count": len(hilang), "journals": hilang[:200]}}}

    # Kode akun di file boleh kode tampilan (Source Account Code, migration 50) -> disimpan sebagai acc_no.
    ke_acc_no = {kode.lower(): acc for acc, kode in dbc.peta_kode_tampil(management_client_id).items()}
    # Nomor yang sama tetapi namanya milik akun lain: ditahan, tidak pernah dianggap akun yang sama.
    nama_file = {str(l.get("account_code") or "").strip(): str(l.get("account_name") or "") for g in groups for l in g["lines"] if l.get("account_code") and l.get("account_name")}
    bentrok = await run_in_threadpool(dbc.bentrok_kode_nama, management_client_id, nama_file)
    for g in groups:
        for l in g["lines"]:
            kode = str(l.get("account_code") or "").strip()
            if kode.lower() in bentrok:
                l["code_conflict"] = True
            elif kode:  # kode tampilan menang (sama dengan accNoDariKode di frontend)
                l["account_code"] = ke_acc_no.get(kode.lower(), kode)

    # Pencocokan akun ke COA company (tahap 1): kode akun yang tidak ada / nonaktif di COA -> baris TIDAK VALID
    # sampai user memetakan akunnya di tab Source Data (lihat db_client.je_coa_cek_file / je_coa_terapkan_pemetaan).
    try:
        peta_coa, _daftar_coa = await run_in_threadpool(dbc.peta_coa_untuk_import, management_client_id)
    except Exception as e:
        print(f"Error upload journal entry (COA): {e}")
        return gagal(message="Failed to read the Chart of Accounts (database error). Please upload the file again.",
                     errors={"code": "DB_ERROR"}, status_code=500)
    # Pemetaan permanen (alias) yang pernah disimpan user di modal Match Accounts -> dipakai otomatis (nomor 2).
    alias_coa = await run_in_threadpool(dbc.peta_alias_coa, management_client_id)
    aktif_coa_by_acc = {a["acc_no"].lower(): a for a in _daftar_coa}
    akun_otomatis: set = set()   # kode file yang dipetakan otomatis lewat alias
    akun_tidak_cocok: set = set()
    baris_coa_bermasalah = 0

    def _susun_baris_staging() -> List[Dict[str, Any]]:
        """1 group = 1 baris staging. is_valid = seimbang + punya nomor & tanggal; nomor yang
        sudah dipakai draft lain / dobel di file ini hanya DITANDAI (is_duplicate_candidate) --
        keputusan akhirnya saat 'Create Journal' (dilewati sebagai bentrok)."""
        di_file: set = set()
        hasil: List[Dict[str, Any]] = []
        for i, g in enumerate(groups, start=1):
            no = (g.get("je_number") or "").strip()
            tgl = g.get("entry_date")
            catatan = list(g.get("errors") or [])
            dobel = bool(no) and not g.get("auto_number") and no != g.get("replaces_number") and (no in di_file or dbc.get_je_draft_by_client_and_number(client_id, no, management_client_id) is not None)
            if no:
                di_file.add(no)
            if dobel:
                catatan.append("This je_number already exists (as a draft or earlier in this file).")
            if not no:
                catatan.append("Missing journal number.")
            if tgl is None:
                catatan.append("Missing entry date.")
            lines_g = g.get("lines") or []
            for l in lines_g:  # alias permanen: hanya untuk kode yang tidak ada / nonaktif di COA
                kode_l = str(l.get("account_code") or "").strip()
                a_l = peta_coa.get(kode_l.lower()) if kode_l else None
                if kode_l and (a_l is None or not a_l["aktif"] or l.get("code_conflict")):
                    al_l = alias_coa.get(kode_l.lower())
                    tujuan_l = aktif_coa_by_acc.get(str(al_l["acc_no"]).lower()) if al_l else None
                    if tujuan_l is not None:
                        l.pop("code_conflict", None)
                        l["original_account_code"] = kode_l  # supaya pemetaan bisa di-reset
                        l["original_account_name"] = str(l.get("account_name") or "")
                        l["account_code"] = tujuan_l["acc_no"]
                        l["account_name"] = tujuan_l["name"]
                        akun_otomatis.add(kode_l)
            for l in lines_g:  # kode lama klien (source_acc_no) -> acc_no; nama kosong diisi dari COA
                a = peta_coa.get(str(l.get("account_code") or "").strip().lower())
                if a and not l.get("code_conflict"):
                    l["account_code"] = a["acc_no"]
                    if not str(l.get("account_name") or "").strip():
                        l["account_name"] = a["name"]
            masalah_coa = dbc.je_akun_bermasalah(lines_g, peta_coa)
            if masalah_coa:
                akun_tidak_cocok.update(masalah_coa.keys())
                nonlocal baris_coa_bermasalah
                baris_coa_bermasalah += 1
                catatan.append(f"{dbc.JE_COA_NOTE_PREFIX}: " + ", ".join(sorted(masalah_coa)) + ".")
            if g.get("month_blank"):
                catatan.append(dbc.je_catatan_bulan_kosong(g["month_blank"]))
            if g.get("version_of"):
                catatan.append(dbc.je_catatan_versi(g["version_of"]))
            penutup = bool(g.get("closing_entry"))   # tidak dibuat, tetapi tetap bisa dikembalikan pengguna (Put back)
            if penutup:
                catatan.insert(0, f"{dbc.JE_LEFT_OUT_PREFIX} by {PENUTUP}")
            valid = bool(g.get("balanced")) and bool(no) and tgl is not None and not masalah_coa and not g.get("month_blank") and not g.get("version_of") and not penutup
            hasil.append({
                "row_no": i,
                "tanggal": tgl,
                "je_number": no,
                "description": g.get("description"),
                "source_type": g.get("source_type"),
                "line_count": len(g.get("lines") or []),
                "debit_total": g.get("total_debit") or 0,
                "credit_total": g.get("total_credit") or 0,
                "is_valid": valid,
                "validation_notes": "; ".join(dict.fromkeys(catatan)) or None,
                "is_duplicate_candidate": dobel,
                "payload": {
                    "entry_date": tgl.isoformat() if tgl else None,
                    "period_label": _period_label(tgl) if tgl else None,
                    "description": g.get("description"),
                    "source_type": g.get("source_type"),
                    "currency": currency,
                    "notes": g.get("notes") or None,
                    **{k: g[k] for k in ("auto_number", "fingerprint", "reference", "is_adjustment", "adjustment_category", "month_blank", "closing_entry", "version_of", "replaced") if g.get(k)},
                    **({"left_out": PENUTUP} if penutup else {}),
                    # Masalah dari pembacaan otomatis tidak hilang walau debit = kredit (cek ulang COA menghitung ulang validitas).
                    **({"blocked": True} if g.get("auto_number") and g.get("errors") else {}),
                    "lines": json.loads(json.dumps(g.get("lines") or [], default=str)),
                },
            })
        return hasil

    baris = await run_in_threadpool(_susun_baris_staging)
    rows_valid = sum(1 for b in baris if b["is_valid"])
    n_penutup = sum(1 for b in baris if b["payload"].get("left_out"))
    rows_invalid = len(baris) - rows_valid - n_penutup
    n_bulan_kosong = sum(1 for b in baris if b["payload"].get("month_blank"))
    duplicate_count = sum(1 for b in baris if b["is_duplicate_candidate"])
    tanggal_ada = sorted(b["tanggal"] for b in baris if b["tanggal"])
    if tanggal_ada:
        awal, akhir = _period_label(tanggal_ada[0]), _period_label(tanggal_ada[-1])
        period_label = awal if awal == akhir else f"{awal} - {akhir}"
    else:
        period_label = None

    source_file = await run_in_threadpool(dbc.create_je_source_file, {
        "client_id": management_client_id,
        "management_client_id": management_client_id,
        "file_name": file.filename,
        "file_type": file_type,
        "period_label": period_label,
        "rows_detected": len(baris),
        "rows_valid": rows_valid,
        "rows_invalid": rows_invalid,
        "duplicate_count": duplicate_count,
        "status_ekstraksi": "Completed" if baris and rows_invalid == 0 else "Needs Review",
        "status_mapping": "Completed",
        "confidence_score": template.get("ai_confidence"),
        "debit_total": round(sum(float(b["debit_total"]) for b in baris), 2),
        "credit_total": round(sum(float(b["credit_total"]) for b in baris), 2),
        "extraction_duration_ms": int((time.perf_counter() - t0) * 1000),
        "ai_model_version": template.get("ai_model_version"),
        "mapping_rules": template.get("mapping_rules"),
        "template_id": template["id"],
        "processed_by": created_by_name,
        "uploaded_by": client_id,
    }, client_id)
    if source_file is None:
        return gagal(message="Failed to save source file (database error).", status_code=500)

    # Insert massal 1 transaksi di threadpool (pola sama dengan Sales) -- semua-atau-tidak-sama-sekali.
    n_tersimpan = await run_in_threadpool(dbc.create_je_source_rows_bulk, baris, source_file["id"], management_client_id, client_id)
    if n_tersimpan != len(baris):
        await run_in_threadpool(dbc.update_je_source_file, source_file["id"],
                                {"status_ekstraksi": "Failed", "status_mapping": "Failed"}, client_id)
        return gagal(
            message="Extraction succeeded but saving the rows failed (database error).",
            errors={"code": "BULK_INSERT_FAILED"},
            status_code=500,
        )

    diganti = await run_in_threadpool(versi.terapkan, "journal-entry", [g["replaces"] for g in groups if g.get("replaces")], client_id, created_by_name)
    if diganti < sum(1 for g in groups if g.get("replaces")):
        n_tahan = await run_in_threadpool(_tahan_yang_batal_diganti, groups, source_file["id"])
        rows_valid, rows_invalid = rows_valid - n_tahan, rows_invalid + n_tahan
        await run_in_threadpool(dbc.je_coa_terapkan_pemetaan, source_file["id"], [], client_id)
    n_versi = sum(1 for g in groups if g.get("version_of"))

    if template["id"]:
        await run_in_threadpool(dbc.touch_je_import_template_usage, template["id"])

    # Baris yang menyentuh akun aset tetap: wajib dicocokkan di Source Data sebelum Create Journal (kecuali JE_ASSET_MATCH_REQUIRED=false).
    try:
        cek_aset = await run_in_threadpool(dbc.je_aset_cek_file, source_file["id"])
        baris_aset = int((cek_aset or {}).get("total_items", 0))
    except Exception:
        baris_aset = 0

    drafts_result = [
        {
            "je_number": b["je_number"] or "-",
            "ok": b["is_valid"],
            "message": (f"Ready to create ({b['line_count']} lines)." if b["is_valid"] else (b["validation_notes"] or "Invalid.")),
        }
        for b in baris
    ]
    return sukses(
        data={
            **{**source_file, "mapping_rules": {k: v for k, v in (source_file.get("mapping_rules") or {}).items() if k != "companion"}},
            "template_matched": True,
            "groups_detected": len(groups),
            "rows_extracted": len(baris),
            "skipped_no_key_rows": ekstrak.get("skipped_no_key", 0),
            "skipped_zero_lines": ekstrak.get("skipped_zero_lines", 0),
            "skipped_by_period": info_periode["dilewati"] if info_periode else 0,
            "file_name_period": info_periode["label"] if info_periode else None,
            "already_uploaded": sudah_masuk,
            "replaced": diganti,
            "kept": disimpan,
            "created": 0,  # draft baru dibuat lewat "Create Journal" (promote-to-journals)
            "drafts": drafts_result,
            "coa_unmatched_count": len(akun_tidak_cocok),
            "coa_unmatched_codes": sorted(akun_tidak_cocok)[:20],
            "coa_rows_affected": baris_coa_bermasalah,
            "coa_auto_mapped_count": len(akun_otomatis),
            "asset_candidate_count": baris_aset,
            "asset_match_required": bool(dbc.JE_ASSET_MATCH_REQUIRED),
            "month_blank_count": n_bulan_kosong,
            "changed_count": n_versi,
            "missing_count": len(hilang),
            "returned_count": len(kembali),
            "twin_count": len(kembar),
        },
        message=(
            f"{len(baris)} journal entries extracted ({rows_valid} valid, {rows_invalid} need review). "
            + (f"{sudah_masuk} were already uploaded before and were skipped. " if sudah_masuk else "")
            + (versi.catatan(diganti, disimpan).strip() + " " if diganti or disimpan else "")
            + (f"{len(akun_otomatis)} account code(s) were matched automatically from your saved mappings. " if akun_otomatis else "")
            + (f"{len(akun_tidak_cocok)} account code(s) in {baris_coa_bermasalah} journal entries are not in the Chart of Accounts -- match them in Source Data before creating journals. " if akun_tidak_cocok else "")
            + (f"{baris_aset} journal line(s) touch fixed asset accounts -- " + ("match them to the asset register in Source Data (Match Assets) before creating journals. " if dbc.JE_ASSET_MATCH_REQUIRED else "review them against the asset register in Source Data. ") if baris_aset else "")
            + (f"{n_bulan_kosong} journal entries have a blank Month in the file -- decide in Source Data whether to create them. " if n_bulan_kosong else "")
            + (f"{n_versi} look like changed versions of journals already in the app -- decide in Source Data whether to create them. " if n_versi else "")
            + (_catatan_hilang(hilang).strip() + " " if hilang else "")
            + (_catatan_kembali(kembali).strip() + " " if kembali else "")
            + (f"{n_penutup} closing entries were left out, because the app moves profit to equity itself. " if n_penutup else "")
            + (f"{info_periode['dilewati']} entries outside {info_periode['label']} (from the file name) were skipped. " if info_periode and info_periode["dilewati"] else "")
            + "Open Source Data and click Create Journal to create them."
        ),
        status_code=201,
    )

@router.get(
    "/import/templates",
    summary="Daftar Journal Entry Import Template aktif milik company (dipakai modal Mapping Rules tab Source Data)",
    responses={200: {"description": "OK."}, 401: {"description": "Unauthorized."}},
)
def daftar_je_import_template(
    management_client_id: str = Query(..., description="ID management_clients -- company aktif (Switch Company)."),
    _current_user: Dict[str, Any] = Depends(get_current_user_v1),
):
    require_company(_current_user,management_client_id,1)
    data = [ringkas_import_template(t) for t in dbc.list_je_import_templates(client_id=management_client_id, hanya_aktif=True)]
    return sukses(data=data, message="OK")
