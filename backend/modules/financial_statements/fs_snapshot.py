"""
modules/financial_statements/fs_snapshot.py
=============================================
Laporan & mapping yang dibekukan saat tutup buku (migration 84).

Saat FY ditutup, dalam transaksi yang sama disimpan: mapping efektif semua akun, saldo & mutasi per akun, dan kelima
laporan + notes. Setelah itu:
    - Laporan yang periodenya BERAKHIR di tahun tertutup memakai mapping beku (Buku.untuk). Mengubah mapping, sub akun,
      atau standard code sekarang tidak menggeser laporan tahun yang sudah ditutup.
    - Laporan tahun berjalan memakai mapping sekarang, termasuk kolom pembandingnya: satu laporan = satu cara mengelompokkan.
    - `bandingkan` menghitung ulang tahun tertutup dari buku besar dan mencocokkannya dengan yang diterbitkan.
Membuka kembali tahun menandai snapshot-nya superseded (tidak dihapus); menutup lagi membuat snapshot baru.
"""

from __future__ import annotations

import json
import time
from datetime import date
from typing import Any, Dict, Iterator, List, Optional, Tuple, Union

from sqlalchemy import text

import db_client as dbc
from . import mapped

SISTEM = {"id": None, "nama": "System (migration 84)"}
# Yang menentukan letak akun di laporan.
KOLOM_LETAK = ("section", "line", "equity_component", "cash_flow_category", "cash_flow_line", "cash_flow_direct", "note_key")

_siap = {"ya": False, "cek": 0.0}


def siap(session) -> bool:
    if _siap["ya"]:
        return True
    if dbc.engine.dialect.name != "postgresql" or (_siap["cek"] and time.monotonic() - _siap["cek"] < 60):
        return False
    ada = bool(session.execute(text("SELECT to_regclass('fs_closing_snapshots') IS NOT NULL AND to_regclass('fs_mapping_log') IS NOT NULL")).scalar())
    _siap.update(ya=ada, cek=time.monotonic())
    return ada


# ============================================================
# MEMBEKUKAN
# ============================================================

def peta_efektif(buku: mapped.Buku) -> Dict[str, Dict[str, Any]]:
    """Mapping lengkap untuk disimpan. Baris arus kas langsung yang tadinya otomatis ditulis eksplisit, supaya perubahan
    aturan otomatis di aplikasi pun tidak mengubah laporan tahun tertutup."""
    hasil = {}
    for kode, info in buku.peta.items():
        langsung = mapped.baris_langsung_efektif(info)
        hasil[kode] = {**info, "cash_flow_direct": langsung["key"] if langsung and langsung["activity"] == "operating" else None}
    return hasil


def susun_laporan(buku: mapped.Buku, dari: date, sampai: date) -> Dict[str, Any]:
    lalu = date(sampai.year - 1, 12, 31)
    ada_lalu = bool(buku.awal_pembukuan and buku.awal_pembukuan <= lalu)
    return {
        "balance_sheet": mapped.susun_neraca(buku, sampai, lalu if ada_lalu else None),
        "profit_loss": mapped.susun_laba_rugi(buku, dari, sampai, (buku.awal_pnl(lalu), lalu) if ada_lalu else None, None, True),
        "changes_in_equity": mapped.susun_perubahan_ekuitas(buku, dari, sampai),
        "cash_flow_indirect": mapped.susun_arus_kas(buku, dari, sampai),
        "cash_flow_direct": mapped.susun_arus_kas_langsung(buku, dari, sampai),
    }


def _angka_akun(buku: mapped.Buku, dari: date, sampai: date) -> Dict[str, List[float]]:
    hasil = {}
    for kode, _ in buku.akun():
        saldo, mutasi = mapped._r(buku.saldo(kode, sampai)), mapped._r(buku.mutasi(kode, dari, sampai))
        if saldo or mutasi:
            hasil[kode] = [saldo, mutasi]
    return hasil


