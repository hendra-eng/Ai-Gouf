"""
modules/transactions/pihak_uraian.py
====================================
Ambil NAMA PIHAK (pengirim/penerima) dari uraian mutasi rekening koran.

Uraian transfer antarbank di rekening koran memuat kode BIC bank lawan + "/" + nama, mis.:
    20260618BMRIIDJA01009 934630621 CENAIDJA/ASEP SURYONO 2026061814239344
    20260623BMRIIDJA01009 935863454 BRINIDJA/GAR BALI 20260623123588960299
    -> "ASEP SURYONO", "GAR BALI"

Hanya yang tertulis eksplisit yang diambil (tanpa menebak). Biaya bank, pajak, BPJS, fee BI-FAST, dan transfer
internal tidak punya pola ini, jadi hasilnya None (kolom pihak dibiarkan kosong).

POLA yang sama dipakai di frontend (src/lib/reportsGlExtract.ts: pihakDariUraian) dan di SQL backfill
(scripts/isi_counterparty_bank_cash.sql). Ubah ketiganya bersamaan kalau pola ditambah.
"""

from __future__ import annotations

import re
from typing import Optional

# 4 huruf bank + "ID" (Indonesia) + 2 huruf kota (BIC/SWIFT 8 karakter), lalu "/" dan nama.
# Nama berhenti di angka / "[" (spasi + nomor referensi, "[Auto rule: ...]").
POLA = re.compile(r"[A-Z]{4}ID[A-Z]{2}/([A-Z][A-Za-z .,'&-]{1,80})")


def pihak_dari_uraian(uraian: Optional[str]) -> Optional[str]:
    m = POLA.search(uraian or "")
    if not m:
        return None
    nama = re.sub(r"\s+", " ", m.group(1)).strip(" .,&-")
    return nama[:255] if len(nama) >= 3 else None
