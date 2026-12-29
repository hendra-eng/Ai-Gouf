"""
modules/financial_statements/tb_sumber.py
===========================================
Satu sumber untuk Trial Balance dan Financial Statements.

    transaksi -> post -> gl_entries -> gl_monthly_balances -> Trial Balance -> laporan keuangan

`gl_monthly_balances` (migration 85) adalah saldo per akun per bulan. Balance Sheet, P&L, Cash Flow, dan Changes in Equity
sudah membacanya lewat saldo_bulanan.BukuBulanan; modul ini membaca tabel yang SAMA untuk halaman Trial Balance, sehingga
keduanya tidak mungkin memakai angka yang berbeda.

Klien yang buku besarnya belum active, atau masih punya antrean yang belum tercatat, memakai baris jurnal posted yang juga
dipakai laporan keuangan dalam keadaan itu.
"""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import text
from sqlalchemy.orm import Session

import db_client as dbc
from . import gl_ledger, saldo_bulanan

# Nilai yang berlaku: baris 'cancel' menyimpan sisi yang ditukar, jadi mengurangi sisi asalnya (sama dengan migration 85).
_D = "SUM(CASE WHEN e.entry_type = 'post' THEN e.debit ELSE -e.credit END)"
_K = "SUM(CASE WHEN e.entry_type = 'post' THEN e.credit ELSE -e.debit END)"
_N = "SUM(CASE WHEN e.entry_type = 'post' THEN 1 ELSE -1 END)"


def _akhir_bulan(t: date) -> date:
    return t.replace(day=calendar.monthrange(t.year, t.month)[1])


def _bulan_sebagian(dari: Optional[date], sampai: date) -> Set[date]:
    """Bulan yang tidak dipakai utuh, jadi harus dibaca per hari dari gl_entries."""
    hasil = set()
    if sampai != _akhir_bulan(sampai):
        hasil.add(sampai.replace(day=1))
    if dari is not None and dari.day != 1 and dari <= sampai:
        hasil.add(dari.replace(day=1))
    return hasil


def _dari_tabel(client_id: str, dari: Optional[date], sampai: date, kode_dikenal: Set[str]) -> Optional[Dict[str, Any]]:
    if not saldo_bulanan.siap():
        return None
    for percobaan in range(2):
        with Session(dbc.engine) as s:
            # Satu potret untuk status, antrean, dan semua angka.
            s.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            st = gl_ledger.status_klien(s, client_id)
            if not st or st["mode"] != "active":
                return None
            if not gl_ledger._antrean(s, client_id):
                return _baca_tabel(s, client_id, dari, sampai, kode_dikenal)
        if percobaan:
            return None
        try:
            gl_ledger.bereskan_antrean(client_id)
        except Exception as e:  # noqa: BLE001
            gl_ledger.logger.warning("Antrean buku besar klien %s belum bisa dicatat, Trial Balance memakai cara lama: %s", client_id, e)
            return None
    return None


def _baca_tabel(s, client_id: str, dari: Optional[date], sampai: date, kode_dikenal: Set[str]) -> Dict[str, Any]:
    p: Dict[str, Any] = {"c": client_id, "t": sampai, "h": sorted(_bulan_sebagian(dari, sampai))}
    rows = [tuple(r) for r in s.execute(text(
        "SELECT account_code, month, is_closing, SUM(debit), SUM(credit), SUM(entries) FROM gl_monthly_balances "
        "WHERE client_id = :c AND month <= :t AND NOT (month = ANY(CAST(:h AS date[]))) "
        "GROUP BY 1, 2, 3 HAVING SUM(entries) > 0 OR SUM(debit) <> 0 OR SUM(credit) <> 0"), p).all()]
    if p["h"]:
        rows += [tuple(r) for r in s.execute(text(
            f"SELECT e.account_code, e.entry_date, e.is_closing, {_D}, {_K}, {_N} FROM gl_entries e WHERE e.client_id = :c AND e.entry_date <= :t "
            f"AND date_trunc('month', e.entry_date)::date = ANY(CAST(:h AS date[])) GROUP BY 1, 2, 3 HAVING {_N} > 0 OR {_D} <> 0 OR {_K} <> 0"), p).all()]
    luar = sorted({r[0] for r in rows} - kode_dikenal)
    nama = dict(s.execute(text(
        "SELECT DISTINCT ON (e.account_code) e.account_code, e.account_name FROM gl_entries e WHERE e.client_id = :c AND e.account_code = ANY(:k) "
        f"AND {gl_ledger._BERLAKU} ORDER BY e.account_code, e.entry_date, e.id"), {"c": client_id, "k": luar}).all()) if luar else {}
    # Penyesuaian dibaca dari baris buku besar, karena tabel bulanan tidak memisahkannya. Per hari, sejak 1 Januari: untuk
    # periode yang diminta sekaligus untuk kolom per bulan.
    harian = [{"tanggal": t, "account_code": k, "debit": float(d), "kredit": float(kr), "is_adjustment": True} for k, t, d, kr in s.execute(text(
        f"SELECT e.account_code, e.entry_date, {_D}, {_K} FROM gl_entries e WHERE e.client_id = :c AND e.is_adjustment AND NOT e.is_closing "
        f"AND e.entry_date <= :t AND e.entry_date >= :d GROUP BY 1, 2 HAVING {_N} > 0"),
        {**p, "d": min(dari or date(sampai.year, 1, 1), date(sampai.year, 1, 1))}).all()]
    jurnal = s.execute(text(f"SELECT count(DISTINCT e.journal_key) FROM gl_entries e WHERE e.client_id = :c AND e.entry_date <= :t "
                            f"AND NOT (e.is_closing AND e.entry_date >= :a) AND {gl_ledger._BERLAKU}"), {**p, "a": date(sampai.year, 1, 1)}).scalar() or 0
    return {
        "sumber": "ledger", "penyesuaian": penyesuaian_dari_baris(harian, dari or date(sampai.year, 1, 1), sampai),
        "penyesuaian_bulanan": penyesuaian_per_bulan(harian, sampai), "jurnal": int(jurnal),
        "baris": [{"sumber": "year_end_closing" if tutup else "ledger", "tanggal": tgl, "account_code": kode, "account_name": nama.get(kode),
                   "debit": float(d), "kredit": float(k), "status": "posted", "jumlah": int(n)} for kode, tgl, tutup, d, k, n in rows],
    }