def _total(laporan: Dict[str, Any]) -> Dict[str, float]:
    n = laporan["balance_sheet"]["totals"]
    lr = laporan["profit_loss"]
    return {
        "assets": n["assets"], "liabilities": n["liabilities"], "equity": n["equity"],
        "revenue": next(r["total"] for r in lr["rows"] if r["type"] == "section" and r["key"] == "revenue"),
        "net_profit": lr["summary"]["net_profit"]["amount"],
        "ending_cash": laporan["cash_flow_indirect"]["balance_sheet_ending_cash"],
    }


def bekukan(session, client_id: str, fy: int, revisi: int, dari: date, sampai: date, buku: mapped.Buku, user: Dict[str, Any], sumber: str = "closing") -> None:
    """Simpan snapshot dalam transaksi pemanggil. `buku` = buku yang dipakai menghitung jurnal penutupnya."""
    if not siap(session):
        return
    from . import fs_store
    peta = peta_efektif(buku)
    beku = buku.dengan_peta(peta)
    laporan = susun_laporan(beku, dari, sampai)
    laporan["notes"] = fs_store.susun_notes(client_id, beku, dari, sampai)
    session.execute(text(
        "INSERT INTO fs_closing_snapshots (client_id, fiscal_year, period_start, period_end, closing_revision, source, mapping, accounts, totals, statements, created_by, created_by_name) "
        "VALUES (:c, :fy, :a, :b, :r, :src, CAST(:m AS jsonb), CAST(:ak AS jsonb), CAST(:t AS jsonb), CAST(:s AS jsonb), CAST(:u AS uuid), :n)"),
        {"c": client_id, "fy": fy, "a": dari, "b": sampai, "r": revisi, "src": sumber, "m": json.dumps(peta, default=str),
         "ak": json.dumps(_angka_akun(beku, dari, sampai)), "t": json.dumps(_total(laporan)), "s": json.dumps(laporan, default=str),
         "u": user.get("id") or None, "n": user.get("nama") or user.get("username")})


def gugurkan(session, client_id: str, fy: int, alasan: str, user: Dict[str, Any]) -> None:
    if siap(session):
        session.execute(text("UPDATE fs_closing_snapshots SET status = 'superseded', superseded_at = now(), superseded_by_name = :n, superseded_reason = :a "
                             "WHERE client_id = :c AND fiscal_year = :fy AND status = 'active'"),
                        {"c": client_id, "fy": fy, "a": alasan, "n": user.get("nama") or user.get("username")})


def isi_tahun_lama() -> Iterator[Tuple[str, int, Union[float, Exception]]]:
    """Migration 84: bekukan tahun yang sudah tertutup tetapi belum punya snapshot. Hasil = laba sekarang - laba saat ditutup."""
    from . import fs_store
    s = dbc.SessionLocal()
    try:
        FC = dbc.ManagementClientFiscalClosing
        punya = {(str(c), fy) for c, fy in s.execute(text("SELECT client_id, fiscal_year FROM fs_closing_snapshots WHERE status = 'active'"))}
        antre = [(str(f.client_id), f.fiscal_year, f.revision or 0, f.period_start, f.period_end, float(f.net_profit or 0), f.closed_by_name)
                 for f in s.query(FC).filter(FC.status == "closed").order_by(FC.client_id, FC.fiscal_year) if (str(f.client_id), f.fiscal_year) not in punya]
        for kid, fy, revisi, dari, sampai, laba, _ in antre:
            nama = (dbc.get_management_client_by_id(kid) or {}).get("nama_client") or kid
            try:
                buku = fs_store.buat_buku(kid)
                buku = buku.dengan_peta(buku.peta)  # mapping sekarang, tanpa mapping beku tahun lain
                bekukan(s, kid, fy, revisi, dari, sampai, buku, SISTEM, "backfill")
                s.commit()
                yield nama, fy, round(buku.laba(dari, sampai) - laba, 2)
            except Exception as e:  # noqa: BLE001 -- satu klien gagal tidak menghentikan yang lain
                s.rollback()
                yield nama, fy, e
    finally:
        s.close()


# ============================================================
# MEMBACA
# ============================================================

