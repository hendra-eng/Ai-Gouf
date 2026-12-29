"""
modules/financial_statements/psak118_store.py
===============================================
Simpan & baca pengaturan PSAK 118 per klien (migration 94). Setiap perubahan dicatat di fs_psak118_log.
Selama migration belum dijalankan, halaman tetap bisa dibuka memakai aturan bawaan; hanya penyimpanannya yang ditolak.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Dict, List

from sqlalchemy import text

import db_client as dbc
from . import psak118_core as pc, psak118_reports as pr


def siap() -> bool:
    with dbc.SessionLocal() as s:
        return s.execute(text("SELECT to_regclass('fs_psak118_accounts') IS NOT NULL AND to_regclass('fs_psak118_settings') IS NOT NULL")).scalar() is True


def _siapa(user: Dict[str, Any]) -> Dict[str, Any]:
    return {"u": user.get("id"), "n": user.get("nama") or user.get("username") or ""}


def rapikan_profil(p: Dict[str, Any]) -> Dict[str, Any]:
    hasil = {**pc.PROFIL_BAWAAN, **{k: v for k, v in (p or {}).items() if k in pc.PROFIL_BAWAAN}}
    if hasil["framework"] not in pc.KERANGKA:
        hasil["framework"] = None
    if hasil["presentation"] not in ("function", "nature"):
        hasil["presentation"] = "function"
    if hasil["financing_policy"] not in ("related", "all") or not hasil["customer_financing"]:
        hasil["financing_policy"] = "related"
    return hasil


def baca(client_id: str) -> Dict[str, Any]:
    """{ready, profile, measures, accounts: {kode: pilihan}, updated_at, updated_by}"""
    kosong = {"ready": False, "profile": dict(pc.PROFIL_BAWAAN), "measures": [], "accounts": {}, "updated_at": None, "updated_by": None}
    if not siap():
        return kosong
    with dbc.SessionLocal() as s:
        r = s.execute(text("SELECT profile, measures, updated_at, updated_by_name FROM fs_psak118_settings WHERE client_id = :c"), {"c": client_id}).first()
        akun = {x.account_code: {"category": x.category, "nature": x.nature, "report_name": x.report_name, "source": x.source, "reason": x.reason} for x in
                s.execute(text("SELECT account_code, category, nature, report_name, source, reason FROM fs_psak118_accounts WHERE client_id = :c"), {"c": client_id}).all()}
    return {**kosong, "ready": True, "accounts": akun, **({"profile": rapikan_profil(r.profile), "measures": r.measures or [],
            "updated_at": r.updated_at.isoformat(), "updated_by": r.updated_by_name} if r else {})}


def _log(s, client_id: str, apa: str, kode: Any, lama: Any, baru: Any, user: Dict[str, Any]) -> None:
    s.execute(text("INSERT INTO fs_psak118_log (client_id, what, account_code, before, after, created_by, created_by_name) "
                   "VALUES (:c, :w, :k, CAST(:a AS jsonb), CAST(:b AS jsonb), :u, :n)"),
              {"c": client_id, "w": apa, "k": kode, "a": json.dumps(lama), "b": json.dumps(baru), **_siapa(user)})


def simpan_pengaturan(client_id: str, bagian: Dict[str, Any], user: Dict[str, Any]) -> None:
    """`bagian` = {"profile": ...} dan / atau {"measures": ...}; yang tidak disebut tidak berubah."""
    with dbc.SessionLocal() as s, s.begin():
        s.execute(text("INSERT INTO fs_psak118_settings (client_id) VALUES (:c) ON CONFLICT DO NOTHING"), {"c": client_id})
        r = s.execute(text("SELECT profile, measures FROM fs_psak118_settings WHERE client_id = :c FOR UPDATE"), {"c": client_id}).first()
        lama = {"profile": r.profile, "measures": r.measures}
        for k, v in bagian.items():
            _log(s, client_id, "settings", None, {k: lama[k]}, {k: v}, user)
        baru = {**lama, **bagian}
        s.execute(text("UPDATE fs_psak118_settings SET profile = CAST(:p AS jsonb), measures = CAST(:m AS jsonb), updated_at = now(), updated_by = :u, updated_by_name = :n "
                       "WHERE client_id = :c"), {"c": client_id, "p": json.dumps(baru["profile"]), "m": json.dumps(baru["measures"]), **_siapa(user)})


def simpan_akun(client_id: str, daftar: List[Dict[str, Any]], user: Dict[str, Any]) -> int:
    """Kategori, sifat, dan nama baris None = kembali ke aturan bawaan. Nama baris yang tidak dikirim (mis. dari usulan AI) tidak berubah."""
    with dbc.SessionLocal() as s, s.begin():
        lama = {x.account_code: {"category": x.category, "nature": x.nature, "report_name": x.report_name, "source": x.source, "reason": x.reason} for x in
                s.execute(text("SELECT account_code, category, nature, report_name, source, reason FROM fs_psak118_accounts WHERE client_id = :c FOR UPDATE"), {"c": client_id}).all()}
        n = 0
        for a in daftar:
            baru = {k: a.get(k) for k in ("category", "nature", "report_name", "source", "reason")}
            if not a.get("report_name_sent"):
                baru["report_name"] = lama.get(a["code"], {}).get("report_name")
            if a["code"] in lama and lama[a["code"]] == baru:
                continue
            if baru["category"] is None and baru["nature"] is None and baru["report_name"] is None:
                if a["code"] not in lama:
                    continue
                s.execute(text("DELETE FROM fs_psak118_accounts WHERE client_id = :c AND account_code = :k"), {"c": client_id, "k": a["code"]})
                baru = {}
            else:
                s.execute(text("INSERT INTO fs_psak118_accounts (client_id, account_code, category, nature, report_name, source, reason, updated_by, updated_by_name) "
                               "VALUES (:c, :k, :category, :nature, :report_name, :source, :reason, :u, :n) ON CONFLICT (client_id, account_code) DO UPDATE SET category = excluded.category, "
                               "nature = excluded.nature, report_name = excluded.report_name, source = excluded.source, reason = excluded.reason, updated_at = now(), updated_by = excluded.updated_by, "
                               "updated_by_name = excluded.updated_by_name"), {"c": client_id, "k": a["code"], **baru, **_siapa(user)})
            _log(s, client_id, "account", a["code"], lama.get(a["code"], {}), baru, user)
            n += 1
    return n


def riwayat(client_id: str, batas: int = 100) -> List[Dict[str, Any]]:
    if not siap():
        return []
    with dbc.SessionLocal() as s:
        return [{"what": r.what, "code": r.account_code, "before": r.before, "after": r.after, "at": r.created_at.isoformat(), "by": r.created_by_name} for r in
                s.execute(text("SELECT what, account_code, before, after, created_at, created_by_name FROM fs_psak118_log WHERE client_id = :c ORDER BY id DESC LIMIT :n"),
                          {"c": client_id, "n": batas}).all()]


def campuran(client_id: str, dari: date, sampai: date) -> List[Dict[str, Any]]:
    """Jurnal akun laba rugi yang KETERANGANNYA menyebut bunga atau biaya bank, dijumlah per akun: [{code, kind, count, amount, sample}].
    Hanya bacaan; akun mana yang benar-benar campuran ditentukan psak118_reports.akun_campuran."""
    with dbc.SessionLocal() as s:
        rows = s.execute(text(
            "SELECT e.account_code, CASE WHEN e.description ~* :bunga THEN 'interest' ELSE 'bank_charge' END, count(*), sum(e.credit - e.debit), min(e.description) FROM gl_entries e "
            "WHERE e.client_id = :c AND NOT e.is_closing AND e.entry_type = 'post' AND e.entry_date BETWEEN :a AND :b "
            "AND NOT EXISTS (SELECT 1 FROM gl_entries z WHERE z.cancels_entry_id = e.id) AND (e.description ~* :bunga OR e.description ~* :bank) AND e.description !~* :bukan "
            "AND EXISTS (SELECT 1 FROM management_client_coa k WHERE k.client_id = e.client_id AND k.acc_no = e.account_code "
            "AND k.account_classification NOT IN ('ASSET', 'LIABILITY', 'EQUITY')) GROUP BY 1, 2"),
            {"c": client_id, "a": dari, "b": sampai, "bunga": pr.POLA_BUNGA, "bank": pr.POLA_BANK, "bukan": pr.POLA_BUKAN}).all()
    return [{"code": k, "kind": j, "count": n, "amount": round(float(v), 2), "sample": (c or "")[:120]} for k, j, n, v, c in rows]
