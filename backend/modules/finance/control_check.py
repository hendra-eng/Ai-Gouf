"""
modules/finance/control_check.py
==================================
Mencocokkan buku pembantu AR / AP (dihitung dari invoice / bill + pelunasan) dengan akun piutang / utang usaha di
buku besar, yaitu angka yang tampil di Balance Sheet. Hanya membaca; tidak ada yang diubah.

    difference = saldo buku besar - saldo buku pembantu

Akun yang diperiksa: akun yang dipakai dokumen + semua akun yang perannya piutang / utang usaha menurut Statement
Mapping. Jadi jurnal langsung ke akun piutang tetap ketahuan walau klien belum punya satu invoice pun.

Rincian memasangkan setiap dokumen dengan jurnalnya; jumlah semua selisih per baris = `difference`.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import text

import db_client as dbc
from ..financial_statements import gl_ledger, mapped

NOL = Decimal("0")
BATAS = Decimal("1")      # di bawah Rp 1 dianggap cocok
MAKS_BARIS = 100
_PERAN = {"ar": ("current_assets", "receivable", 1), "ap": ("current_liabilities", "payable", -1)}
_DOKUMEN = {"ar": "sales", "ap": "purchase"}
Kunci = Tuple[str, str]
PEMBUKA: Kunci = ("opening", "")


def akun_kontrol(buku: mapped.Buku, docs: List[Any], sisi: str) -> List[Dict[str, str]]:
    seksi, peran, _ = _PERAN[sisi]
    akun = {k: i.get("name") or "" for k, i in buku.akun() if i["section"] == seksi and mapped.peran_akun(i) == peran}
    for d in docs:
        if d.akun_kode:
            akun.setdefault(d.akun_kode, d.akun_nama)
    return [{"code": k, "name": v} for k, v in sorted(akun.items())]


def _dari_buku_permanen(session, kid: str, per: date, kode: Set[str]) -> Optional[Dict[Kunci, Dict[str, Any]]]:
    """gl_entries (cepat). None = belum terpasang / belum terisi / masih ada antrean, pakai jurnal dari modul."""
    if not gl_ledger.siap():
        return None
    st = gl_ledger.status_klien(session, kid)
    if not st or st["backfilled_at"] is None or gl_ledger._antrean(session, kid):
        return None
    rows = session.execute(text(
        "SELECT e.source_kind, e.source_id::text, sum(e.debit - e.credit), min(e.entry_date), min(e.document_no), min(e.party), min(e.description) "
        f"FROM gl_entries e WHERE e.client_id = :c AND e.entry_date <= :t AND e.account_code = ANY(:k) AND {gl_ledger._BERLAKU} "
        "GROUP BY 1, 2"), {"c": kid, "t": per, "k": sorted(kode)}).all()
    return {(r[0], r[1]): {"net": Decimal(r[2]), "date": r[3], "document_no": r[4], "party": r[5], "description": r[6]} for r in rows}


def _dari_modul(session, kid: str, per: date, kode: Set[str]) -> Dict[Kunci, Dict[str, Any]]:
    hasil: Dict[Kunci, Dict[str, Any]] = {}
    for b in dbc.ambil_baris_jurnal_posted_transaksi(management_client_id=kid, sampai_tanggal=per, termasuk_penutup=True, session_override=session):
        if str(b.get("account_code") or "").strip() not in kode:
            continue
        h = hasil.setdefault(gl_ledger.dokumen_dari_kunci(b["jurnal_id"]), {
            "net": NOL, "date": b["tanggal"], "document_no": b.get("nomor"), "party": b.get("pihak"), "description": b.get("keterangan")})
        h["net"] += gl_ledger._uang(b.get("debit")) - gl_ledger._uang(b.get("kredit"))
    return hasil


def _asal_jurnal(session, ids: List[str]) -> Dict[str, Tuple[str, Optional[str]]]:
    if not ids:
        return {}
    J = dbc.JournalEntryDraft
    return {str(i): (a or "", r) for i, a, r in session.query(J.id, J.source_type, J.source_reference).filter(J.id.in_(ids)).all()}


def pasangkan(docs: List[Any], per: date, sisi: str, jurnal: Dict[Kunci, Dict[str, Any]], asal: Dict[str, Tuple[str, Optional[str]]],
              asal_pembuka: str) -> List[Dict[str, Any]]:
    """Murni Python: baris yang nilainya berbeda antara buku besar dan buku pembantu, terbesar dulu."""
    tanda, jenis_dok = _PERAN[sisi][2], _DOKUMEN[sisi]
    besar: Dict[Kunci, Decimal] = defaultdict(lambda: NOL)
    bantu: Dict[Kunci, Decimal] = defaultdict(lambda: NOL)
    info: Dict[Kunci, Dict[str, Any]] = {}
    alasan: Dict[Kunci, str] = {}

    for (jenis, sid), j in jurnal.items():
        kunci: Kunci = (jenis, sid)
        sumber, rujukan = asal.get(sid, ("", None)) if jenis == "journal_entry" else ("", None)
        if sumber == "Settlement" and rujukan:
            kunci = ("settlement", str(rujukan))
        elif sumber == asal_pembuka:
            kunci = PEMBUKA
        elif jenis == "journal_entry":
            alasan[kunci] = "fx_revaluation" if "reval" in sumber.lower() else "direct_journal"
        besar[kunci] += j["net"] * tanda
        info.setdefault(kunci, j)

    for d in docs:
        kunci = PEMBUKA if d.is_opening_balance else (jenis_dok, d.id)
        info.setdefault(kunci, {"date": d.tanggal, "document_no": d.no, "party": d.pihak, "description": d.keterangan})
        if d.tanggal > per:
            alasan.setdefault(kunci, "date_differs")
            continue
        bantu[kunci] += d.total - d.lain
        if d.lain:
            alasan.setdefault(kunci, "settled_without_cash")
        for p in d.pelunasan:
            k = ("cash_bank", p.tx_id)
            info.setdefault(k, {"date": p.tanggal, "document_no": p.tx_number, "party": d.pihak, "description": None})
            bantu[k] -= (p.nilai if p.tanggal <= per else NOL) - (p.nilai if p.reversal_date and p.reversal_date <= per else NOL)
        for tgl, n, ident, _ in d.adjustments:
            if tgl <= per:
                bantu[("settlement", ident)] += n
                info.setdefault(("settlement", ident), {"date": tgl, "document_no": d.no, "party": d.pihak, "description": None})
        # Buku pembantu menampilkan 0 untuk dokumen yang dibayar lebih; kelebihannya tetap ada di buku besar.
        lebih = d.sisa(per) - (d.effective_total(per) - d.dibayar(per))
        if lebih:
            k = ("overpaid", d.id)
            bantu[k] += lebih
            info[k] = {"date": d.tanggal, "document_no": d.no, "party": d.pihak, "description": d.keterangan}
            alasan[k] = "overpaid"

    hasil = []
    for k in set(besar) | set(bantu):
        selisih = besar[k] - bantu[k]
        if abs(selisih) < Decimal("0.01"):
            continue
        sebab = alasan.get(k)
        if sebab is None:
            if k == PEMBUKA:
                sebab = "opening_balance"
            elif k[0] == "cash_bank":
                sebab = "amount_differs" if bantu[k] else "not_linked"
            elif k[0] in (jenis_dok, "settlement"):
                sebab = "amount_differs" if besar[k] and bantu[k] else "date_differs"
            else:
                sebab = "other_module"
        i = info.get(k, {})
        hasil.append({
            "source_kind": k[0], "source_id": k[1], "reason": sebab, "date": i["date"].isoformat() if i.get("date") else None,
            "document_no": None if k == PEMBUKA else i.get("document_no"), "party": None if k == PEMBUKA else i.get("party"),
            "description": None if k == PEMBUKA else i.get("description"),
            "ledger": float(besar[k]), "subledger": float(bantu[k]), "difference": float(selisih),
        })
    return sorted(hasil, key=lambda b: (-abs(b["difference"]), b["date"] or "", b["source_id"]))


def periksa(session, kid: str, sisi: str, docs: List[Any], per: date, rinci: bool = False) -> Dict[str, Any]:
    from ..financial_statements import fs_store
    from ..management.opening_balance_v1 import SOURCE_TYPE_JURNAL
    buku = fs_store.buat_buku(kid, pakai_cache=True)
    akun, tanda = akun_kontrol(buku, docs, sisi), _PERAN[sisi][2]
    for a in akun:
        a["balance"] = round(buku.saldo(a["code"], per) * tanda, 2)
    besar = Decimal(str(round(sum(a["balance"] for a in akun), 2)))
    bantu = sum((d.sisa(per) for d in docs), NOL)
    selisih = besar - bantu
    hasil: Dict[str, Any] = {
        "as_of": per, "ledger": float(besar), "subledger": float(bantu), "difference": float(selisih),
        "matched": abs(selisih) < BATAS, "accounts": akun,
    }
    if rinci:
        kode = {a["code"] for a in akun}
        jurnal = _dari_buku_permanen(session, kid, per, kode) if kode else {}
        if jurnal is None:
            jurnal = _dari_modul(session, kid, per, kode)
        asal = _asal_jurnal(session, [i for k, i in jurnal if k == "journal_entry"])
        baris = pasangkan(docs, per, sisi, jurnal, asal, SOURCE_TYPE_JURNAL)
        hasil.update(items=baris[:MAKS_BARIS], item_count=len(baris),
                     items_total=round(sum(b["difference"] for b in baris), 2))
    return hasil