def peta_beku(client_id: str) -> List[Tuple[date, Dict[str, Any], Dict[str, Dict[str, Any]]]]:
    """(akhir periode, info versi, mapping) semua tahun tertutup, urut tanggal -- bentuk Buku.peta_beku."""
    s = dbc.SessionLocal()
    try:
        if not siap(s):
            return []
        return [(r[0], {"fiscal_year": r[1], "period_end": r[0].isoformat(), "frozen_at": r[2].isoformat(), "source": r[3]}, r[4]) for r in s.execute(text(
            "SELECT period_end, fiscal_year, created_at, source, mapping FROM fs_closing_snapshots WHERE client_id = :c AND status = 'active' ORDER BY period_end"),
            {"c": client_id})]
    finally:
        s.close()


def akun_beda(a: Dict[str, Dict[str, Any]], b: Dict[str, Dict[str, Any]], kode: Optional[Any] = None) -> List[str]:
    """Akun yang letaknya di laporan berbeda antara dua mapping. Baris langsung otomatis vs tertulis tidak dihitung beda."""
    def letak(info):
        langsung = mapped.baris_langsung_efektif(info)
        return tuple(info.get(k) for k in KOLOM_LETAK if k != "cash_flow_direct") + ((langsung or {}).get("key"),)
    return sorted(k for k in (a.keys() & b.keys() if kode is None else kode) if k in a and k in b and letak(a[k]) != letak(b[k]))


# Kolom mapping yang terlihat di tiap laporan, dan jenis akunnya.
_TERLIHAT = {
    "balance_sheet": ("BS", ("section", "line")), "profit_loss": ("PL", ("section", "line")), "equity": ("BS", ("section", "equity_component")),
    "cash_flow": (None, ("cash_flow_category", "cash_flow_line", "cash_flow_direct")), "notes": (None, ("note_key", "section", "line")),
}


def info_versi(buku: mapped.Buku, awal_tampil: Optional[date] = None, laporan: str = "balance_sheet") -> Dict[str, Any]:
    """Untuk laporan: versi mapping yang dipakai, dan tahun tertutup yang ikut tampil tetapi dikelompokkan ulang (hanya
    kalau perbedaannya memang terlihat di laporan itu)."""
    jenis, kolom = _TERLIHAT[laporan]
    beda = []
    if awal_tampil:
        for akhir, info, peta in buku.peta_beku:
            if akhir < awal_tampil:
                continue
            for kode in akun_beda(peta, buku.peta):
                a, b = ({**x, "cash_flow_direct": (mapped.baris_langsung_efektif(x) or {}).get("key")} for x in (peta[kode], buku.peta[kode]))
                if jenis in (None, a["jenis"], b["jenis"]) and any(a.get(k) != b.get(k) for k in kolom):
                    beda.append(info["fiscal_year"])
                    break
    return {"version": buku.versi_mapping, "regrouped_years": beda}


def _rinci(s, client_id: str, syarat: str, p: Dict[str, Any], kolom: str = "") -> List[Dict[str, Any]]:
    return [dict(r) for r in s.execute(text(
        "SELECT id, fiscal_year, period_start, period_end, closing_revision, status, source, totals, created_at, created_by_name, superseded_at, "
        f"superseded_by_name, superseded_reason{kolom} FROM fs_closing_snapshots WHERE client_id = :c {syarat} ORDER BY fiscal_year DESC, id DESC"),
        {"c": client_id, **p}).mappings()]


def _iso(d: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in d.items()}


def _hitung_ulang(buku: mapped.Buku, dari: date, sampai: date) -> Dict[str, Any]:
    b = buku.untuk(sampai)
    lap = {"balance_sheet": mapped.susun_neraca(b, sampai), "profit_loss": mapped.susun_laba_rugi(b, dari, sampai), "cash_flow_indirect": mapped.susun_arus_kas(b, dari, sampai)}
    return _total(lap)