def penyesuaian_dari_baris(baris: List[Dict[str, Any]], dari: date, sampai: date) -> Dict[str, Tuple[float, float]]:
    hasil: Dict[str, List[float]] = {}
    for b in baris:
        if b.get("is_adjustment") and b.get("sumber") != "year_end_closing" and b.get("tanggal") and dari <= b["tanggal"] <= sampai:
            t = hasil.setdefault(str(b.get("account_code") or "").strip() or "(no code)", [0.0, 0.0])
            t[0] += float(b.get("debit") or 0)
            t[1] += float(b.get("kredit") or 0)
    return {k: (d, kr) for k, (d, kr) in hasil.items()}


def penyesuaian_per_bulan(baris: List[Dict[str, Any]], sampai: date) -> Dict[str, Dict[int, Tuple[float, float]]]:
    """{kode akun: {bulan 1..12: (debit, kredit)}} jurnal penyesuaian sejak 1 Januari tahun `sampai`."""
    hasil: Dict[str, Dict[int, Tuple[float, float]]] = {}
    for bulan in range(1, sampai.month + 1):
        awal = date(sampai.year, bulan, 1)
        for kode, nilai in penyesuaian_dari_baris(baris, awal, min(_akhir_bulan(awal), sampai)).items():
            hasil.setdefault(kode, {})[bulan] = nilai
    return hasil


def baca(client_id: str, dari: Optional[date], sampai: date, kode_dikenal: Set[str]) -> Dict[str, Any]:
    """Saldo posted s.d. `sampai` untuk Trial Balance: {sumber, baris, penyesuaian, penyesuaian_bulanan, jurnal}. `dari` = awal periode yang diminta;
    baris sebelum itu tetap ikut (saldo awal). `sumber`: 'ledger' = tabel saldo bulanan, 'modules' = baris jurnal posted."""
    hasil = _dari_tabel(client_id, dari, sampai, kode_dikenal)
    if hasil is not None:
        return hasil
    baris = dbc.ambil_baris_jurnal_posted_transaksi(management_client_id=client_id, sampai_tanggal=sampai, termasuk_penutup=True, ringkas=True)
    return {"sumber": "modules", "baris": baris, "jurnal": None,
            "penyesuaian": penyesuaian_dari_baris(baris, dari or date(sampai.year, 1, 1), sampai),
            "penyesuaian_bulanan": penyesuaian_per_bulan(baris, sampai)}


def periode_terisi(client_id: str) -> Optional[Dict[int, Set[int]]]:
    """{tahun: {bulan yang punya jurnal}} dari tabel saldo bulanan. None = klien belum memakai buku besar permanen."""
    if not saldo_bulanan.siap():
        return None
    with Session(dbc.engine) as s:
        st = gl_ledger.status_klien(s, client_id)
        if not st or st["mode"] != "active" or gl_ledger._antrean(s, client_id):
            return None
        rows = s.execute(text("SELECT month FROM gl_monthly_balances WHERE client_id = :c GROUP BY 1 HAVING SUM(entries) > 0"), {"c": client_id}).all()
    hasil: Dict[int, Set[int]] = {}
    for (bulan,) in rows:
        hasil.setdefault(bulan.year, set()).add(bulan.month)
    return hasil
