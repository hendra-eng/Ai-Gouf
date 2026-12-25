"""
modules/financial_statements/tb_cocok.py
==========================================
Mencocokkan laporan keuangan dengan Trial Balance, dan mengumpulkan hal yang perlu dibereskan sebelum laporan dipakai.

Sisi Trial Balance dijumlahkan langsung dari saldo per akun (tb_sumber), TANPA mesin penyusun laporan. Sisi laporan diambil
dari hasil jadi mapped.susun_*. Jadi akun yang terlewat, terhitung dua kali, atau berpindah tempat di laporan akan ketahuan.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Dict, List

from sqlalchemy import func, select

import db_client as dbc
from . import fs_store, mapped, saldo_bulanan, tb_sumber

TOLERANSI = 1.0  # rupiah, sama dengan pemeriksaan di laporan
_LABEL_SEKSI = dict(mapped.SEKSI_NERACA + mapped.SEKSI_LABA_RUGI)

# Peringatan mapping yang bisa menaruh angka di baris yang salah. Hanya akun bersaldo yang dilaporkan.
_PENTING = ("unknown_classification", "section_from_classification", "no_equity_component", "no_cash_flow_mapping")


def tujuan_akun(info: Dict[str, Any]) -> Dict[str, Any]:
    """Tempat 1 akun di laporan keuangan, untuk kolom "Goes to"."""
    return {
        "statement": "Balance Sheet" if info["jenis"] == "BS" else "Profit & Loss",
        "section": info["section"], "section_label": _LABEL_SEKSI.get(info["section"], info["section"]), "line": info["line"],
        "cash_flow": info.get("cash_flow_line") if info["jenis"] == "BS" else None,
        "is_cash": info.get("cash_flow_category") == "CASH", "coa_id": info.get("coa_id"),
        "warnings": [{"code": w, "message": mapped.PERINGATAN.get(w, w)} for w in info.get("warnings") or []],
    }


def tujuan_per_akun(client_id: str, sampai: date) -> Dict[str, Dict[str, Any]]:
    buku = fs_store.buat_buku(client_id, pakai_cache=True).untuk(sampai)
    return {k: tujuan_akun(i) for k, i in buku.peta.items()}


def saldo_dari_baris(baris: List[Dict[str, Any]], dari: date, sampai: date) -> Dict[str, Dict[str, float]]:
    """{'saldo': {kode: debit - kredit s.d. sampai}, 'periode': {kode: mutasi dalam [dari, sampai]}}. Jurnal penutup tahun yang
    sama dengan `sampai` tidak ikut (akun laba rugi tahun itu harus tetap tampil), aturan yang sama dengan Trial Balance."""
    awal_tahun = date(sampai.year, 1, 1)
    saldo: Dict[str, float] = defaultdict(float)
    periode: Dict[str, float] = defaultdict(float)
    for b in baris:
        tgl = b.get("tanggal")
        if not tgl or tgl > sampai:
            continue
        tutup = b.get("sumber") == "year_end_closing"
        if tutup and tgl >= awal_tahun:
            continue
        kode = str(b.get("account_code") or "").strip() or "(no code)"
        v = float(b.get("debit") or 0) - float(b.get("kredit") or 0)
        saldo[kode] += v
        if not tutup and tgl >= dari:
            periode[kode] += v
    return {"saldo": saldo, "periode": periode}


def cocokkan(baris: List[Dict[str, Any]], buku: mapped.Buku, dari: date, sampai: date) -> List[Dict[str, Any]]:
    """Murni perhitungan. Hasil: satu entri per laporan dengan angka Trial Balance, angka laporan, dan selisihnya."""
    b = buku.untuk(sampai)
    t = saldo_dari_baris(baris, dari, sampai)
    info = lambda k: b.peta.get(k) or mapped.info_akun_luar_coa(k, None)  # noqa: E731
    per_seksi: Dict[str, float] = defaultdict(float)
    laba_sd = kas = 0.0
    for kode, v in t["saldo"].items():
        i = info(kode)
        if i["jenis"] == "PL":
            laba_sd -= v
            continue
        per_seksi[i["section"]] += v
        if i["cash_flow_category"] == "CASH":
            kas += v
    laba = -sum(v for kode, v in t["periode"].items() if info(kode)["jenis"] == "PL")
    aset = sum(per_seksi[s] for s in mapped.SEKSI_ASET)
    liabilitas = -sum(per_seksi[s] for s in mapped.SEKSI_LIABILITAS)
    ekuitas = -per_seksi["equity"] + laba_sd

    neraca = mapped.susun_neraca(b, sampai)
    tot = neraca["totals"]
    laba_rugi = mapped.susun_laba_rugi(b, dari, sampai)
    arus = mapped.susun_arus_kas(b, dari, sampai)
    modal = mapped.susun_perubahan_ekuitas(b, dari, sampai)

    def entri(key: str, label: str, angka: List[tuple], **lain) -> Dict[str, Any]:
        figures = [{"label": n, "trial_balance": mapped._r(a), "statement": mapped._r(c), "difference": mapped._r(c - a)} for n, a, c in angka]
        beda = max(figures, key=lambda f: abs(f["difference"]))
        return {"key": key, "label": label, "matched": abs(beda["difference"]) < TOLERANSI, "difference": beda["difference"], "figures": figures, **lain}

    hasil = [
        entri("balance_sheet", "Balance Sheet", [("Total assets", aset, tot["assets"]), ("Total liabilities", liabilitas, tot["liabilities"]), ("Total equity", ekuitas, tot["equity"])]),
        entri("profit_loss", "Profit & Loss", [("Net profit", laba, laba_rugi["summary"]["net_profit"]["amount"])]),
        entri("cash_flow", "Cash Flow", [("Closing cash", kas, arus["ending_cash"])], needs_mapping=not arus["check"]["cash_accounts_mapped"] and b.ada_data),
        entri("changes_in_equity", "Changes in Equity", [("Closing equity", ekuitas, modal["check"]["closing_equity"])]),
    ]
    for h in hasil:
        h["matched"] = h["matched"] and not h.get("needs_mapping")
    return hasil


def _belum_posting(client_id: str, sampai: date) -> List[Dict[str, Any]]:
    """Dokumen s.d. `sampai` yang belum di-post, per menu transaksi. Belum ada di Trial Balance maupun laporan."""
    from ..transactions.advanced_policy import POSTED
    from ..transactions.advanced_v1 import records
    r = records(client_id)
    selesai = {s.lower() for s in POSTED} | set(dbc._STATUS_DIKECUALIKAN_GL) | {"reversed"}
    with dbc.SessionLocal() as s:
        rows = s.execute(select(r.c.module, func.count(), func.min(r.c.day)).where(r.c.module != "bank-feed", r.c.day <= sampai, r.c.status.not_in(selesai)).group_by(r.c.module)).all()
    label = {"sales": "Sales", "purchase": "Purchase", "bank-cash": "Cash & Bank", "journal-entry": "Journal Entry", "other": "Other"}
    urut = list(label)
    return sorted(({"module": m, "label": label.get(m, m), "count": int(n), "oldest": t.isoformat() if t else None} for m, n, t in rows), key=lambda x: urut.index(x["module"]) if x["module"] in urut else 9)


def periksa(client_id: str, dari: date, sampai: date, lengkap: bool = False) -> Dict[str, Any]:
    """`lengkap`: untuk halaman Trial Balance, ditambah pemeriksaan buku besar dan daftar yang perlu dibereskan."""
    buku = fs_store.buat_buku(client_id, pakai_cache=True)
    tb = tb_sumber.baca(client_id, dari, sampai, set(buku.peta))
    laporan = cocokkan(tb["baris"], buku, dari, sampai)
    if not all(x["matched"] for x in laporan):
        # Ada posting di sela dua pembacaan (atau dari proses lain)? Baca ulang keduanya sebelum menyebutnya selisih.
        buku = fs_store.buat_buku(client_id)
        tb = tb_sumber.baca(client_id, dari, sampai, set(buku.peta))
        laporan = cocokkan(tb["baris"], buku, dari, sampai)
    hasil: Dict[str, Any] = {
        "start": dari.isoformat(), "end": sampai.isoformat(), "source": tb["sumber"], "has_data": bool(tb["baris"]),
        "matched": all(x["matched"] for x in laporan), "statements": laporan,
    }
    if not lengkap:
        return hasil

    beda = saldo_bulanan.periksa(client_id) if tb["sumber"] == "ledger" else None
    hasil["ledger"] = {"active": tb["sumber"] == "ledger", "matched": None if beda is None else beda == 0, "different": beda or 0}
    b = buku.untuk(sampai)
    saldo = saldo_dari_baris(tb["baris"], dari, sampai)["saldo"]
    ada = {k: v for k, v in saldo.items() if abs(v) >= 0.005}
    baris_akun = lambda k, v: {"code": k, "name": b.peta[k]["name"] if k in b.peta else k, "balance": mapped._r(v)}  # noqa: E731
    luar = [baris_akun(k, v) for k, v in sorted(ada.items()) if not b.peta.get(k, {}).get("in_coa")]
    perlu_mapping = [{**baris_akun(k, v), "message": mapped.PERINGATAN[w]} for k, v in sorted(ada.items()) if b.peta.get(k, {}).get("in_coa")
                     for w in [next((w for w in _PENTING if w in b.peta[k]["warnings"]), None)] if w]
    kas_minus = [baris_akun(k, v) for k, v in sorted(ada.items()) if b.peta.get(k, {}).get("cash_flow_category") == "CASH" and v < -0.005]
    timpang = b.jurnal_tidak_seimbang(sampai) if abs(sum(saldo.values())) >= 0.005 else []
    hasil["issues"] = {"unposted": _belum_posting(client_id, sampai), "not_in_coa": luar, "mapping": perlu_mapping, "negative_cash": kas_minus, "unbalanced_journals": timpang}
    return hasil