def daftar_tahun(client_id: str, buku: mapped.Buku) -> List[Dict[str, Any]]:
    """Snapshot semua penutupan + pencocokannya dengan buku besar sekarang (hanya yang aktif)."""
    s = dbc.SessionLocal()
    try:
        if not siap(s):
            return []
        hasil = []
        for r in _rinci(s, client_id, "", {}, ", mapping, accounts"):
            peta, akun = r.pop("mapping"), r.pop("accounts")
            if r["status"] == "active":
                kini = _hitung_ulang(buku, r["period_start"], r["period_end"])
                r["current_totals"] = kini
                r["matches"] = all(abs(kini[k] - r["totals"][k]) < 0.01 for k in kini) and akun == _angka_akun(buku.untuk(r["period_end"]), r["period_start"], r["period_end"])
                r["remapped_accounts"] = len(akun_beda(peta, buku.peta, akun))
            hasil.append(_iso(r))
        return hasil
    finally:
        s.close()


def detail_tahun(client_id: str, snapshot_id: int, buku: mapped.Buku) -> Optional[Dict[str, Any]]:
    """Laporan yang diterbitkan + per akun: angka terbit, angka sekarang, letak saat itu, letak sekarang."""
    s = dbc.SessionLocal()
    try:
        if not siap(s):
            return None
        r = next(iter(_rinci(s, client_id, "AND id = :i", {"i": snapshot_id}, ", mapping, accounts, statements")), None)
        if r is None:
            return None
        peta, terbit = r.pop("mapping"), r.pop("accounts")
        aktif = r["status"] == "active"
        kini = _angka_akun(buku.untuk(r["period_end"]), r["period_start"], r["period_end"]) if aktif else {}
        akun = []
        for kode in sorted(set(terbit) | set(kini)):
            info = peta.get(kode) or buku.peta[kode]
            i = 0 if info["jenis"] == "BS" else 1  # neraca: saldo akhir; laba rugi: mutasi tahun itu
            a, b = terbit.get(kode, [0.0, 0.0])[i], kini.get(kode, [0.0, 0.0])[i]
            sekarang = buku.peta.get(kode)
            pindah = bool(sekarang and akun_beda({kode: info}, {kode: sekarang}))
            letak = lambda x: {"section": x["section"], "line": x["line"], "cash_flow_category": x["cash_flow_category"], "cash_flow_line": x["cash_flow_line"]}  # noqa: E731
            akun.append({
                "code": kode, "name": info["name"], "published": mapped._r(mapped.tampil(info, a)),
                "current": mapped._r(mapped.tampil(info, b)) if aktif else None, "difference": mapped._r(mapped.tampil(info, b - a)) if aktif else None,
                "mapping": letak(info), "current_mapping": letak(sekarang) if pindah else None,
            })
        return {**_iso(r), "accounts": akun}
    finally:
        s.close()


# ============================================================
# RIWAYAT MAPPING
# ============================================================

def catat_mapping(session, client_id: str, coa_id: str, aksi: str, lama: Dict[str, Any], baru: Dict[str, Any], user: Optional[Dict[str, Any]]) -> None:
    ubah = {k: [lama.get(k) or None, baru.get(k) or None] for k in lama.keys() | baru.keys() if (lama.get(k) or None) != (baru.get(k) or None)}
    if not ubah or not siap(session):
        return
    user = user or {}
    session.execute(text(
        "INSERT INTO fs_mapping_log (client_id, coa_id, account_code, account_name, action, changes, created_by, created_by_name) "
        "SELECT :c, c.id, c.acc_no, c.account_name, :a, CAST(:u AS jsonb), CAST(:uid AS uuid), :n FROM management_client_coa c WHERE c.id = :coa"),
        {"c": client_id, "coa": coa_id, "a": aksi, "u": json.dumps(ubah), "uid": user.get("id") or None, "n": user.get("nama") or user.get("username")})


def riwayat_mapping(client_id: str, batas: int = 100) -> List[Dict[str, Any]]:
    s = dbc.SessionLocal()
    try:
        if not siap(s):
            return []
        return [_iso(dict(r)) for r in s.execute(text(
            "SELECT id, account_code, account_name, action, changes, created_at, created_by_name FROM fs_mapping_log WHERE client_id = :c ORDER BY id DESC LIMIT :n"),
            {"c": client_id, "n": batas}).mappings()]
    finally:
        s.close()
